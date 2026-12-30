"""Detectores do catálogo de alertas (plano 09, fase 2). Registro único: `REGISTRY`.

Cada detector lê o banco (e, os de estado, os sinais já derivados por server/derive.py com as faixas do usuário)
e devolve um `alerts.Result`. Nada aqui grava: o motor (server/alerts.py) aplica as transições. Nada abre rede.

Modos:
- **evento**: consome `pipeline_events`, `deploys` ou `project_changes` por cursor (engine_state), dentro da
  transação do motor. Na primeira volta o cursor vai para o fim (o sininho começa vazio: nada de histórico).
- **estado**: olha o estado atual e devolve o conjunto completo de problemas (`complete=True`); alerta vivo fora
  do conjunto resolve. Sem dado (coletor parado ou falho) = `keep` (não abre nem resolve).

`where`: `tick` (roda dentro do relógio) e/ou `entrega` (roda no passo de entrega, outro processo). O relógio
parado é checado pelo passo de entrega (`python -m server.notify --deliver`), que não depende do tick.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

import math
import re

from server import alerts as al
from server import cronexpr
from server import derive
from server import thresholds as thr
from server.executors import AUTO_AGENTS as _AUTO_AGENTS   # fonte única da lista de agentes
from server.collectors import iso, parse_iso
from server.codex_quota import without_local_codex
from server.config import host_snapshot_dir
import time

DETAIL_ALLOWED_EVENT_KINDS = ("run.failed", "run.succeeded", "routine.deleted")


@dataclass
class Context:
    conn: sqlite3.Connection
    now: datetime
    settings: dict
    _derived: Optional[dict] = None

    def derived(self) -> dict:
        if self._derived is None:
            self._derived = derive.build_context(self.conn, self.now)
        return self._derived


@dataclass
class Detector:
    name: str
    kinds: tuple[str, ...]
    mode: str                              # evento | estado
    description: str
    run: Callable[[Context], Optional[al.Result]]
    where: tuple[str, ...] = ("tick",)

    def public(self) -> dict:
        return {"name": self.name, "kinds": list(self.kinds), "mode": self.mode, "where": list(self.where),
                "description": self.description, "implemented": True}


def _cursor(ctx: Context, key: str, table: str) -> Optional[int]:
    """Cursor do consumo; na primeira vez, aponta para o fim da tabela e devolve None (não lê o passado)."""
    raw = al.state_get(ctx.conn, f"cursor:{key}")
    if raw is None:
        top = ctx.conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
        al.state_set(ctx.conn, f"cursor:{key}", str(top), ctx.now)
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _routine_name(conn, rid) -> str:
    r = conn.execute("SELECT name FROM routines WHERE id = ?", (rid,)).fetchone()
    return r["name"] if r else f"#{rid}"


# ---------------------------------------------------------------- rotina falhou (evento)

def detect_routine_failed(ctx: Context) -> Optional[al.Result]:
    cur = _cursor(ctx, "pipeline_events", "pipeline_events")
    if cur is None:
        return None
    rows = ctx.conn.execute("SELECT id, kind, routine_id, run_id, job_id, agent, detail_json, message FROM "
                            "pipeline_events WHERE id > ? ORDER BY id LIMIT ?", (cur, al.EVENT_BATCH)).fetchall()
    if not rows:
        return None
    res = al.Result()
    last: dict[str, object] = {}         # o último evento de cada rotina vence (falhou, voltou, falhou = aberto)
    for ev in rows:
        if ev["kind"] not in DETAIL_ALLOWED_EVENT_KINDS or ev["routine_id"] is None:
            continue                     # alert.* e o resto: o motor nunca se realimenta
        fp = f"rotina.falhou:{ev['routine_id']}"
        if ev["kind"] == "run.failed":
            try:
                det = json.loads(ev["detail_json"]) if ev["detail_json"] else {}
            except ValueError:
                det = {}
            det = det if isinstance(det, dict) else {}
            if det.get("nova_tentativa") is True:
                continue                 # ainda vai tentar de novo: não é falha final
            name = _routine_name(ctx.conn, ev["routine_id"])
            kind = det.get("tipo")
            last.pop(fp, None)
            last[fp] = al.Finding(
                fp, "rotina.falhou", "aviso",
                f"rotina {name} falhou" + (f" ({kind})" if isinstance(kind, str) else "")
                + f" na tentativa {det.get('tentativa', '?')}",
                detail={"evento": ev["id"], "erro": det.get("erro")},
                routine_id=ev["routine_id"], job_id=ev["job_id"], agent=ev["agent"], bump=True)
        else:
            last.pop(fp, None)
            last[fp] = "rotina voltou a dar certo" if ev["kind"] == "run.succeeded" else "rotina apagada"
    for fp, v in last.items():
        if isinstance(v, al.Finding):
            res.findings.append(v)
        else:
            res.resolve.append((fp, v))
    al.state_set(ctx.conn, "cursor:pipeline_events", str(rows[-1]["id"]), ctx.now)
    return res


# ---------------------------------------------------------------- rotina pausada pelo portão (estado)

def detect_routine_paused(ctx: Context) -> al.Result:
    res = al.Result(complete=True)
    for r in ctx.conn.execute("SELECT id, name, paused_reason FROM routines WHERE deleted_at IS NULL AND "
                              "paused_at IS NOT NULL AND paused_by = 'portão'"):
        res.findings.append(al.Finding(f"rotina.pausada:{r['id']}", "rotina.pausada", "aviso",
                                       f"rotina {r['name']} pausada pelo portão: {r['paused_reason'] or ''}; "
                                       "só o hil retoma", routine_id=r["id"]))
    return res


# ---------------------------------------------------------------- relógio parado (estado; checado fora do tick)

def detect_clock(ctx: Context) -> Optional[al.Result]:
    st = al.tick_status(ctx.conn, ctx.now)
    if st["last_tick_at"] is None:
        return None                      # tick nunca rodou (timer não instalado): não alerta
    res = al.Result(complete=True)
    if st["stalled"]:
        res.findings.append(al.Finding("relogio.parado", "relogio.parado", "critico",
                                       f"relógio (tick) sem rodar há {st['tick_age_s'] // 60} min "
                                       f"(limite {st['stall_after_min']} min); último em {st['last_tick_at']}"))
    return res


# ---------------------------------------------------------------- job esperando aprovação (estado)

def detect_pending_approval(ctx: Context) -> al.Result:
    hours = ctx.settings["prazos"]["aprovacao_horas"]
    res = al.Result(complete=True)
    for j in ctx.conn.execute(
            "SELECT j.id, j.kind, j.requested_by, p.slug FROM jobs j LEFT JOIN projects p ON p.id = j.project_id "
            "WHERE j.state = 'requested' AND julianday(j.requested_at) <= julianday(?) ORDER BY j.id LIMIT 200",
            (iso(ctx.now - timedelta(hours=hours)),)):
        res.findings.append(al.Finding(f"job.aprovacao_atrasada:{j['id']}", "job.aprovacao_atrasada", "aviso",
                                       f"job #{j['id']} ({j['kind']}) esperando aprovação há mais de {hours} h",
                                       job_id=j["id"], project=j["slug"]))
    return res


# ---------------------------------------------------------------- publicação homol/prod (evento)

def detect_publication(ctx: Context) -> Optional[al.Result]:
    res = al.Result()
    touched = False
    cur = _cursor(ctx, "deploys", "deploys")
    if cur is not None:
        rows = ctx.conn.execute("SELECT d.id, d.ok, d.env, d.ref, p.slug FROM deploys d JOIN projects p ON "
                                "p.id = d.project_id WHERE d.id > ? ORDER BY d.id LIMIT ?",
                                (cur, al.EVENT_BATCH)).fetchall()
        for d in rows:
            if d["env"] not in ("homol", "prod"):
                continue                 # sem env: não adivinha
            fail_fp = f"publicacao.{d['env']}.falhou:{d['slug']}"
            ref = al.one_line(d["ref"] or "", 40)
            if d["ok"]:
                res.findings = [f for f in res.findings if f.fingerprint != fail_fp]
                res.resolve = [x for x in res.resolve if x[0] != fail_fp] + [(fail_fp, "nova publicação ok")]
                res.findings.append(al.Finding(
                    f"publicacao.{d['env']}.concluida:{d['slug']}:deploy#{d['id']}", f"publicacao.{d['env']}.concluida",
                    "aviso", f"publicação de {d['slug']} em {d['env']} concluída" + (f" ({ref})" if ref else ""),
                    project=d["slug"]))
            else:
                sev = "critico" if d["env"] == "prod" else "aviso"
                res.resolve = [x for x in res.resolve if x[0] != fail_fp]
                res.findings = [f for f in res.findings if f.fingerprint != fail_fp]
                res.findings.append(al.Finding(fail_fp, f"publicacao.{d['env']}.falhou", sev,
                                               f"publicação de {d['slug']} em {d['env']} falhou"
                                               + (f" ({ref})" if ref else ""), project=d["slug"], bump=True))
        if rows:
            al.state_set(ctx.conn, "cursor:deploys", str(rows[-1]["id"]), ctx.now)
            touched = True
    cur = _cursor(ctx, "project_changes", "project_changes")
    if cur is not None:
        rows = ctx.conn.execute("SELECT c.id, c.env, c.ref, p.slug FROM project_changes c JOIN projects p ON "
                                "p.id = c.project_id WHERE c.id > ? ORDER BY c.id LIMIT ?",
                                (cur, al.EVENT_BATCH)).fetchall()
        for c in rows:
            if c["env"] not in ("homol", "prod"):
                continue
            ref = al.one_line(c["ref"] or "", 40)
            res.findings.append(al.Finding(
                f"publicacao.{c['env']}.concluida:{c['slug']}:mudanca#{c['id']}", f"publicacao.{c['env']}.concluida",
                "aviso", f"publicação de {c['slug']} em {c['env']} registrada" + (f" ({ref})" if ref else ""),
                project=c["slug"]))
        if rows:
            al.state_set(ctx.conn, "cursor:project_changes", str(rows[-1]["id"]), ctx.now)
            touched = True
    return res if touched else None


# ---------------------------------------------------------------- tarefa em danger (estado)

def detect_task_danger(ctx: Context) -> al.Result:
    t = ctx.settings["tarefas"]
    conn = ctx.conn
    res = al.Result(complete=True)
    found: dict[int, tuple[sqlite3.Row, list[str]]] = {}

    def older(days: int) -> str:
        return iso(ctx.now - timedelta(days=days))

    q = ("SELECT t.*, p.slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id WHERE ")
    for r in conn.execute(q + "t.status = 'aberta' AND t.priority = 'alta' AND t.assigned_to IS NULL AND "
                          "julianday(t.updated_at) <= julianday(?) LIMIT 500", (older(t["alta_sem_responsavel_dias"]),)):
        found.setdefault(r["id"], (r, []))[1].append(
            f"prioridade alta sem responsável há mais de {t['alta_sem_responsavel_dias']} dia(s)")
    for r in conn.execute(q + "t.status = 'em_andamento' AND julianday(t.updated_at) <= julianday(?) LIMIT 500",
                          (older(t["em_andamento_parada_dias"]),)):
        found.setdefault(r["id"], (r, []))[1].append(
            f"em andamento parada há mais de {t['em_andamento_parada_dias']} dia(s)")
    stale = older(t["bloqueada_parada_dias"])
    for r in conn.execute(q + "t.status IN ('aberta', 'aguardando', 'em_andamento') AND t.depends_on IS NOT NULL LIMIT 2000"):
        try:
            deps = json.loads(r["depends_on"])
        except (ValueError, TypeError):
            continue
        if not isinstance(deps, list):
            continue
        for code in deps[:20]:
            if not isinstance(code, str):
                continue
            from server.delegations import resolve_dep

            d = resolve_dep(conn, code, r["scope"], r["project_id"], r["slug"])
            if d is not None and d["status"] == "descartada" and r["status"] == "aguardando":
                found.setdefault(r["id"], (r, []))[1].append(
                    f"aguarda {al.one_line(code, 30)}, que foi descartada: decida o que fazer")
                break
            if d is not None and d["status"] not in ("feita", "descartada") and \
                    conn.execute("SELECT julianday(?) <= julianday(?)", (d["updated_at"], stale)).fetchone()[0]:
                found.setdefault(r["id"], (r, []))[1].append(
                    f"bloqueada pela dependência {al.one_line(code, 20)} parada há mais de "
                    f"{t['bloqueada_parada_dias']} dia(s)")
                break
    for tid, (r, why) in found.items():
        ref = f"{r['slug']}#{r['code']}" if r["slug"] else f"servidor#{r['code']}"
        res.findings.append(al.Finding(f"tarefa.danger:{tid}", "tarefa.danger", "aviso",
                                       f"tarefa {al.one_line(ref, 60)} em danger: {'; '.join(why)}",
                                       detail={"tarefa": tid, "titulo": al.one_line(r["title"], 200)},
                                       project=r["slug"], agent=r["assigned_to"]))
    return res


# ---------------------------------------------------------------- cofre (estado)

def _last_vault_run(conn):
    r = conn.execute("SELECT ok, detail FROM collector_runs WHERE collector = 'vault' ORDER BY id DESC "
                     "LIMIT 1").fetchone()
    if r is None:
        return None, {}
    try:
        d = json.loads(r["detail"]) if r["detail"] else {}
    except ValueError:
        d = {}
    return r, d if isinstance(d, dict) else {}


def detect_vault(ctx: Context) -> Optional[al.Result]:
    from server.routines import ACTIONS

    run, det = _last_vault_run(ctx.conn)
    if run is None:
        return None
    res = al.Result(complete=True)
    if not run["ok"] and det.get("motivo") == "broker_fora":
        res.findings.append(al.Finding("cofre.broker_fora", "cofre.broker_fora", "critico",
                                       "cofre: broker do zvault fora do ar"))
    if run["ok"] and det.get("vault") == "locked":
        needing = [r["name"] for r in ctx.conn.execute(
            "SELECT name, action_kind FROM routines WHERE deleted_at IS NULL AND enabled = 1 AND paused_at IS NULL")
            if ACTIONS.get(r["action_kind"]) is not None and ACTIONS[r["action_kind"]].uses_vault]
        if needing:
            res.findings.append(al.Finding("cofre.trancado_em_uso", "cofre.trancado_em_uso", "aviso",
                                           f"cofre trancado e {len(needing)} rotina(s) precisam dele: "
                                           + ", ".join(needing[:5])))
    if not run["ok"] and det.get("motivo") != "broker_fora":
        res.keep.update({"cofre.broker_fora", "cofre.trancado_em_uso"})    # outro erro: sem dado sobre o broker
    return res


# ---------------------------------------------------------------- sinais derivados (estado; faixas do usuário)

_LEVEL_SEV = {derive.YELLOW: "aviso", derive.RED: "critico"}


def detect_backup(ctx: Context) -> al.Result:
    d = ctx.derived()
    res = al.Result(complete=True)
    for r in ctx.conn.execute("SELECT DISTINCT service FROM backups ORDER BY service LIMIT 200"):
        svc = r["service"]
        fp = f"backup.atrasado:{al.one_line(svc, 60)}"
        s = derive.backup_signal(ctx.conn, svc, ctx.now, d["collectors"], d["thresholds"])
        if s is None or derive.is_off(s):
            continue
        if s["level"] in _LEVEL_SEV:
            res.findings.append(al.Finding(fp, "backup.atrasado", _LEVEL_SEV[s["level"]],
                                           f"backup {al.one_line(svc, 60)}: {s['reason']}",
                                           project=svc if ctx.conn.execute("SELECT 1 FROM projects WHERE slug = ?",
                                                                           (svc,)).fetchone() else None))
        elif s["level"] == derive.UNKNOWN:
            res.keep.add(fp)
    return res


def detect_cert(ctx: Context) -> Optional[al.Result]:
    d = ctx.derived()
    th = d["thresholds"]
    if not th.cert.enabled:
        return al.Result(complete=True)
    if derive._collector_gap(d["collectors"], "tls"):
        return None
    res = al.Result(complete=True)
    for host in sorted(derive.cert_hosts(ctx.conn))[:200]:
        r = ctx.conn.execute("SELECT not_after, days_left FROM certs WHERE host = ? ORDER BY id DESC LIMIT 1",
                             (host,)).fetchone()
        fp = f"certificado.vencendo:{host}"
        if r is None:
            res.keep.add(fp)
            continue
        days = derive.cert_days(r["not_after"], r["days_left"], ctx.now)
        level = derive.cert_level(days, th)
        if level in _LEVEL_SEV:
            res.findings.append(al.Finding(fp, "certificado.vencendo", _LEVEL_SEV[level],
                                           f"{host}: {derive.cert_reason(days, th)}"))
    return res


def detect_services(ctx: Context) -> al.Result:
    d = ctx.derived()["collectors"]
    res = al.Result(complete=True)
    live = {r["fingerprint"] for r in ctx.conn.execute(
        "SELECT fingerprint FROM alerts WHERE source = 'servico' AND state IN ('aberto', 'reconhecido')")}
    if d["infra"]["state"] == "ok":
        row = ctx.conn.execute("SELECT services_json FROM infra_samples WHERE ok = 1 ORDER BY id DESC "
                               "LIMIT 1").fetchone()
        try:
            svc = json.loads(row["services_json"]) if row and row["services_json"] else {}
        except ValueError:
            svc = {}
        for name, up in (svc.items() if isinstance(svc, dict) else []):
            if up is False:
                n = al.one_line(name, 60)
                res.findings.append(al.Finding(f"servico.fora:{n}", "servico.fora", "critico",
                                               f"serviço {n} fora do ar"))
    else:
        res.keep.update(fp for fp in live if not fp.startswith("servico.fora:docker:"))
    if d["docker"]["state"] == "ok":
        r = ctx.conn.execute("SELECT detail FROM collector_runs WHERE collector = 'docker' AND ok = 1 ORDER BY id "
                             "DESC LIMIT 1").fetchone()
        try:
            det = json.loads(r["detail"]) if r and r["detail"] else {}
        except ValueError:
            det = {}
        for name in (det.get("down") or [])[:20] if isinstance(det, dict) else []:
            n = al.one_line(name, 60)
            res.findings.append(al.Finding(f"servico.fora:docker:{n}", "servico.fora", "critico",
                                           f"contêiner {n} fora do ar"))
    else:
        res.keep.update(fp for fp in live if fp.startswith("servico.fora:docker:"))
    return res


# ---------------------------------------------------------------- cota de agente (estado)

NO_CEILING = 999_999_999
# Provedores cujo coletor (ninerouter) grava uma linha por conta ATIVA `<provedor>-<conta>:requests`; conta nova entra
# sozinha, com o limite que o coletor gravou (cadastro `quota_contas` ou padrão). Estender = acrescentar aqui.
AUTO_ACCOUNT_PROVIDERS = ("openrouter",)
WINDOW_PT = {"daily": "diária", "weekly": "semanal", "monthly": "mensal"}


def quota_rows(conn) -> list[sqlite3.Row]:
    rows = conn.execute(
        "SELECT q.provider, q.window, q.used, q.lim, q.ts, q.reset_at FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas WHERE window IN ('daily', 'weekly', 'monthly') "
        "GROUP BY provider, window) m ON m.mid = q.id").fetchall()
    return derive.current_quota_rows(without_local_codex(rows, host_snapshot_dir(), time.time()), time.time())


def detect_quota(ctx: Context) -> Optional[al.Result]:
    """Só as janelas configuradas por provedor (padrão semanal e mensal). Conta cadastrada (ex.: OpenRouter): a linha
    é `<provedor>-<conta>:<unidade>` e o limite é o do cadastro do hil, por conta, nunca o total."""
    d = ctx.derived()
    if derive._collector_gap(d["collectors"], "quotas"):
        return None
    band = d["thresholds"].quota                    # régua única: a mesma do painel de Quotas
    if not band.enabled:
        return al.Result(complete=True)
    win = ctx.settings["quota_alert_windows"]
    accounts = ctx.settings["quota_contas"]["provedores"]
    res = al.Result(complete=True)
    for r in quota_rows(ctx.conn):
        agent, _, unit = r["provider"].partition(":")
        base, account, limit = agent, None, r["lim"]
        prefix = agent.split("-", 1)[0] if "-" in agent else None
        if prefix is not None and (prefix in accounts or prefix in AUTO_ACCOUNT_PROVIDERS):
            base, account = agent.split("-", 1)
            spec = accounts.get(base)
            match = [c for c in spec["contas"] if c["nome"] == account] if spec else []
            if match:
                if unit != spec["unidade"]:
                    continue
                limit = match[0]["limite"]
            elif base in AUTO_ACCOUNT_PROVIDERS and unit == "requests":
                pass                     # conta ativa fora do cadastro: vale o limite que o coletor gravou
            else:
                continue                 # conta fora do cadastro: o hil decide se entra
        elif agent in accounts or agent in AUTO_ACCOUNT_PROVIDERS:
            continue                     # provedor por conta: o total não alerta, só cada conta
        if r["window"] not in win["por_provedor"].get(base, win["padrao"]):
            continue
        if not limit or limit <= 0 or limit >= NO_CEILING or r["used"] is None:
            continue
        pct = 100.0 * r["used"] / limit
        sev = _LEVEL_SEV.get(thr.level_asc(pct, band.warn_pct, band.danger_pct))
        if sev is None:
            continue
        who = f"{base} conta {account}" if account else r["provider"]
        res.findings.append(al.Finding(
            f"cota.agente:{r['provider']}:{r['window']}", "cota.agente", sev,
            f"cota {who} ({WINDOW_PT.get(r['window'], r['window'])}) em {pct:.0f}% de {limit} "
            f"(aviso a partir de {band.warn_pct:g}%, crítico acima de {band.danger_pct:g}%)",
            agent=base if base in _AUTO_AGENTS else None,
            detail={"provider": r["provider"], "window": r["window"], "used": r["used"], "limit": limit,
                    "conta": account}))
    return res


# ---------------------------------------------------------------- segurança: login falhando em série

def detect_login_burst(ctx: Context) -> al.Result:
    p = ctx.settings["prazos"]
    since = iso(ctx.now - timedelta(minutes=p["login_janela_min"]))
    # Depois do Ciente, só falhas NOVAS contam: a mesma série já reconhecida não reabre o alerta.
    last = ctx.conn.execute("SELECT MAX(resolved_at) FROM alerts WHERE kind = 'seguranca.login_serie'").fetchone()[0]
    if last and ctx.conn.execute("SELECT julianday(?) > julianday(?)", (last, since)).fetchone()[0]:
        since = last
    row = ctx.conn.execute("SELECT COUNT(*) n, COUNT(DISTINCT ip) ips FROM login_attempts WHERE "
                           "julianday(at) > julianday(?)", (since,)).fetchone()
    res = al.Result()                    # não resolve sozinho: só o Ciente do hil
    if row["n"] >= p["login_falhas"]:
        # nunca o usuário tentado (texto do atacante; pode ser uma senha digitada no campo errado)
        res.findings.append(al.Finding("seguranca.login_serie", "seguranca.login_serie", "critico",
                                       f"{row['n']} logins falharam em {p['login_janela_min']} min "
                                       f"({row['ips']} IP(s) distinto(s))",
                                       detail={"falhas": row["n"], "ips_distintos": row["ips"]}))
    return res


# ---------------------------------------------------------------- rotina só avisar (estado)

def detect_routine_notice(ctx: Context) -> al.Result:
    """Vivo = rotina ativa (não apagada, ligada, não pausada), com `so_avisar` efetiva e cujo último disparo
    decidido pelo portão foi `so_avisar`. Severidade = a da regra. Vem do estado (não de evento solto): um
    `routine.notice` forjado na espinha não abre nada, e o primeiro disparo depois de uma atualização não se perde."""
    from server import gate

    res = al.Result(complete=True)
    rows = ctx.conn.execute(
        "SELECT r.id, r.name, r.description, (SELECT COUNT(*) FROM routine_runs x WHERE x.routine_id = r.id AND "
        "x.decision = 'so_avisar') n, (SELECT MAX(COALESCE(x.ended_at, x.started_at)) FROM routine_runs x WHERE "
        "x.routine_id = r.id AND x.decision = 'so_avisar') last FROM routines r WHERE r.deleted_at IS NULL AND "
        "r.enabled = 1 AND r.paused_at IS NULL AND (SELECT y.decision FROM routine_runs y WHERE y.routine_id = r.id "
        "AND y.decision IS NOT NULL ORDER BY y.id DESC LIMIT 1) = 'so_avisar' ORDER BY r.id LIMIT 500").fetchall()
    for r in rows:
        rules, problems = gate.effective_rules(ctx.conn, r["id"])
        if problems or "so_avisar" not in rules:
            continue
        sev = rules["so_avisar"]["severidade"]
        text = al.one_line(r["description"] or "", 200)
        res.findings.append(al.Finding(
            f"rotina.aviso:{r['id']}", "rotina.aviso", sev,
            f"{r['name']}: {text}" if text else f"rotina {r['name']} venceu (só avisar)",
            detail={"disparos_so_avisar": r["n"], "ultimo": r["last"]}, routine_id=r["id"]))
    return res


# ---------------------------------------------------------------- disco enchendo (estado; régua do usuário)

MAX_DISKS = 32


def _pct(v) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) and 0 <= v <= 100 else None


def detect_disk(ctx: Context) -> Optional[al.Result]:
    """Uso de cada disco do último retrato do host (coletor infra: system, docker, data). Coletor sem dado = keep;
    disco sem leitura (null) = keep só dele."""
    d = ctx.derived()
    band = d["thresholds"].disk
    if not band.enabled:
        return al.Result(complete=True)
    if d["collectors"]["infra"]["state"] != "ok":
        return None
    row = ctx.conn.execute("SELECT disks_json FROM infra_samples WHERE ok = 1 ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    try:
        disks = json.loads(row["disks_json"]) if row["disks_json"] else None
    except (ValueError, RecursionError):
        disks = None
    if not isinstance(disks, dict):
        return None
    res = al.Result(complete=True)
    for name, v in list(disks.items())[:MAX_DISKS]:
        n = al.one_line(name, 40)
        if not n:
            continue
        fp = f"disco.enchendo:{n}"
        pct = _pct(v.get("percent")) if isinstance(v, dict) else None
        if pct is None:
            res.keep.add(fp)
            continue
        sev = _LEVEL_SEV.get(thr.level_asc(pct, band.warn_pct, band.danger_pct))
        if sev is not None:
            res.findings.append(al.Finding(fp, "disco.enchendo", sev,
                                           f"disco {n} em {pct:.0f}% (aviso a partir de {band.warn_pct:g}%, "
                                           f"crítico acima de {band.danger_pct:g}%)", detail={"disco": n, "pct": pct}))
    return res


# ---------------------------------------------------------------- main à frente de prod (estado; info)

SHA_RE = re.compile(r"^[0-9a-f]{7,64}\Z")


def _same_commit(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)          # curto x longo


def detect_main_ahead(ctx: Context) -> Optional[al.Result]:
    """Último commit da main (git_state, ref local) diferente do commit do último deploy OK em prod. Sem o commit
    de prod, sem leitura do git ou commit fora do formato = sem dado (keep). Info: só histórico e resumo diário.
    Sem `fetch` nem `git` aqui: "diferente" é tratado como "à frente" (deploy de outro ramo também aparece)."""
    if derive._collector_gap(ctx.derived()["collectors"], "git"):
        return None
    res = al.Result(complete=True)
    rows = ctx.conn.execute(
        "SELECT p.id, p.slug, (SELECT d.commit_sha FROM deploys d WHERE d.project_id = p.id AND d.env = 'prod' AND "
        "d.ok = 1 ORDER BY d.id DESC LIMIT 1) prod, (SELECT g.main_commit FROM git_state g WHERE g.project_id = p.id "
        "AND g.ok = 1 ORDER BY g.id DESC LIMIT 1) main FROM projects p WHERE EXISTS (SELECT 1 FROM deploys d WHERE "
        "d.project_id = p.id AND d.env = 'prod' AND d.ok = 1) ORDER BY p.id LIMIT 500").fetchall()
    for r in rows:
        fp = f"git.main_a_frente_de_prod:{al.one_line(r['slug'], 80)}"
        prod, main = r["prod"], r["main"]
        if not (isinstance(prod, str) and SHA_RE.match(prod) and isinstance(main, str) and SHA_RE.match(main)):
            res.keep.add(fp)
            continue
        if not _same_commit(main, prod):
            res.findings.append(al.Finding(fp, "git.main_a_frente_de_prod", "info",
                                           f"{r['slug']}: main ({main[:12]}) diferente do publicado em prod "
                                           f"({prod[:12]})", project=r["slug"],
                                           detail={"main": main, "prod": prod}))
    return res


# ---------------------------------------------------------------- deploy sem backup recente (evento + estado)

def _backup_as_of(conn, service: str, when: str):
    return conn.execute("SELECT ts, ok FROM backups WHERE service = ? AND julianday(ts) <= julianday(?) "
                        "ORDER BY ts DESC LIMIT 1", (service, when)).fetchone()


def detect_deploy_backup(ctx: Context) -> Optional[al.Result]:
    """Cada deploy NOVO em prod (cursor próprio) confere o backup do serviço de mesmo nome do projeto no momento do
    deploy (último backup com ts <= ts do deploy): vazio ou além do aviso da régua `backup` = aviso. Projeto sem
    nenhum backup cadastrado não alerta. Resolve quando o sinal de backup atual volta a verde."""
    d = ctx.derived()
    band = d["thresholds"].backup
    res = al.Result()
    touched = False
    cur = _cursor(ctx, "deploys_backup", "deploys")
    if cur is not None:
        rows = ctx.conn.execute("SELECT d.id, d.ts, d.env, p.slug FROM deploys d JOIN projects p ON p.id = "
                                "d.project_id WHERE d.id > ? ORDER BY d.id LIMIT ?", (cur, al.EVENT_BATCH)).fetchall()
        for dep in rows:
            if dep["env"] != "prod" or not band.enabled:
                continue
            svc = dep["slug"]
            if ctx.conn.execute("SELECT 1 FROM backups WHERE service = ? LIMIT 1", (svc,)).fetchone() is None:
                continue                                # sem backup cadastrado para o projeto: não alerta
            b = _backup_as_of(ctx.conn, svc, dep["ts"])
            when, at = parse_iso(dep["ts"]), parse_iso(b["ts"]) if b else None
            days = None if when is None or at is None else max(0.0, (when - at).total_seconds() / 86400)
            if b is not None and b["ok"] and days is not None and \
                    thr.level_asc(days, band.warn_days, band.danger_days) == thr.GREEN:
                continue
            why = ("nenhum backup antes do deploy" if b is None else "último backup vazio" if not b["ok"]
                   else f"último backup com {days:.0f} dia(s) (aviso a partir de {band.warn_days:g})")
            res.findings.append(al.Finding(f"deploy.sem_backup:{al.one_line(svc, 80)}", "deploy.sem_backup", "aviso",
                                           f"deploy de {svc} em prod sem backup recente: {why}", project=svc,
                                           detail={"deploy": dep["id"]}, bump=True))
        if rows:
            al.state_set(ctx.conn, "cursor:deploys_backup", str(rows[-1]["id"]), ctx.now)
            touched = True
    fps = {f.fingerprint for f in res.findings} | {r["fingerprint"] for r in ctx.conn.execute(
        "SELECT fingerprint FROM alerts WHERE kind = 'deploy.sem_backup' AND state IN ('aberto', 'reconhecido')")}
    for fp in sorted(fps):
        if not band.enabled:                            # régua de backup desligada: como cota, disco e cert
            res.resolve.append((fp, "faixa de backup desligada"))
            touched = True
            continue
        sig = derive.backup_signal(ctx.conn, fp.split(":", 1)[1], ctx.now, d["collectors"], d["thresholds"])
        if sig is not None and sig["level"] == derive.GREEN:
            res.resolve.append((fp, "backup ok"))
            touched = True
    return res if touched or res.findings else None


# ---------------------------------------------------------------- rodada da triagem atrasada (estado)

TRIAGE_PROJECT = "preparo-urbano"
TRIAGE_PREFIX = "[TR-"
MAX_TRIAGE_EVENTS = 200


def detect_overdue_triage(ctx: Context) -> al.Result:
    """Um alerta por evento aberto (`events`, kind alert) que a triagem registrou com o código da rodada no começo.
    Quem decide o prazo e resolve o evento é o projeto da triagem; aqui só espelha. `info` sobe para aviso: info não
    tem canal e o alerta não chegaria ao sininho."""
    res = al.Result(complete=True)
    for e in ctx.conn.execute(
            "SELECT e.id, e.severity, e.body, p.slug FROM events e JOIN projects p ON p.id = e.project_id "
            "WHERE p.slug = ? AND e.kind = 'alert' AND e.resolved_at IS NULL AND substr(e.body, 1, ?) = ? "
            "ORDER BY e.id LIMIT ?", (TRIAGE_PROJECT, len(TRIAGE_PREFIX), TRIAGE_PREFIX, MAX_TRIAGE_EVENTS)):
        res.findings.append(al.Finding(f"triagem.rodada_atrasada:{e['id']}", "triagem.rodada_atrasada",
                                       "critico" if e["severity"] == "critical" else "aviso", e["body"],
                                       project=e["slug"], detail={"evento": e["id"]}))
    return res


# ---------------------------------------------------------------- Huggin Radar (evento único por semana e por mês)

RADAR_PROJECT = "huggin-radar"
RADAR_WEEKLY = Path("/opt/data/huggin-radar/weekly.json")
RADAR_MAX_BYTES = 256 * 1024
RADAR_MAX_AGE = timedelta(hours=36)
RADAR_TOP = 5
RADAR_WEEK = re.compile(r"(\d{4})-W(\d{2})")
# Do mais grave para o mais leve: nível, nome no singular e no plural, título da seção.
RADAR_LEVELS = (
    ("off", "desativado", "desativados", "Desativado no site: 4 semanas ou mais sem responder"),
    ("red", "vermelho", "vermelhos", "Vermelho: 3 semanas sem responder"),
    ("orange", "laranja", "laranjas", "Laranja: 2 semanas sem responder"),
    ("yellow", "amarelo", "amarelos", "Amarelo: 1 semana sem responder"),
)
RADAR_SECTORS = (("reasoning", "Raciocínio"), ("coding", "Coding"))
MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro")


def _radar_report(now: datetime) -> Optional[dict]:
    try:
        with RADAR_WEEKLY.open("rb") as stream:
            report = json.loads(stream.read(RADAR_MAX_BYTES))
        at = parse_iso(report["at"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None
    if at is None or not timedelta(0) <= now - at <= RADAR_MAX_AGE:
        return None
    return report


def _radar_week(report: dict) -> Optional[al.Finding]:
    week = RADAR_WEEK.fullmatch(str(report.get("week")))
    models = report.get("models")
    if week is None or not isinstance(models, list):
        return None
    counts, sections, worst = [], [], "aviso"
    for level, one, many, title in RADAR_LEVELS:
        lines = [f"{m.get('model')} ({m.get('provider')})" for m in models
                 if isinstance(m, dict) and m.get("level") == level]
        if not lines:
            continue
        if level in ("off", "red"):
            worst = "critico"
        counts.append(f"{len(lines)} {one if len(lines) == 1 else many}")
        sections.append({"titulo": title, "linhas": [al.one_line(line) for line in lines]})
    if not counts:
        return None
    return al.Finding(f"radar.semana:{week[0]}", "radar.semana", worst,
                      f"Huggin Radar, semana {int(week[2])} de {week[1]}: {', '.join(counts)}",
                      detail={"secoes": sections}, project=RADAR_PROJECT)


def _score(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _radar_month(report: dict, now: datetime) -> Optional[al.Finding]:
    top = report.get("top")
    if not isinstance(top, dict):
        return None
    local = now.astimezone(cronexpr.zone("America/Sao_Paulo"))
    sections = []
    for sector, title in RADAR_SECTORS:
        rows = [r for r in top.get(sector) or [] if isinstance(r, dict) and isinstance(r.get("score"), (int, float))]
        lines = [f"{n}. {r.get('model')}: {_score(r['score'])} ({', '.join(map(str, r.get('providers') or []))})"
                 for n, r in enumerate(rows[:RADAR_TOP], 1)]
        if not rows:
            lines.append("Nenhum modelo gratuito tem nota neste ranking.")
        elif len(rows) < RADAR_TOP:
            lines.append("Só 1 modelo gratuito tem nota neste ranking." if len(rows) == 1
                         else f"Só {len(rows)} modelos gratuitos têm nota neste ranking.")
        sections.append({"titulo": title, "linhas": [al.one_line(line) for line in lines]})
    if report.get("benchmark"):
        sections.append({"titulo": "Fonte das notas", "linhas": [al.one_line(report["benchmark"], 120)]})
    return al.Finding(f"radar.mensal:{local:%Y-%m}", "radar.mensal", "info",
                      f"Huggin Radar, melhores modelos gratuitos de {MONTHS[local.month - 1]} de {local.year}",
                      detail={"secoes": sections}, project=RADAR_PROJECT)


def detect_radar(ctx: Context) -> Optional[al.Result]:
    """Mensagem da última semana fechada e lista do mês, do resumo que o Radar grava. A lista só nasce com um canal
    de e-mail ligado: é evento único, e nascer sem canal gastaria o mês sem enviar."""
    report = _radar_report(ctx.now)
    if report is None:
        return None
    findings = [_radar_week(report)]
    if ctx.conn.execute("SELECT 1 FROM channels WHERE kind = 'email' AND enabled = 1").fetchone():
        findings.append(_radar_month(report, ctx.now))
    return al.Result(findings=[f for f in findings if f is not None])


REGISTRY: list[Detector] = [
    Detector("rotina.falhou", ("rotina.falhou",), "evento", "run.failed final abre; run.succeeded resolve",
             detect_routine_failed),
    Detector("rotina.pausada", ("rotina.pausada",), "estado", "rotina pausada pelo portão", detect_routine_paused),
    Detector("relogio", ("relogio.parado",), "estado", "batimento do tick (engine_state.tick_last_at) mais velho que "
             "o prazo; checado também pelo passo de entrega (outro processo)", detect_clock,
             where=("tick", "entrega")),
    Detector("job.aprovacao", ("job.aprovacao_atrasada",), "estado", "job requested há mais que o prazo",
             detect_pending_approval),
    Detector("publicacao", ("publicacao.prod.concluida", "publicacao.prod.falhou", "publicacao.homol.concluida",
                            "publicacao.homol.falhou"), "evento",
             "deploys com env (ok/falhou) e project_changes de homol/prod (concluída)", detect_publication),
    Detector("tarefa.danger", ("tarefa.danger",), "estado", "alta sem responsável, em andamento parada, bloqueada "
             "por dependência parada (prazos configuráveis)", detect_task_danger),
    Detector("cofre", ("cofre.broker_fora", "cofre.trancado_em_uso"), "estado",
             "último run do coletor vault (motivo broker_fora); trancado só se rotina usa o cofre", detect_vault),
    Detector("backup", ("backup.atrasado",), "estado", "derive.backup_signal (faixa do usuário)", detect_backup),
    Detector("certificado", ("certificado.vencendo",), "estado", "derive.cert_level (faixa do usuário)", detect_cert),
    Detector("servico", ("servico.fora",), "estado", "serviços do último infra_sample e contêineres do docker",
             detect_services),
    Detector("cota", ("cota.agente",), "estado", "janelas por provedor (quota_alert_windows), contas cadastradas "
             "(quota_contas), faixa da régua do usuário (thresholds.quota)", detect_quota),
    Detector("rotina.aviso", ("rotina.aviso",), "estado", "rotina ativa com so_avisar efetiva cujo último disparo "
             "foi só avisar; severidade da regra", detect_routine_notice),
    Detector("disco", ("disco.enchendo",), "estado", "discos do último retrato do host (infra), régua thresholds.disk",
             detect_disk),
    Detector("git.main", ("git.main_a_frente_de_prod",), "estado", "main local (git_state.main_commit) diferente do "
             "último deploy ok em prod (deploys.commit_sha)", detect_main_ahead),
    Detector("deploy.backup", ("deploy.sem_backup",), "evento", "deploy novo em prod sem backup ok na faixa "
             "thresholds.backup no momento do deploy; resolve com o sinal de backup verde", detect_deploy_backup),
    Detector("triagem.rodada", ("triagem.rodada_atrasada",), "estado", "eventos de alerta abertos da triagem de "
             "notícias (texto iniciado pelo código da rodada); resolve com o evento", detect_overdue_triage),
    Detector("radar", ("radar.semana", "radar.mensal"), "evento", "resumo gravado pelo Huggin Radar: níveis da "
             "semana fechada e cinco melhores do mês", detect_radar),
    Detector("seguranca.login", ("seguranca.login_serie",), "estado", "login_attempts na janela (prazos)",
             detect_login_burst),
]
