"""Portão das rotinas (plano 09, fase 1): regras de execução de vocabulário fechado, avaliadas num ponto só.

Cada regra tem tipo e parâmetros validados. A regra da rotina substitui a global (routine_id NULL) do mesmo tipo;
regra desligada é ignorada. Tipo desconhecido ou parâmetro inválido no banco fecham o portão (o disparo é pulado,
com o motivo). Decisões: `passou` (cria o job), `fila` (cria o job esperando o Hil), `pulou`, `so_avisar`.

Ordem: janela, recursos, uma_por_vez, limite_dia, so_avisar, sensivel (da própria rotina), aprovacao.
Nada aqui executa comando nem abre rede: só lê o banco, o relógio e (regra `recursos`) /proc e o disco do banco.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from server import cronexpr
from server import jobs_core as jc
from server.collectors import iso

RULE_KINDS = ("janela", "uma_por_vez", "limite_dia", "aprovacao", "recursos", "pausa_por_falha", "sensivel",
              "so_avisar")
DAYS = ("dom", "seg", "ter", "qua", "qui", "sex", "sab")       # índice = dia da semana do cron (0 = domingo)
DEFAULT_PAUSE_AFTER = 3                                         # sem regra pausa_por_falha
OPEN_RUN_STATES = ("processando", "pendente", "aguardando")
OPEN_JOB_STATES = ("requested", "approved", "running")

_HHMM = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

_MSG = {
    "missing": "campo obrigatório (use null para sem limite)",
    "extra_forbidden": "campo desconhecido",
    "bool_type": "precisa ser true ou false",
    "int_type": "precisa ser um número inteiro",
    "float_type": "precisa ser um número",
    "string_type": "precisa ser um texto",
    "list_type": "precisa ser uma lista (ou null)",
    "literal_error": "valor fora da lista permitida",
    "model_type": "precisa ser um objeto JSON",
    "model_attributes_type": "precisa ser um objeto JSON",
    "dict_type": "precisa ser um objeto JSON",
    "too_short": "lista vazia não vale: use null",
    "too_long": "grande demais",
    "string_too_long": "texto grande demais",
    "string_too_short": "texto vazio",
    "greater_than_equal": "abaixo do mínimo permitido",
    "greater_than": "abaixo do mínimo permitido",
    "less_than_equal": "acima do máximo permitido",
    "finite_number": "precisa ser um número finito",
}


def errors_pt(exc: ValidationError, prefix: str = "") -> list[dict]:
    """Erros do pydantic em português, um por campo (formato das rotas: [{"field", "message"}])."""
    out = []
    for e in exc.errors(include_input=False, include_url=False):
        loc = ".".join(str(p) for p in e["loc"])
        name = ".".join(x for x in (prefix, loc) if x) or "(corpo)"
        if e["type"] == "value_error":
            msg = str(e.get("msg", "valor inválido")).removeprefix("Value error, ")
        else:
            msg = _MSG.get(e["type"], "valor inválido")
        out.append({"field": name, "message": msg})
    return out[:20]


class RuleError(ValueError):
    def __init__(self, errors: list[dict], status: int = 422):
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))
        self.errors = errors
        self.status = status


# ---------------------------------------------------------------- parâmetros por tipo

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Janela(_Strict):
    inicio: str
    fim: str
    dias: Optional[list[Literal["dom", "seg", "ter", "qua", "qui", "sex", "sab"]]] = Field(min_length=1, max_length=7)
    fuso: str = Field(max_length=64)

    @field_validator("inicio", "fim")
    @classmethod
    def _hora(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("horário no formato HH:MM (00:00 a 23:59)")
        return v

    @field_validator("fuso")
    @classmethod
    def _fuso(cls, v: str) -> str:
        try:
            return cronexpr.check_timezone(v)
        except cronexpr.CronError as exc:
            raise ValueError(str(exc)) from None

    @field_validator("dias")
    @classmethod
    def _dias(cls, v):
        return None if v is None else [d for d in DAYS if d in set(v)]

    @model_validator(mode="after")
    def _distintos(self):
        if self.inicio == self.fim:
            raise ValueError("início e fim iguais: a janela ficaria vazia")
        return self


class Vazio(_Strict):
    pass


class LimiteDia(_Strict):
    max: Optional[int] = Field(ge=1, le=10_000)


class Aprovacao(_Strict):
    modo: Literal["automatica_por_permissao", "sempre_humana"]


class Recursos(_Strict):
    carga_max: Optional[float] = Field(gt=0, le=256, allow_inf_nan=False)
    memoria_livre_min_mb: Optional[int] = Field(ge=1, le=10_000_000)
    disco_livre_min_pct: Optional[int] = Field(ge=1, le=99)

    @field_validator("carga_max", mode="before")
    @classmethod
    def _num(cls, v):
        if isinstance(v, bool):
            raise ValueError("precisa ser um número")
        return float(v) if isinstance(v, int) else v

    @model_validator(mode="after")
    def _algum(self):
        if self.carga_max is None and self.memoria_livre_min_mb is None and self.disco_livre_min_pct is None:
            raise ValueError("defina pelo menos um limite (carga, memória ou disco)")
        return self


class PausaPorFalha(_Strict):
    falhas: Optional[int] = Field(ge=1, le=100)


class Sensivel(_Strict):
    modo: Literal["bloquear", "pedir_aprovacao"]


class SoAvisar(_Strict):
    """Severidade do alerta `rotina.aviso` (info = só histórico e resumo diário). `{}` antigo vale `aviso`."""

    severidade: Literal["info", "aviso", "critico"] = "aviso"


MODELS: dict[str, type[_Strict]] = {
    "janela": Janela, "uma_por_vez": Vazio, "limite_dia": LimiteDia, "aprovacao": Aprovacao,
    "recursos": Recursos, "pausa_por_falha": PausaPorFalha, "sensivel": Sensivel, "so_avisar": SoAvisar,
}

DESCRIPTIONS = {
    "janela": "só dispara entre início e fim, nos dias e fuso escolhidos (fim menor que início = atravessa a meia-noite)",
    "uma_por_vez": "pula se a rotina ainda tem disparo ou job aberto",
    "limite_dia": "no máximo N execuções por dia no fuso da rotina (null = sem limite); cada tentativa conta",
    "aprovacao": "automatica_por_permissao (a permissão do agente decide) ou sempre_humana (o job espera o Hil)",
    "recursos": "pula se a carga por CPU, a memória livre ou o disco livre passarem do limite",
    "pausa_por_falha": "N falhas finais seguidas pausam a rotina; só o hil retoma (null = nunca; sem regra = 3)",
    "sensivel": "segurança, deploy, cofre e segredos: bloquear ou pedir_aprovacao",
    "so_avisar": "nunca cria job: grava o evento e abre o alerta rotina.aviso com a severidade escolhida "
                 "(info = só histórico e resumo diário; aviso = sininho; critico = sininho + Telegram)",
}


def validate_params(kind: Any, params: Any) -> dict:
    if kind not in MODELS:
        raise RuleError([{"field": "kind", "message": f"tipo de regra desconhecido (use: {', '.join(RULE_KINDS)})"}])
    if not isinstance(params, dict):
        raise RuleError([{"field": "params", "message": "precisa ser um objeto JSON"}])
    try:
        return MODELS[kind].model_validate(params).model_dump()
    except ValidationError as exc:
        raise RuleError(errors_pt(exc, "params")) from None


def rule_dict(row: sqlite3.Row) -> dict:
    try:
        params = json.loads(row["params_json"])
    except (ValueError, TypeError):
        params = None
    return {"id": row["id"], "routine_id": row["routine_id"], "kind": row["kind"], "params": params,
            "enabled": bool(row["enabled"]), "created_by": row["created_by"], "created_at": row["created_at"],
            "updated_by": row["updated_by"], "updated_at": row["updated_at"],
            "description": DESCRIPTIONS.get(row["kind"], "tipo desconhecido (o portão fecha)")}


# ---------------------------------------------------------------- escrita (chamada pela rota, só o hil)

def upsert_rule(conn: sqlite3.Connection, routine_id: Optional[int], kind: str, params: Any, *, enabled: bool,
                actor: str) -> int:
    from server.routines import emit

    clean = validate_params(kind, params)
    if not isinstance(enabled, bool):
        raise RuleError([{"field": "enabled", "message": "precisa ser true ou false"}])
    now = iso(jc.utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        if routine_id is not None:
            ok = conn.execute("SELECT 1 FROM routines WHERE id = ? AND deleted_at IS NULL", (routine_id,)).fetchone()
            if ok is None:
                raise RuleError([{"field": "routine_id", "message": "rotina não existe"}])
        old = conn.execute("SELECT id FROM gate_rules WHERE routine_id IS ? AND kind = ?", (routine_id, kind)).fetchone()
        blob = json.dumps(clean, ensure_ascii=False, sort_keys=True)
        if old is None:
            rule_id = conn.execute(
                "INSERT INTO gate_rules (routine_id, kind, params_json, enabled, created_by, created_at, updated_by, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (routine_id, kind, blob, int(enabled), actor, now, actor, now)).lastrowid
        else:
            rule_id = old["id"]
            conn.execute("UPDATE gate_rules SET params_json = ?, enabled = ?, updated_by = ?, updated_at = ? "
                         "WHERE id = ?", (blob, int(enabled), actor, now, rule_id))
        scope = "global" if routine_id is None else f"rotina #{routine_id}"
        emit(conn, "rule.set", f"regra {kind} ({scope}) definida por {actor}"
             + ("" if enabled else " (desligada)"), severity="info", routine_id=routine_id,
             detail={"rule_id": rule_id, "kind": kind, "params": clean, "enabled": enabled})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return rule_id


def delete_rule(conn: sqlite3.Connection, rule_id: int, *, actor: str) -> bool:
    from server.routines import emit

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT * FROM gate_rules WHERE id = ?", (rule_id,)).fetchone()
        if row is None:
            conn.rollback()
            return False
        conn.execute("DELETE FROM gate_rules WHERE id = ?", (rule_id,))
        scope = "global" if row["routine_id"] is None else f"rotina #{row['routine_id']}"
        emit(conn, "rule.deleted", f"regra {row['kind']} ({scope}) removida por {actor}", severity="info",
             routine_id=row["routine_id"], detail={"rule_id": rule_id, "kind": row["kind"]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return True


# ---------------------------------------------------------------- leitura das regras efetivas

def effective_rules(conn: sqlite3.Connection, routine_id: int) -> tuple[dict[str, dict], list[str]]:
    """(tipo -> parâmetros validados, problemas). Regra da rotina vence a global; problema = portão fechado."""
    rows = conn.execute("SELECT * FROM gate_rules WHERE (routine_id = ? OR routine_id IS NULL) AND enabled = 1 "
                        "ORDER BY routine_id IS NULL, id", (routine_id,)).fetchall()
    rules: dict[str, dict] = {}
    problems: list[str] = []
    for r in rows:
        kind = r["kind"]
        if kind in rules:
            continue                              # a da rotina já veio (ORDER BY routine_id IS NULL)
        if kind not in MODELS:
            problems.append(f"regra de tipo desconhecido #{r['id']}")
            continue
        try:
            params = json.loads(r["params_json"])
            rules[kind] = validate_params(kind, params)
        except (ValueError, TypeError, RecursionError):
            problems.append(f"regra {kind} #{r['id']} com parâmetros inválidos no banco")
    return rules, problems


def pause_after(conn: sqlite3.Connection, routine_id: int) -> Optional[int]:
    rules, _ = effective_rules(conn, routine_id)
    if "pausa_por_falha" in rules:
        return rules["pausa_por_falha"]["falhas"]
    return DEFAULT_PAUSE_AFTER


# ---------------------------------------------------------------- recursos do servidor

def read_resources() -> dict:
    """Carga por CPU (1 min), memória disponível (MB) e disco livre (%) da pasta do banco. None = ilegível."""
    out: dict = {"load_per_cpu": None, "mem_free_mb": None, "disk_free_pct": None}
    try:
        out["load_per_cpu"] = os.getloadavg()[0] / max(1, os.cpu_count() or 1)
    except OSError:
        pass
    try:
        with open("/proc/meminfo", "r", encoding="ascii") as fh:
            for line in fh.read(8192).splitlines():
                if line.startswith("MemAvailable:"):
                    out["mem_free_mb"] = int(line.split()[1]) // 1024
                    break
    except (OSError, ValueError, IndexError):
        pass
    try:
        from server.db import db_path

        du = shutil.disk_usage(os.path.dirname(os.path.abspath(db_path())) or "/")
        out["disk_free_pct"] = 100.0 * du.free / du.total if du.total else None
    except OSError:
        pass
    return out


# ---------------------------------------------------------------- avaliação

@dataclass
class Decision:
    outcome: str                                   # passou|fila|pulou|so_avisar
    reason: str
    approval: str = "automatica_por_permissao"
    sensitive: Optional[str] = None                # modo da regra sensivel (para a ação, por tarefa)
    notice_severity: Optional[str] = None          # so_avisar: severidade do evento e do alerta
    rules: list[str] = field(default_factory=list)


def local_day(now: datetime, tz: str) -> str:
    try:
        return now.astimezone(cronexpr.zone(tz)).date().isoformat()
    except cronexpr.CronError:
        return now.date().isoformat()


def _window(params: dict, now: datetime) -> Optional[str]:
    z = cronexpr.zone(params["fuso"])
    loc = now.astimezone(z)
    hhmm = loc.strftime("%H:%M")
    ini, fim, dias = params["inicio"], params["fim"], params["dias"]
    today = DAYS[loc.isoweekday() % 7]
    yesterday = DAYS[(loc - timedelta(days=1)).isoweekday() % 7]
    if ini < fim:
        inside = ini <= hhmm < fim and (dias is None or today in dias)
    elif hhmm >= ini:
        inside = dias is None or today in dias
    elif hhmm < fim:
        inside = dias is None or yesterday in dias     # parte depois da meia-noite pertence ao dia de início
    else:
        inside = False
    if inside:
        return None
    return (f"fora da janela {ini}–{fim}" + (f" ({', '.join(dias)})" if dias else "")
            + f", fuso {params['fuso']} (agora {hhmm} de {today})")


def _resources(params: dict) -> Optional[str]:
    res = read_resources()
    checks = [("carga_max", "load_per_cpu", "carga por CPU", lambda v, lim: v > lim, "{:.2f}"),
              ("memoria_livre_min_mb", "mem_free_mb", "memória livre (MB)", lambda v, lim: v < lim, "{:.0f}"),
              ("disco_livre_min_pct", "disk_free_pct", "disco livre (%)", lambda v, lim: v < lim, "{:.1f}")]
    for key, metric, label, bad, fmt in checks:
        lim = params[key]
        if lim is None:
            continue
        value = res.get(metric)
        if value is None:
            return f"recursos: não foi possível ler {label}; portão fechado"
        if bad(value, lim):
            return f"recursos: {label} em {fmt.format(value)}, limite {lim}"
    return None


def _busy(conn: sqlite3.Connection, routine_id: int, run_id: int) -> bool:
    marks = ",".join("?" * len(OPEN_RUN_STATES))
    if conn.execute(f"SELECT 1 FROM routine_runs WHERE routine_id = ? AND id != ? AND state IN ({marks}) LIMIT 1",
                    (routine_id, run_id, *OPEN_RUN_STATES)).fetchone():
        return True
    jm = ",".join("?" * len(OPEN_JOB_STATES))
    return conn.execute(
        f"SELECT 1 FROM jobs WHERE state IN ({jm}) AND routine_run_id IN "
        f"(SELECT id FROM routine_runs WHERE routine_id = ? AND id != ?) LIMIT 1",
        (*OPEN_JOB_STATES, routine_id, run_id)).fetchone() is not None


def used_today(conn: sqlite3.Connection, routine_id: int, day: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM routine_runs WHERE routine_id = ? AND local_day = ? AND counted = 1",
                        (routine_id, day)).fetchone()[0]


def evaluate(conn: sqlite3.Connection, routine: sqlite3.Row, run: sqlite3.Row, now: datetime) -> Decision:
    """Decide o disparo. Chamada dentro de BEGIN IMMEDIATE (o limite do dia não estoura com dois ticks)."""
    from server.run_grants import is_sensitive

    rules, problems = effective_rules(conn, routine["id"])
    names = sorted(rules)
    if problems:
        return Decision("pulou", "regra inválida no banco (" + "; ".join(problems)[:200] + "): portão fechado",
                        rules=names)
    if "janela" in rules:
        why = _window(rules["janela"], now)
        if why:
            return Decision("pulou", why, rules=names)
    if "recursos" in rules:
        why = _resources(rules["recursos"])
        if why:
            return Decision("pulou", why, rules=names)
    if "uma_por_vez" in rules and _busy(conn, routine["id"], run["id"]):
        return Decision("pulou", "uma por vez: a rotina ainda tem disparo ou job aberto", rules=names)
    if "limite_dia" in rules and rules["limite_dia"]["max"] is not None:
        lim = rules["limite_dia"]["max"]
        used = used_today(conn, routine["id"], local_day(now, routine["timezone"]))
        if used >= lim:
            return Decision("pulou", f"limite do dia atingido ({used}/{lim})", rules=names)
    if "so_avisar" in rules:
        sev = rules["so_avisar"]["severidade"]
        return Decision("so_avisar", f"regra só avisar ({sev}): grava o evento e o alerta, sem job", rules=names,
                        notice_severity=sev)
    approval = rules.get("aprovacao", {}).get("modo", "automatica_por_permissao")
    sensitive = rules.get("sensivel", {}).get("modo")
    if sensitive and is_sensitive(routine["name"], routine["description"]):
        if sensitive == "bloquear":
            return Decision("pulou", "rotina sensível (segurança, deploy, cofre ou segredo) bloqueada pela regra",
                            sensitive=sensitive, rules=names)
        approval = "sempre_humana"
    if approval == "sempre_humana":
        return Decision("fila", "aprovação humana: o job espera o Hil", approval=approval, sensitive=sensitive,
                        rules=names)
    return Decision("passou", "regras atendidas" + (f" ({', '.join(names)})" if names else " (sem regras)"),
                    approval=approval, sensitive=sensitive, rules=names)
