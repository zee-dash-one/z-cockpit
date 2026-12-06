"""Ferramenta de operador das rotinas (plano 09). Roda NO SERVIDOR, com o banco de COCKPIT_DB.

    python -m server.routines_cli seed-examples     # cria 3 rotinas de exemplo (so_avisar info, aviso, critico)
    python -m server.routines_cli remove-examples   # apaga (soft delete) só as rotinas criadas pelo seed

Não é rota HTTP e não muda a regra das rotas (escrita só do hil com sessão local). Usa o MESMO caminho de validação
das rotas: `routines.create_routine`, `gate.upsert_rule` e `routines.update_routine`; quem criou fica registrado como
`seed:exemplos` (created_by e eventos), e cada execução grava o evento `seed.examples`.

Os exemplos nascem DESLIGADOS, recebem a regra `so_avisar` e só então são ligados: se algo falhar no meio, a rotina
fica desligada (nunca dispara sem a regra). A ação é `resumo_diario` (script fixo, sem agente, idempotente no dia),
que a regra so_avisar impede de rodar. O gatilho é um cron diário no horário de agora + alguns minutos (fuso de
São Paulo): o primeiro disparo vem logo depois de o relógio ligar e depois a cada 24 h.

Idempotente: rotina de exemplo que já existe não é recriada; exemplo incompleto (sem a regra) é completado; nome
ocupado por rotina de outra pessoa nunca é tocado.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import timedelta
from typing import Optional

from server import cronexpr, gate, routines
from server import jobs_core as jc
from server.db import connect, migrate

SEED_ACTOR = "seed:exemplos"
TIMEZONE = "America/Sao_Paulo"
FIRST_FIRE_IN = timedelta(minutes=5)

EXAMPLES = (
    ("exemplo-info", "info", "Exemplo: aviso informativo da rotina (só histórico e resumo diário). Pode apagar."),
    ("exemplo-aviso", "aviso", "Exemplo: aviso da rotina (aparece no sininho). Pode apagar."),
    ("exemplo-critico", "critico", "Exemplo: aviso crítico da rotina (sininho e Telegram, se ligado). Pode apagar."),
)


def _daily_cron(now) -> str:
    local = (now + FIRST_FIRE_IN).astimezone(cronexpr.zone(TIMEZONE))
    return f"{local.minute} {local.hour} * * *"


def _has_notice_rule(conn: sqlite3.Connection, rid: int) -> bool:
    return conn.execute("SELECT 1 FROM gate_rules WHERE routine_id = ? AND kind = 'so_avisar'",
                        (rid,)).fetchone() is not None


def seed_examples(conn: sqlite3.Connection) -> dict:
    out: dict = {"criadas": [], "completadas": [], "existentes": [], "ocupadas": []}
    expr = _daily_cron(jc.utcnow())
    for name, sev, desc in EXAMPLES:
        row = conn.execute("SELECT * FROM routines WHERE name = ? AND deleted_at IS NULL", (name,)).fetchone()
        if row is not None and row["created_by"] != SEED_ACTOR:
            out["ocupadas"].append(name)
            continue
        if row is not None and _has_notice_rule(conn, row["id"]):
            out["existentes"].append(name)        # o hil pode ter desligado ou mudado: não mexe
            continue
        if row is None:
            rid = routines.create_routine(conn, {
                "name": name, "description": desc, "owner": "servidor",
                "trigger": {"kind": "cron", "expr": expr, "timezone": TIMEZONE},
                "action": {"kind": "resumo_diario", "params": {}}, "enabled": False, "max_retries": 0,
            }, actor=SEED_ACTOR)
            bucket = "criadas"
        else:
            rid, bucket = row["id"], "completadas"
        gate.upsert_rule(conn, rid, "so_avisar", {"severidade": sev}, enabled=True, actor=SEED_ACTOR)
        routines.update_routine(conn, rid, {"enabled": True}, actor=SEED_ACTOR)
        out[bucket].append(name)
    _event(conn, "criar", out)
    return out


def remove_examples(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT id, name FROM routines WHERE created_by = ? AND deleted_at IS NULL ORDER BY id",
                        (SEED_ACTOR,)).fetchall()
    out: dict = {"removidas": []}
    for r in rows:
        if routines.delete_routine(conn, r["id"], actor=SEED_ACTOR):
            out["removidas"].append(r["name"])
    _event(conn, "remover", out)
    return out


def _event(conn: sqlite3.Connection, action: str, out: dict) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        routines.emit(conn, "seed.examples", f"rotinas de exemplo ({action}) por {SEED_ACTOR}: "
                      + "; ".join(f"{k} {len(v)}" for k, v in out.items()), detail={"acao": action, **out})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="server.routines_cli", description="Ferramenta de operador das rotinas")
    ap.add_argument("command", choices=("seed-examples", "remove-examples"))
    args = ap.parse_args(argv)
    migrate()
    conn = connect()
    try:
        try:
            out = seed_examples(conn) if args.command == "seed-examples" else remove_examples(conn)
        except (routines.RoutineError, gate.RuleError) as exc:
            print(json.dumps({"erro": exc.errors}, ensure_ascii=False), file=sys.stderr)
            return 1
    finally:
        conn.close()
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
