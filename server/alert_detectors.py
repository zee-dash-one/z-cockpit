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
from typing import Callable, Optional

from server import alerts as al
from server import derive
from server.collectors import iso, parse_iso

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
    for r in conn.execute(q + "t.status IN ('aberta', 'em_andamento') AND t.depends_on IS NOT NULL AND "
                          "t.scope = 'projeto' LIMIT 2000"):
        try:
            deps = json.loads(r["depends_on"])
        except (ValueError, TypeError):
            continue
        if not isinstance(deps, list):
            continue
        for code in deps[:20]:
            if not isinstance(code, str):
                continue
            d = conn.execute("SELECT status, updated_at FROM tasks WHERE scope = 'projeto' AND project_id = ? AND "
                             "code = ?", (r["project_id"], code)).fetchone()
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
WINDOW_PT = {"daily": "diária", "weekly": "semanal", "monthly": "mensal"}


def quota_rows(conn) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT q.provider, q.window, q.used, q.lim, q.ts FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas WHERE window IN ('daily', 'weekly', 'monthly') "
        "GROUP BY provider, window) m ON m.mid = q.id").fetchall()


def detect_quota(ctx: Context) -> Optional[al.Result]:
    """Só as janelas configuradas por provedor (padrão semanal e mensal). Conta cadastrada (ex.: OpenRouter): a linha
    é `<provedor>-<conta>:<unidade>` e o limite é o do cadastro do hil, por conta, nunca o total."""
    d = ctx.derived()
    if derive._collector_gap(d["collectors"], "quotas"):
        return None
    win = ctx.settings["quota_alert_windows"]
    band = ctx.settings["quota_faixa"]
    accounts = ctx.settings["quota_contas"]["provedores"]
    res = al.Result(complete=True)
    for r in quota_rows(ctx.conn):
        agent, _, unit = r["provider"].partition(":")
        base, account, limit = agent, None, r["lim"]
        if "-" in agent and agent.split("-", 1)[0] in accounts:
            base, account = agent.split("-", 1)
            spec = accounts[base]
            match = [c for c in spec["contas"] if c["nome"] == account]
            if not match or unit != spec["unidade"]:
                continue                 # conta fora do cadastro: o hil decide se entra
            limit = match[0]["limite"]
        elif agent in accounts:
            continue                     # provedor por conta: o total não alerta, só cada conta
        if r["window"] not in win["por_provedor"].get(base, win["padrao"]):
            continue
        if not limit or limit <= 0 or limit >= NO_CEILING or r["used"] is None:
            continue
        pct = 100.0 * r["used"] / limit
        sev = "critico" if pct > band["critico_pct"] else "aviso" if pct >= band["aviso_pct"] else None
        if sev is None:
            continue
        who = f"{base} conta {account}" if account else r["provider"]
        res.findings.append(al.Finding(
            f"cota.agente:{r['provider']}:{r['window']}", "cota.agente", sev,
            f"cota {who} ({WINDOW_PT.get(r['window'], r['window'])}) em {pct:.0f}% de {limit} "
            f"(aviso a partir de {band['aviso_pct']}%, crítico acima de {band['critico_pct']}%)",
            agent=base if base in ("claude", "codex", "gemini", "opencode", "agy") else None,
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
             "(quota_contas), faixa quota_faixa", detect_quota),
    Detector("seguranca.login", ("seguranca.login_serie",), "estado", "login_attempts na janela (prazos)",
             detect_login_burst),
]
