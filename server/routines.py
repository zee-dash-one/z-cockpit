"""Rotinas (plano 09, fase 1): o relógio único (`tick`), disparos, tentativas e a espinha de eventos.

`python -m server.routines --tick` (timer de 1 min, z-cockpit-tick) faz, nesta ordem:

1. fecha disparos `processando` largados (tick morto no meio);
2. confere disparos `aguardando` um job (ação de job único): concluído, falhou (classifica e talvez tenta de novo),
   rejeitado/expirado (cancelado) ou sem batimento além do limite (`run.timeout`);
3. reivindica, numa transação curta BEGIN IMMEDIATE, as novas tentativas vencidas e as rotinas vencidas
   (compare-and-set em `next_due_at` + UNIQUE(routine_id, scheduled_for, attempt): dois ticks ao mesmo tempo
   não duplicam);
4. para cada disparo reivindicado: portão (server/gate.py) e, se passou, a ação do vocabulário fechado.

A rotina nunca executa comando: a ação cria jobs pelo caminho de sempre (permissão do agente, aprovação, runner).
Só SQLite: sem rede, sem agente, sem subprocesso. Tick acima de 5 s grava `tick.slow`.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from server import cronexpr, gate
from server import jobs_core as jc
from server.collectors import iso, parse_iso
from server.collectors._util import redact
from server.db import connect, migrate

SLOW_TICK_S = 5.0
STALE_PROCESSING = timedelta(minutes=10)
LATE_AFTER = timedelta(minutes=2)
MESSAGE_MAX = 500
DETAIL_MAX = 4000
RESULT_MAX = 16_000
INTERVAL_MAX_MIN = 10_080         # 7 dias
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,59}$")
EVENT_TRIGGERS = ("git.main_changed",)     # gatilho `evento`: só modelado nesta fase
OWNERS = ("servidor",) + jc.AGENTS
SEVERITIES = ("info", "aviso", "critico")

EVENT_KINDS = (
    "routine.created", "routine.updated", "routine.paused", "routine.resumed", "routine.deleted", "routine.due",
    "routine.manual_requested", "routine.notice", "rule.set", "rule.deleted", "settings.updated",
    "gate.passed", "gate.queued", "gate.skipped",
    "job.created", "run.started", "run.succeeded", "run.failed", "run.timeout", "run.retry_scheduled",
    "run.cancelled", "dispatch.agent_paused", "tick.slow",
    # fase 2 (alertas): o motor de alertas grava estes e nunca os consome (não se realimenta)
    "alert.raised", "alert.resolved", "alert.reminded", "alert.acknowledged", "alert.dismissed", "alert.task",
    "channel.set", "channel.test", "notify_rule.set", "notify_rule.deleted", "alert_settings.updated",
    "delivery.failed",
    # comando de operador (python -m server.routines_cli): rotinas de exemplo criadas ou removidas
    "seed.examples",
    # gestão dos docs (fase 2): server.knowledge_ops.EVENT_KINDS (gravados por lá, sem conteúdo)
    "knowledge.change.proposed", "knowledge.change.approved", "knowledge.change.rejected", "knowledge.change.expired",
    "knowledge.change.applied", "knowledge.change.failed",
)

DEFAULT_SETTINGS: dict[str, Any] = {"max_agent_jobs": 5, "max_script_jobs": 2, "heartbeat_timeout_min": 30,
                                    "max_retries": 3, "retry_delays_min": [1, 5, 30], "max_fires_per_tick": 10}

_monotonic = time.monotonic


class RoutineError(ValueError):
    """Pedido recusado; `errors` = [{"field", "message"}] em português; `status` 422 ou 409."""

    def __init__(self, errors: list[dict], status: int = 422):
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))
        self.errors = errors
        self.status = status


# ---------------------------------------------------------------- eventos (só INSERT, redigidos)

_SECRET_KEY = re.compile(r"(?i)(token|password|passwd|senha|secret|segredo|api[_-]?key|authorization|cookie|"
                         r"credential|credencia|private[_-]?key)")


def _clean(obj: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "…"
    if isinstance(obj, dict):
        out = {}
        for i, (k, v) in enumerate(obj.items()):
            if i >= 50:
                out["…"] = "truncado"
                break
            key = redact(str(k))[:80]
            out[key] = "***" if _SECRET_KEY.search(key) else _clean(v, depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [_clean(v, depth + 1) for v in list(obj)[:50]]
    if obj is None or isinstance(obj, (bool, int, float)):
        return obj
    return redact(str(obj))[:500]


def _detail_json(detail: Optional[dict]) -> Optional[str]:
    if detail is None:
        return None
    blob = json.dumps(_clean(detail), ensure_ascii=False, sort_keys=True, default=str)
    if len(blob) > DETAIL_MAX:
        blob = json.dumps({"truncado": True, "resumo": blob[:DETAIL_MAX // 3]}, ensure_ascii=False)
    return blob


def _result_json(result: dict) -> str:
    """Resultado compacto do disparo: lista de jobs criados e contagem dos pulados por motivo."""
    compact = {k: v for k, v in result.items() if k not in ("created", "skipped")}
    if "created" in result:
        compact["created"] = [{k: c.get(k) for k in ("task_id", "ref", "agent", "tier", "job_id", "state")}
                              for c in result["created"]]
    if "skipped" in result:
        by: dict[str, int] = {}
        for item in result["skipped"]:
            reason = str(item.get("reason", ""))[:120]
            by[reason] = by.get(reason, 0) + 1
        compact["skipped_by_reason"] = by
    blob = json.dumps(_clean(compact), ensure_ascii=False, sort_keys=True, default=str)
    if len(blob) > RESULT_MAX:
        blob = json.dumps({"truncado": True, "created": len(result.get("created", [])),
                           "skipped": len(result.get("skipped", []))})
    return blob


def emit(conn: sqlite3.Connection, kind: str, message: str, *, severity: str = "info",
         routine_id: Optional[int] = None, run_id: Optional[int] = None, job_id: Optional[int] = None,
         agent: Optional[str] = None, detail: Optional[dict] = None) -> None:
    """Grava um evento na espinha. Não faz commit (quem chama decide a transação)."""
    if kind not in EVENT_KINDS:
        raise ValueError(f"tipo de evento fora da lista: {kind[:40]!r}")
    if severity not in SEVERITIES:
        raise ValueError("severidade inválida")
    msg = redact(" ".join(str(message).split()))[:MESSAGE_MAX]
    conn.execute("INSERT INTO pipeline_events (ts, kind, severity, message, routine_id, run_id, job_id, agent, "
                 "detail_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (iso(jc.utcnow()), kind, severity, msg, routine_id, run_id, job_id,
                  redact(agent)[:40] if agent else None, _detail_json(detail)))


# ---------------------------------------------------------------- configuração global (padrões do Hil)

class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    max_agent_jobs: int = Field(ge=1, le=8)
    max_script_jobs: int = Field(ge=1, le=16)
    heartbeat_timeout_min: int = Field(ge=1, le=1440)
    max_retries: int = Field(ge=0, le=3)
    retry_delays_min: list[int] = Field(min_length=1, max_length=3)
    max_fires_per_tick: int = Field(ge=1, le=100)

    @field_validator("retry_delays_min")
    @classmethod
    def _delays(cls, v: list[int]) -> list[int]:
        if any(d < 1 or d > 1440 for d in v):
            raise ValueError("cada espera entre 1 e 1440 minutos")
        return v

    @model_validator(mode="after")
    def _enough(self):
        if len(self.retry_delays_min) < self.max_retries:
            raise ValueError("informe uma espera para cada nova tentativa")
        return self


def get_settings(conn: sqlite3.Connection) -> dict:
    """Padrões globais. Valor ausente ou inválido no banco = padrão do código (falha segura)."""
    out = dict(DEFAULT_SETTINGS)
    try:
        rows = conn.execute("SELECT key, value_json FROM routine_settings").fetchall()
    except sqlite3.Error:
        return out
    for r in rows:
        if r["key"] not in DEFAULT_SETTINGS:
            continue
        try:
            cand = {**out, r["key"]: json.loads(r["value_json"])}
            SettingsIn.model_validate(cand)
        except (ValueError, TypeError, ValidationError):
            continue
        out = cand
    return out


def set_settings(conn: sqlite3.Connection, data: Any, *, actor: str) -> dict:
    if not isinstance(data, dict):
        raise RoutineError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        clean = SettingsIn.model_validate(data).model_dump()
    except ValidationError as exc:
        raise RoutineError(gate.errors_pt(exc)) from None
    now = iso(jc.utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        for k, v in clean.items():
            conn.execute("INSERT INTO routine_settings (key, value_json, updated_by, updated_at) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, "
                         "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                         (k, json.dumps(v), actor, now))
        emit(conn, "settings.updated", f"padrões das rotinas alterados por {actor}", detail=clean)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return clean


def concurrency_limits(conn: sqlite3.Connection) -> tuple[int, int]:
    s = get_settings(conn)
    return s["max_agent_jobs"], s["max_script_jobs"]


# ---------------------------------------------------------------- ações (vocabulário fechado)

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DespacharParams(_Strict):
    max_jobs: int = Field(default=5, ge=1, le=50)


class RodarAgenteParams(_Strict):
    agente: Literal[*jc.AGENTS]   # só os que rodam sozinhos; a lista vem do cadastro de agentes (fonte única)
    tier: jc.Tier
    tarefa_id: int = Field(ge=1)


class ScriptZcronParams(_Strict):
    script: str = Field(min_length=1, max_length=64)

    @field_validator("script")
    @classmethod
    def _name(cls, v: str) -> str:
        if not jc.TARGET_RE.match(v):
            raise ValueError("nome de script inválido (use o nome da allowlist do servidor)")
        return v


class ColetorParams(_Strict):
    coletor: Literal["git", "http", "tls", "docker", "todo", "adr", "quotas", "backups", "infra", "knowledge",
                     "sqlite", "notificacoes", "rede", "vault"]


class ActionSpec:
    """Tipo de ação. `run(conn, *, routine, run, decision, now) -> dict`. `single_job`: a ação cria um job só e o
    disparo espera o resultado dele (`aguardando`); senão o disparo termina quando a ação volta."""

    def __init__(self, name: str, params: type[BaseModel], *, implemented: bool, idempotent: bool,
                 single_job: bool, uses_agent: bool, description: str,
                 run: Optional[Callable[..., dict]] = None, uses_vault: bool = False):
        self.name, self.params, self.implemented = name, params, implemented
        self.idempotent, self.single_job, self.uses_agent = idempotent, single_job, uses_agent
        self.description, self.run = description, run
        self.uses_vault = uses_vault          # precisa do cofre destrancado (alerta "cofre trancado em uso")

    def public(self) -> dict:
        return {"implemented": self.implemented, "idempotent": self.idempotent, "single_job": self.single_job,
                "uses_agent": self.uses_agent, "uses_vault": self.uses_vault, "description": self.description,
                "params_schema": self.params.model_json_schema()}


def _run_despachar(conn: sqlite3.Connection, *, routine: sqlite3.Row, run: sqlite3.Row, decision: gate.Decision,
                   now: datetime) -> dict:
    from server import routine_dispatch

    params = DespacharParams.model_validate(json.loads(routine["action_params_json"]))
    return routine_dispatch.run(conn, max_jobs=params.max_jobs, now=now, approval=decision.approval,
                                sensitive=decision.sensitive, routine_name=routine["name"],
                                routine_id=routine["id"], run_id=run["id"])


class ResumoParams(_Strict):
    pass


def _run_resumo(conn: sqlite3.Connection, *, routine: sqlite3.Row, run: sqlite3.Row, decision: gate.Decision,
                now: datetime) -> dict:
    from server import alerts

    return alerts.daily_summary_action(conn, now=now, timezone=routine["timezone"], routine_id=routine["id"])


def _run_script(conn: sqlite3.Connection, *, routine: sqlite3.Row, run: sqlite3.Row, decision: gate.Decision,
                now: datetime) -> dict:
    """Cria o job do script fixo (alvo da lista do servidor). Quem executa é o runner de scripts."""
    name = ScriptZcronParams.model_validate(json.loads(routine["action_params_json"])).script
    if name not in jc.load_targets()["script"]:
        raise ValueError(f"script {name} fora da allowlist do servidor")
    ask = decision.approval == "sempre_humana"
    actor, ts = f"rotina:{routine['name']}", iso(now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        job_id = conn.execute(
            "INSERT INTO jobs (kind, summary, payload_json, state, requested_by, requested_at, approved_by, "
            "approved_at, routine_run_id) VALUES ('script', ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"Script {name} (rotina {routine['name']})"[:200], json.dumps({"target": name}),
             "requested" if ask else "approved", actor, ts, None if ask else actor, None if ask else ts,
             run["id"])).lastrowid
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return {"job_id": job_id}


def _run_agente(conn: sqlite3.Connection, *, routine: sqlite3.Row, run: sqlite3.Row, decision: gate.Decision,
                now: datetime) -> dict:
    """Entrega uma tarefa (simples ou recorrente) a um agente, pelas mesmas permissões do despacho."""
    from server import routine_dispatch

    params = RodarAgenteParams.model_validate(json.loads(routine["action_params_json"]))
    out = routine_dispatch.run(conn, max_jobs=1, now=now, approval=decision.approval, sensitive=decision.sensitive,
                               routine_name=routine["name"], routine_id=routine["id"], run_id=run["id"],
                               only={"task_id": params.tarefa_id, "agent": params.agente, "tier": params.tier})
    if out["created"]:
        return {"job_id": out["created"][0]["job_id"]}
    # nada foi entregue: o disparo falha com o motivo, em vez de aparecer como "deu certo"
    raise ValueError("; ".join(s["reason"] for s in out["skipped"]) or out["stopped"] or "nada foi despachado")


ACTIONS: dict[str, ActionSpec] = {
    "despachar_tarefas": ActionSpec(
        "despachar_tarefas", DespacharParams, implemented=True, idempotent=True, single_job=False, uses_agent=False,
        description="pega tarefas prontas e cria jobs de despacho pela permissão de cada agente (era o task_cron)",
        run=_run_despachar),
    "resumo_diario": ActionSpec(
        "resumo_diario", ResumoParams, implemented=True, idempotent=True, single_job=False, uses_agent=False,
        description="script fixo, sem agente: junta alertas info/aviso abertos e resolvidos do dia, jobs, tarefas, "
                    "cota e mudanças, e entrega pelos canais do resumo (sininho e e-mail)",
        run=_run_resumo),
    "rodar_agente": ActionSpec(
        "rodar_agente", RodarAgenteParams, implemented=True, idempotent=False, single_job=True, uses_agent=True,
        description="entrega uma tarefa (simples ou recorrente) a um agente, pelas permissões dele",
        run=_run_agente),
    "script_zcron": ActionSpec(
        "script_zcron", ScriptZcronParams, implemented=True, idempotent=True, single_job=True, uses_agent=False,
        description="roda um script fixo da allowlist do servidor (substitui o cron), sem agente",
        run=_run_script),
    "coletor": ActionSpec(
        "coletor", ColetorParams, implemented=False, idempotent=True, single_job=True, uses_agent=False,
        description="pede uma coleta (modelada; vem depois)"),
}


def validate_action(kind: Any, params: Any) -> dict:
    if kind not in ACTIONS:
        raise RoutineError([{"field": "action.kind",
                             "message": f"ação fora do vocabulário (use: {', '.join(ACTIONS)})"}])
    spec = ACTIONS[kind]
    if not isinstance(params, dict):
        raise RoutineError([{"field": "action.params", "message": "precisa ser um objeto JSON"}])
    try:
        clean = spec.params.model_validate(params).model_dump()
    except ValidationError as exc:
        raise RoutineError(gate.errors_pt(exc, "action.params")) from None
    if not spec.implemented:
        raise RoutineError([{"field": "action.kind", "message": f"ação {kind} modelada, ainda não implementada"}])
    return clean


# ---------------------------------------------------------------- gatilho e próximo disparo

# Gatilhos por evento: nome -> SELECT do instante do acontecimento mais novo depois do cursor. Jobs e alertas que
# nasceram de rotinas por evento ficam de fora, para uma não acordar a outra em círculo.
_EVENT_ROUTINES = "SELECT id FROM routines WHERE trigger_kind = 'evento'"
EVENTS: dict[str, str] = {
    "tarefa_aprovada": "SELECT MAX(ts) FROM task_events WHERE action = 'approve' AND julianday(ts) > julianday(?)",
    "execucao_terminou": "SELECT MAX(ended_at) FROM jobs WHERE kind = 'run_agent' AND state IN ('done', 'failed') "
                         "AND julianday(ended_at) > julianday(?) AND COALESCE(routine_run_id, 0) NOT IN "
                         f"(SELECT id FROM routine_runs WHERE routine_id IN ({_EVENT_ROUTINES}))",
    "alerta_aberto": "SELECT MAX(first_at) FROM alerts WHERE julianday(first_at) > julianday(?) "
                     f"AND COALESCE(routine_id, 0) NOT IN ({_EVENT_ROUTINES})",
}


def validate_trigger(kind: Any, expr: Any, tz: Any) -> tuple[str, str, str]:
    try:
        tz = cronexpr.check_timezone(tz)
    except cronexpr.CronError as exc:
        raise RoutineError([{"field": "trigger.timezone", "message": str(exc)}]) from None
    if kind == "cron":
        try:
            return kind, cronexpr.validate(expr), tz
        except cronexpr.CronError as exc:
            raise RoutineError([{"field": "trigger.expr", "message": str(exc)}]) from None
    if kind == "intervalo":
        if not isinstance(expr, str) or not re.fullmatch(r"[0-9]{1,5}", expr) or not 1 <= int(expr) <= INTERVAL_MAX_MIN:
            raise RoutineError([{"field": "trigger.expr",
                                 "message": f"intervalo em minutos, de 1 a {INTERVAL_MAX_MIN} (só dígitos)"}])
        return kind, str(int(expr)), tz
    if kind == "evento":
        if expr not in EVENTS:
            raise RoutineError([{"field": "trigger.expr", "message": f"evento fora da lista ({', '.join(EVENTS)})"}])
        return kind, expr, tz
    raise RoutineError([{"field": "trigger.kind", "message": "gatilho fora da lista (cron, intervalo, evento)"}])


def compute_next(trigger_kind: str, expr: str, tz: str, now: datetime) -> Optional[datetime]:
    """Próximo disparo (UTC) estritamente depois de `now`. Levanta CronError/RoutineError."""
    if trigger_kind == "cron":
        return cronexpr.next_after(cronexpr.parse(expr), now, tz)
    if trigger_kind == "intervalo":
        validate_trigger("intervalo", expr, tz)
        return now + timedelta(minutes=int(expr))
    return None


# ---------------------------------------------------------------- criação e edição (chamadas pela rota)

class TriggerIn(_Strict):
    kind: str = Field(max_length=20)
    expr: str = Field(max_length=200)
    timezone: str = Field(default="America/Sao_Paulo", max_length=64)


class ActionIn(_Strict):
    kind: str = Field(max_length=40)
    params: dict = Field(default_factory=dict)


class RoutineIn(_Strict):
    name: str = Field(max_length=60)
    description: str = Field(default="", max_length=1000)
    owner: str = Field(default="servidor", max_length=40)
    trigger: TriggerIn
    action: ActionIn
    enabled: bool = True
    max_retries: Optional[int] = Field(default=None, ge=0, le=3)
    retry_delays_min: Optional[list[int]] = Field(default=None, min_length=1, max_length=3)
    heartbeat_timeout_min: Optional[int] = Field(default=None, ge=1, le=1440)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not NAME_RE.match(v):
            raise ValueError("nome com 2 a 60 caracteres: letras minúsculas, dígitos, - e _")
        return v

    @field_validator("owner")
    @classmethod
    def _owner(cls, v: str) -> str:
        if v not in OWNERS:
            raise ValueError(f"dono fora da lista ({', '.join(OWNERS)})")
        return v

    @field_validator("retry_delays_min")
    @classmethod
    def _delays(cls, v):
        if v is not None and any(d < 1 or d > 1440 for d in v):
            raise ValueError("cada espera entre 1 e 1440 minutos")
        return v


class RoutinePatch(_Strict):
    description: Optional[str] = Field(default=None, max_length=1000)
    trigger: Optional[TriggerIn] = None
    action_params: Optional[dict] = None
    enabled: Optional[bool] = None
    max_retries: Optional[int] = Field(default=None, ge=0, le=3)
    retry_delays_min: Optional[list[int]] = Field(default=None, min_length=1, max_length=3)
    heartbeat_timeout_min: Optional[int] = Field(default=None, ge=1, le=1440)

    @field_validator("retry_delays_min")
    @classmethod
    def _delays(cls, v):
        if v is not None and any(d < 1 or d > 1440 for d in v):
            raise ValueError("cada espera entre 1 e 1440 minutos")
        return v


def _parse(model: type[BaseModel], data: Any) -> BaseModel:
    if not isinstance(data, dict):
        raise RoutineError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise RoutineError(gate.errors_pt(exc)) from None


def routine_dict(row: sqlite3.Row) -> dict:
    try:
        params = json.loads(row["action_params_json"])
    except (ValueError, TypeError):
        params = None
    try:
        delays = json.loads(row["retry_delays_json"]) if row["retry_delays_json"] else None
    except (ValueError, TypeError):
        delays = None
    return {
        "id": row["id"], "name": row["name"], "description": row["description"], "owner": row["owner"],
        "trigger": {"kind": row["trigger_kind"], "expr": row["trigger_expr"], "timezone": row["timezone"]},
        "action": {"kind": row["action_kind"], "params": params,
                   "implemented": bool(ACTIONS.get(row["action_kind"]) and ACTIONS[row["action_kind"]].implemented)},
        "enabled": bool(row["enabled"]), "paused_at": row["paused_at"], "paused_by": row["paused_by"],
        "paused_reason": row["paused_reason"], "fail_streak": row["fail_streak"],
        "next_due_at": row["next_due_at"], "last_due_at": row["last_due_at"],
        "max_retries": row["max_retries"], "retry_delays_min": delays,
        "heartbeat_timeout_min": row["heartbeat_timeout_min"],
        "created_by": row["created_by"], "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def create_routine(conn: sqlite3.Connection, data: Any, *, actor: str) -> int:
    body = _parse(RoutineIn, data)
    kind, expr, tz = validate_trigger(body.trigger.kind, body.trigger.expr, body.trigger.timezone)
    params = validate_action(body.action.kind, body.action.params)
    now = jc.utcnow()
    nxt = compute_next(kind, expr, tz, now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("SELECT 1 FROM routines WHERE name = ? AND deleted_at IS NULL", (body.name,)).fetchone():
            raise RoutineError([{"field": "name", "message": "já existe uma rotina com esse nome"}], status=409)
        rid = conn.execute(
            "INSERT INTO routines (name, description, owner, trigger_kind, trigger_expr, timezone, action_kind, "
            "action_params_json, enabled, next_due_at, max_retries, retry_delays_json, "
            "heartbeat_timeout_min, created_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (body.name, redact(body.description), body.owner, kind, expr, tz, body.action.kind,
             json.dumps(params, sort_keys=True), int(body.enabled), iso(nxt) if nxt else None,
             body.max_retries, json.dumps(body.retry_delays_min) if body.retry_delays_min else None,
             body.heartbeat_timeout_min, actor, iso(now), iso(now))).lastrowid
        emit(conn, "routine.created", f"rotina {body.name} criada por {actor} ({kind} {expr}, ação {body.action.kind})",
             routine_id=rid, detail={"trigger": {"kind": kind, "expr": expr, "timezone": tz},
                                     "action": body.action.kind, "params": params})
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise RoutineError([{"field": "name", "message": "já existe uma rotina com esse nome"}], status=409) from None
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return rid


def get_routine(conn: sqlite3.Connection, rid: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM routines WHERE id = ? AND deleted_at IS NULL", (rid,)).fetchone()


def update_routine(conn: sqlite3.Connection, rid: int, data: Any, *, actor: str) -> bool:
    body = _parse(RoutinePatch, data)
    sent = body.model_fields_set
    if not sent:
        raise RoutineError([{"field": "(corpo)", "message": "nada para alterar"}])
    row = get_routine(conn, rid)
    if row is None:
        return False
    sets: dict[str, Any] = {}
    if "description" in sent:
        sets["description"] = redact(body.description or "")
    if "trigger" in sent:
        if body.trigger is None:
            raise RoutineError([{"field": "trigger", "message": "não pode ser null"}])
        kind, expr, tz = validate_trigger(body.trigger.kind, body.trigger.expr, body.trigger.timezone)
        sets.update(trigger_kind=kind, trigger_expr=expr, timezone=tz)
    if "action_params" in sent:
        sets["action_params_json"] = json.dumps(validate_action(row["action_kind"], body.action_params), sort_keys=True)
    if "enabled" in sent:
        if body.enabled is None:
            raise RoutineError([{"field": "enabled", "message": "precisa ser true ou false"}])
        sets["enabled"] = int(body.enabled)
    for f in ("max_retries", "heartbeat_timeout_min"):
        if f in sent:
            sets[f] = getattr(body, f)
    if "retry_delays_min" in sent:
        sets["retry_delays_json"] = json.dumps(body.retry_delays_min) if body.retry_delays_min else None
    now = jc.utcnow()
    if "trigger" in sent:
        nxt = compute_next(sets["trigger_kind"], sets["trigger_expr"], sets["timezone"], now)
        sets["next_due_at"] = iso(nxt) if nxt else None
    sets["updated_at"] = iso(now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        cols = ", ".join(f"{k} = ?" for k in sets)
        n = conn.execute(f"UPDATE routines SET {cols} WHERE id = ? AND deleted_at IS NULL",
                         (*sets.values(), rid)).rowcount
        if n != 1:
            conn.rollback()
            return False
        emit(conn, "routine.updated", f"rotina {row['name']} alterada por {actor} ({', '.join(sorted(sent))})",
             routine_id=rid, detail={k: v for k, v in sets.items() if k != "updated_at"})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return True


def pause(conn: sqlite3.Connection, rid: int, *, actor: str, reason: str = "pausada pelo hil") -> bool:
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = get_routine(conn, rid)
        if row is None:
            conn.rollback()
            return False
        if row["paused_at"] is None:
            conn.execute("UPDATE routines SET paused_at = ?, paused_by = ?, paused_reason = ?, updated_at = ? "
                         "WHERE id = ?", (iso(jc.utcnow()), actor, reason[:200], iso(jc.utcnow()), rid))
            emit(conn, "routine.paused", f"rotina {row['name']} pausada por {actor}: {reason}", severity="info",
                 routine_id=rid)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return True


def resume(conn: sqlite3.Connection, rid: int, *, actor: str) -> bool:
    """Só o hil chama (a rota exige sessão local). Zera a sequência de falhas e recalcula o próximo disparo."""
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = get_routine(conn, rid)
        if row is None:
            conn.rollback()
            return False
        try:
            nxt = compute_next(row["trigger_kind"], row["trigger_expr"], row["timezone"], now)
        except (cronexpr.CronError, RoutineError):
            conn.rollback()
            raise RoutineError([{"field": "trigger", "message": "gatilho inválido: corrija antes de retomar"}])
        conn.execute("UPDATE routines SET paused_at = NULL, paused_by = NULL, paused_reason = NULL, fail_streak = 0, "
                     "next_due_at = ?, updated_at = ? WHERE id = ?", (iso(nxt) if nxt else None, iso(now), rid))
        conn.execute("UPDATE routine_runs SET state = 'cancelado', ended_at = ?, reason = 'cancelada ao retomar' "
                     "WHERE routine_id = ? AND state = 'pendente'", (iso(now), rid))
        emit(conn, "routine.resumed", f"rotina {row['name']} retomada por {actor}", routine_id=rid,
             detail={"estava_pausada_por": row["paused_by"], "motivo": row["paused_reason"]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return True


def delete_routine(conn: sqlite3.Connection, rid: int, *, actor: str) -> bool:
    now = iso(jc.utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = get_routine(conn, rid)
        if row is None:
            conn.rollback()
            return False
        conn.execute("UPDATE routines SET deleted_at = ?, enabled = 0, next_due_at = NULL, updated_at = ? "
                     "WHERE id = ?", (now, now, rid))
        conn.execute("UPDATE routine_runs SET state = 'cancelado', ended_at = ?, reason = 'rotina apagada' "
                     "WHERE routine_id = ? AND state = 'pendente'", (now, rid))
        conn.execute("DELETE FROM gate_rules WHERE routine_id = ?", (rid,))
        emit(conn, "routine.deleted", f"rotina {row['name']} apagada por {actor}", severity="aviso", routine_id=rid)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return True


# ---------------------------------------------------------------- falhas e novas tentativas

def classify_exception(exc: BaseException) -> str:
    if isinstance(exc, (sqlite3.OperationalError, TimeoutError, ConnectionError)):
        return "transitoria"
    return "permanente"


_QUOTA = re.compile(r"(?i)(quota|cota|usage limit|limite de uso|exceeded your|limite di[aá]rio)")
_TRANSIENT = re.compile(r"(?i)(timeout|timed out|rate limit|too many requests|\b429\b|temporar|connection|rede|"
                        r"network|database is locked)")


# 124 = passou do limite; 75 (EX_TEMPFAIL) = o próprio script avisa que ficou incompleto e pode rodar de novo.
_RETRY_EXIT_CODES = (75, 124)


def classify_job(job: sqlite3.Row) -> str:
    text = job["error"] or ""
    if _QUOTA.search(text):
        return "cota"
    if job["exit_code"] in _RETRY_EXIT_CODES or _TRANSIENT.search(text):
        return "transitoria"
    return "permanente"


def retry_policy(*, idempotent: bool, failure_kind: str, job_kind: Optional[str], attempt: int,
                 max_retries: int, delays: list[int]) -> tuple[bool, int, str]:
    """(repete?, espera em min, motivo). Único lugar que decide nova tentativa."""
    if job_kind in jc.DOUBLE_CONFIRM_KINDS:
        return False, 0, "deploy e reinício de serviço nunca repetem sozinhos"
    if failure_kind != "transitoria":
        return False, 0, {"cota": "cota esgotada: não insiste (espera o reset ou o fallback)",
                          "timeout": "sem batimento: o processo pode estar vivo, não repete",
                          }.get(failure_kind, "falha permanente: sem nova tentativa")
    if not idempotent:
        return False, 0, "ação não idempotente: sem nova tentativa automática"
    if attempt - 1 >= max_retries:
        return False, 0, f"tentativas esgotadas ({max_retries})"
    return True, delays[min(attempt - 1, len(delays) - 1)], "falha transitória"


def _retry_conf(routine: sqlite3.Row, settings: dict) -> tuple[int, list[int], int]:
    max_retries = routine["max_retries"] if routine["max_retries"] is not None else settings["max_retries"]
    delays = settings["retry_delays_min"]
    if routine["retry_delays_json"]:
        try:
            raw = json.loads(routine["retry_delays_json"])
            if isinstance(raw, list) and raw and all(isinstance(d, int) and 1 <= d <= 1440 for d in raw):
                delays = raw
        except (ValueError, TypeError):
            pass
    hb = routine["heartbeat_timeout_min"] or settings["heartbeat_timeout_min"]
    return max(0, min(3, int(max_retries))), delays, hb


def _fail(conn: sqlite3.Connection, routine: sqlite3.Row, run: sqlite3.Row, *, failure_kind: str, error: str,
          now: datetime, settings: dict, job_kind: Optional[str] = None) -> bool:
    """Fecha o disparo como falho (dentro da transação aberta por quem chama). Devolve False se outro tick já fechou."""
    error = redact(error)[:300]
    n = conn.execute("UPDATE routine_runs SET state = 'falhou', failure_kind = ?, reason = ?, ended_at = ? "
                     "WHERE id = ? AND state IN ('processando', 'aguardando')",
                     (failure_kind, error, iso(now), run["id"])).rowcount
    if n != 1:
        return False
    spec = ACTIONS.get(routine["action_kind"])
    max_retries, delays, _ = _retry_conf(routine, settings)
    retry, wait, why = retry_policy(idempotent=bool(spec and spec.idempotent), failure_kind=failure_kind,
                                    job_kind=job_kind, attempt=run["attempt"], max_retries=max_retries, delays=delays)
    emit(conn, "run.failed", f"rotina {routine['name']} falhou (tentativa {run['attempt']}, {failure_kind}): {error}",
         severity="aviso", routine_id=routine["id"], run_id=run["id"], job_id=run["job_id"],
         detail={"tipo": failure_kind, "tentativa": run["attempt"], "erro": error, "decisao": why,
                 "nova_tentativa": retry})
    if retry:
        nb = now + timedelta(minutes=wait)
        new_id = conn.execute(
            "INSERT OR IGNORE INTO routine_runs (routine_id, scheduled_for, attempt, state, not_before, created_at) "
            "VALUES (?, ?, ?, 'pendente', ?, ?)",
            (routine["id"], run["scheduled_for"], run["attempt"] + 1, iso(nb), iso(now))).lastrowid
        emit(conn, "run.retry_scheduled", f"rotina {routine['name']}: nova tentativa {run['attempt'] + 1} "
             f"em {wait} min ({why})", severity="info", routine_id=routine["id"], run_id=new_id,
             detail={"tentativa": run["attempt"] + 1, "espera_min": wait, "nao_antes_de": iso(nb)})
        return True
    streak = (routine["fail_streak"] or 0) + 1
    conn.execute("UPDATE routines SET fail_streak = ? WHERE id = ?", (streak, routine["id"]))
    limit = gate.pause_after(conn, routine["id"])
    if limit is not None and streak >= limit:
        _pause_by_gate(conn, routine, f"{streak} falhas seguidas (regra pausa_por_falha: {limit}); só o hil retoma",
                       now)
    return True


def _pause_by_gate(conn: sqlite3.Connection, routine: sqlite3.Row, reason: str, now: datetime) -> None:
    n = conn.execute("UPDATE routines SET paused_at = ?, paused_by = 'portão', paused_reason = ?, updated_at = ? "
                     "WHERE id = ? AND paused_at IS NULL", (iso(now), reason[:200], iso(now), routine["id"])).rowcount
    if n == 1:
        emit(conn, "routine.paused", f"rotina {routine['name']} pausada pelo portão: {reason}", severity="aviso",
             routine_id=routine["id"], detail={"motivo": reason})


def _succeed(conn: sqlite3.Connection, routine: sqlite3.Row, run: sqlite3.Row, now: datetime, result: dict,
             from_state: str) -> None:
    n = conn.execute("UPDATE routine_runs SET state = 'concluido', ended_at = ?, result_json = ? "
                     "WHERE id = ? AND state = ?",
                     (iso(now), _result_json(result), run["id"], from_state)).rowcount
    if n == 1:
        conn.execute("UPDATE routines SET fail_streak = 0 WHERE id = ?", (routine["id"],))
        summary = (f"{len(result.get('created', []))} job(s) criado(s), {len(result.get('skipped', []))} pulado(s)"
                   if "created" in result else "concluído")
        emit(conn, "run.succeeded", f"rotina {routine['name']}: {summary}", routine_id=routine["id"],
             run_id=run["id"], job_id=run["job_id"],
             detail={k: v for k, v in result.items() if k in ("stopped", "paused_agents", "job_id")} or None)


# ---------------------------------------------------------------- tick

def _is_busy(exc: BaseException) -> bool:
    text = str(exc).lower()
    return isinstance(exc, sqlite3.OperationalError) and ("locked" in text or "busy" in text)


def _release(conn: sqlite3.Connection, run_ids: list[int], now: datetime) -> None:
    """Devolve à fila os disparos reivindicados que o portão ainda não decidiu (banco ocupado). Melhor esforço:
    se falhar, `_close_stale` faz o mesmo depois de 10 min."""
    if not run_ids:
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
        marks = ",".join("?" * len(run_ids))
        conn.execute(f"UPDATE routine_runs SET state = 'pendente', not_before = ?, started_at = NULL "
                     f"WHERE id IN ({marks}) AND state = 'processando' AND decision IS NULL", (iso(now), *run_ids))
        conn.commit()
    except sqlite3.OperationalError:
        if conn.in_transaction:
            conn.rollback()


def _close_stale(conn: sqlite3.Connection, now: datetime, settings: dict) -> None:
    rows = conn.execute("SELECT * FROM routine_runs WHERE state = 'processando' AND julianday(started_at) <= "
                        "julianday(?)", (iso(now - STALE_PROCESSING),)).fetchall()
    for run in rows:
        routine = conn.execute("SELECT * FROM routines WHERE id = ?", (run["routine_id"],)).fetchone()
        conn.execute("BEGIN IMMEDIATE")
        try:
            if run["decision"] is None:
                # o portão nunca decidiu: nada rodou. Volta para a fila, sem contar como falha.
                conn.execute("UPDATE routine_runs SET state = 'pendente', not_before = ?, started_at = NULL "
                             "WHERE id = ? AND state = 'processando'", (iso(now), run["id"]))
            elif routine is not None:
                _fail(conn, routine, run, failure_kind="permanente", error="disparo interrompido (tick parou no meio)",
                      now=now, settings=settings)
            conn.commit()
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise


def _reconcile(conn: sqlite3.Connection, now: datetime, settings: dict, res: dict) -> None:
    rows = conn.execute("SELECT * FROM routine_runs WHERE state = 'aguardando' ORDER BY id LIMIT 200").fetchall()
    for run in rows:
        routine = conn.execute("SELECT * FROM routines WHERE id = ?", (run["routine_id"],)).fetchone()
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (run["job_id"],)).fetchone() if run["job_id"] else None
        conn.execute("BEGIN IMMEDIATE")
        try:
            if routine is None:
                pass
            elif job is None:
                _fail(conn, routine, run, failure_kind="permanente", error="job do disparo não existe mais",
                      now=now, settings=settings)
            elif job["state"] == "done":
                _succeed(conn, routine, run, now, {"job_id": job["id"]}, "aguardando")
            elif job["state"] == "failed":
                _fail(conn, routine, run, failure_kind=classify_job(job),
                      error=f"job #{job['id']} {job['kind']} falhou (exit={job['exit_code']}): {job['error'] or ''}",
                      now=now, settings=settings, job_kind=job["kind"])
            elif job["state"] in ("rejected", "expired"):
                n = conn.execute("UPDATE routine_runs SET state = 'cancelado', ended_at = ?, reason = ? "
                                 "WHERE id = ? AND state = 'aguardando'",
                                 (iso(now), f"job {job['state']}", run["id"])).rowcount
                if n == 1:
                    emit(conn, "run.cancelled", f"rotina {routine['name']}: job #{job['id']} {job['state']}",
                         routine_id=routine["id"], run_id=run["id"], job_id=job["id"])
            elif job["state"] == "running":
                _, _, hb = _retry_conf(routine, settings)
                beat = parse_iso(job["heartbeat_at"]) or parse_iso(job["started_at"])
                if beat is not None and now - beat > timedelta(minutes=hb):
                    if _fail(conn, routine, run, failure_kind="timeout",
                             error=f"sem batimento há mais de {hb} min (job #{job['id']})",
                             now=now, settings=settings, job_kind=job["kind"]):
                        emit(conn, "run.timeout", f"rotina {routine['name']}: job #{job['id']} sem batimento há "
                             f"mais de {hb} min", severity="aviso", routine_id=routine["id"], run_id=run["id"],
                             job_id=job["id"])
            conn.commit()
            res["reconciled"] += 1
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise


def request_run(conn: sqlite3.Connection, rid: int, *, actor: str) -> Optional[sqlite3.Row]:
    """Queue a manual trigger for the regular tick without consuming a scheduled slot."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        routine = get_routine(conn, rid)
        if routine is None:
            conn.rollback()
            return None
        if not routine["enabled"] or routine["paused_at"]:
            raise RoutineError([{"field": "(corpo)", "message": "ative ou retome a rotina antes de rodar"}],
                               status=409)
        run = conn.execute(
            "SELECT r.* FROM routine_runs r WHERE r.routine_id = ? AND r.state IN ('pendente', 'processando') "
            "AND EXISTS (SELECT 1 FROM pipeline_events e WHERE e.run_id = r.id "
            "AND e.kind = 'routine.manual_requested') ORDER BY r.id DESC LIMIT 1", (rid,)).fetchone()
        if run is None:
            now = jc.utcnow()
            # Scheduled slots use whole seconds. Preserve fractional precision for manual slots.
            scheduled_for = now.isoformat(timespec="microseconds").replace("+00:00", "Z")
            ts = iso(now)
            cur = conn.execute(
                "INSERT OR IGNORE INTO routine_runs (routine_id, scheduled_for, state, not_before, created_at) "
                "VALUES (?, ?, 'pendente', ?, ?)", (rid, scheduled_for, ts, ts))
            run = conn.execute("SELECT * FROM routine_runs WHERE routine_id = ? AND scheduled_for = ? "
                               "AND attempt = 1", (rid, scheduled_for)).fetchone()
            if cur.rowcount:
                emit(conn, "routine.manual_requested", f"rotina {routine['name']}: disparo solicitado por {actor}",
                     routine_id=rid, run_id=run["id"])
        conn.commit()
        return run
    except BaseException:
        conn.rollback()
        raise


def _claim(conn: sqlite3.Connection, now: datetime, settings: dict) -> list[int]:
    """Reivindica (transação curta) novas tentativas vencidas e rotinas vencidas. Devolve ids de disparo."""
    cap = settings["max_fires_per_tick"]
    ids: list[int] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        pend = conn.execute("SELECT id FROM routine_runs WHERE state = 'pendente' AND julianday(not_before) <= "
                            "julianday(?) ORDER BY not_before, id LIMIT ?", (iso(now), cap)).fetchall()
        for p in pend:
            if conn.execute("UPDATE routine_runs SET state = 'processando', started_at = ? WHERE id = ? AND "
                            "state = 'pendente'", (iso(now), p["id"])).rowcount == 1:
                ids.append(p["id"])
        due = conn.execute(
            "SELECT * FROM routines WHERE deleted_at IS NULL AND enabled = 1 AND paused_at IS NULL "
            "AND trigger_kind IN ('cron', 'intervalo') AND next_due_at IS NOT NULL "
            "AND julianday(next_due_at) <= julianday(?) ORDER BY next_due_at, id LIMIT ?",
            (iso(now), max(0, cap - len(ids)))).fetchall()
        for r in due:
            try:
                nxt = compute_next(r["trigger_kind"], r["trigger_expr"], r["timezone"], now)
            except (cronexpr.CronError, RoutineError, ValueError, TypeError):
                _pause_by_gate(conn, r, "gatilho inválido no banco", now)
                continue
            n = conn.execute("UPDATE routines SET next_due_at = ?, last_due_at = ? WHERE id = ? AND next_due_at = ?",
                             (iso(nxt) if nxt else None, r["next_due_at"], r["id"], r["next_due_at"])).rowcount
            if n != 1:
                continue
            cur = conn.execute("INSERT OR IGNORE INTO routine_runs (routine_id, scheduled_for, attempt, state, "
                               "created_at, started_at) VALUES (?, ?, 1, 'processando', ?, ?)",
                               (r["id"], r["next_due_at"], iso(now), iso(now)))
            if cur.rowcount != 1:
                continue
            due_at = parse_iso(r["next_due_at"])
            late = due_at is not None and now - due_at > LATE_AFTER
            emit(conn, "routine.due", f"rotina {r['name']} venceu ({r['next_due_at']})"
                 + (" com atraso; disparos perdidos não são repetidos" if late else ""),
                 routine_id=r["id"], run_id=cur.lastrowid, detail={"proximo": iso(nxt) if nxt else None})
            ids.append(cur.lastrowid)
        for r in conn.execute("SELECT * FROM routines WHERE deleted_at IS NULL AND enabled = 1 AND paused_at IS NULL "
                              "AND trigger_kind = 'evento' ORDER BY id").fetchall():
            if len(ids) >= cap or r["trigger_expr"] not in EVENTS:
                continue
            since = r["last_due_at"] or r["updated_at"]
            at = conn.execute(EVENTS[r["trigger_expr"]], (since,)).fetchone()[0]
            if at is None:
                continue
            conn.execute("UPDATE routines SET last_due_at = ? WHERE id = ?", (at, r["id"]))
            cur = conn.execute("INSERT OR IGNORE INTO routine_runs (routine_id, scheduled_for, attempt, state, "
                               "created_at, started_at) VALUES (?, ?, 1, 'processando', ?, ?)",
                               (r["id"], at, iso(now), iso(now)))
            if cur.rowcount != 1:
                continue
            emit(conn, "routine.due", f"rotina {r['name']}: evento {r['trigger_expr']}", routine_id=r["id"],
                 run_id=cur.lastrowid)
            ids.append(cur.lastrowid)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return ids


def _process(conn: sqlite3.Connection, run_id: int, now: datetime, settings: dict, res: dict) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        run = conn.execute("SELECT * FROM routine_runs WHERE id = ?", (run_id,)).fetchone()
        routine = conn.execute("SELECT * FROM routines WHERE id = ?", (run["routine_id"],)).fetchone()
        if routine is None or routine["deleted_at"] or not routine["enabled"] or routine["paused_at"]:
            conn.execute("UPDATE routine_runs SET state = 'cancelado', ended_at = ?, reason = ? WHERE id = ?",
                         (iso(now), "rotina pausada, desligada ou apagada", run_id))
            if routine is not None:
                emit(conn, "run.cancelled", f"rotina {routine['name']}: disparo cancelado (pausada, desligada ou "
                     "apagada)", routine_id=routine["id"], run_id=run_id)
            conn.commit()
            return
        spec = ACTIONS.get(routine["action_kind"])
        problem = None
        if spec is None:
            problem = "ação fora do vocabulário no banco: portão fechado"
        elif not spec.implemented or spec.run is None:
            problem = f"ação {spec.name} ainda não implementada: portão fechado"
        else:
            try:
                spec.params.model_validate(json.loads(routine["action_params_json"]))
            except (ValueError, TypeError, ValidationError):
                problem = "parâmetros da ação inválidos no banco: portão fechado"
        decision = gate.Decision("pulou", problem) if problem else gate.evaluate(conn, routine, run, now)
        counted = decision.outcome in ("passou", "fila")
        state = {"pulou": "pulado", "so_avisar": "so_aviso"}.get(decision.outcome, "processando")
        conn.execute("UPDATE routine_runs SET decision = ?, reason = ?, local_day = ?, counted = ?, state = ?, "
                     "ended_at = ? WHERE id = ?",
                     (decision.outcome, redact(decision.reason)[:300], gate.local_day(now, routine["timezone"]),
                      int(counted), state, None if state == "processando" else iso(now), run_id))
        kind = {"passou": "gate.passed", "fila": "gate.queued"}.get(decision.outcome, "gate.skipped")
        emit(conn, kind, f"portão: {decision.reason}", severity="info", routine_id=routine["id"], run_id=run_id,
             detail={"decisao": decision.outcome, "regras": decision.rules, "tentativa": run["attempt"]})
        if decision.outcome == "so_avisar":
            sev = decision.notice_severity if decision.notice_severity in SEVERITIES else "aviso"
            emit(conn, "routine.notice", f"rotina {routine['name']} venceu (só avisar, {sev}; nenhum job criado)",
                 severity=sev, routine_id=routine["id"], run_id=run_id, detail={"severidade": sev})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    if not counted:
        res["skipped"] += 1
        return
    run = conn.execute("SELECT * FROM routine_runs WHERE id = ?", (run_id,)).fetchone()
    emit(conn, "run.started", f"rotina {routine['name']}: ação {spec.name} (tentativa {run['attempt']})",
         routine_id=routine["id"], run_id=run_id)
    conn.commit()
    try:
        result = spec.run(conn, routine=routine, run=run, decision=decision, now=now) or {}
    except Exception as exc:  # noqa: BLE001 - a falha vira disparo falho, nunca derruba o tick
        if conn.in_transaction:
            conn.rollback()
        conn.execute("BEGIN IMMEDIATE")
        try:
            _fail(conn, routine, run, failure_kind=classify_exception(exc), error=f"{type(exc).__name__}: {exc}",
                  now=now, settings=settings)
            conn.commit()
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
        res["failed"] += 1
        return
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for c in result.get("created", []):
            emit(conn, "job.created", f"rotina {routine['name']}: job #{c['job_id']} para {c.get('agent')} "
                 f"({c.get('state')}; {c.get('reason', '')})", routine_id=routine["id"], run_id=run_id,
                 job_id=c["job_id"], agent=c.get("agent"), detail={"tarefa": c.get("ref"), "tier": c.get("tier")})
        if spec.single_job and result.get("job_id"):
            conn.execute("UPDATE routine_runs SET state = 'aguardando', job_id = ? WHERE id = ? AND "
                         "state = 'processando'", (result["job_id"], run_id))
            emit(conn, "job.created", f"rotina {routine['name']}: job #{result['job_id']} criado",
                 routine_id=routine["id"], run_id=run_id, job_id=result["job_id"])
        else:
            _succeed(conn, routine, run, now, result, "processando")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    res["fired"].append(run_id)


def tick(now: Optional[datetime] = None) -> dict:
    """Uma volta do relógio. Idempotente e segura com vários ticks ao mesmo tempo."""
    t0 = _monotonic()
    now = now or jc.utcnow()
    res: dict = {"fired": [], "skipped": 0, "failed": 0, "reconciled": 0, "busy": False, "elapsed_ms": 0}
    conn = connect()
    try:
        try:
            settings = get_settings(conn)
            _close_stale(conn, now, settings)
            _reconcile(conn, now, settings, res)
            claimed = _claim(conn, now, settings)
            for i, run_id in enumerate(claimed):
                try:
                    _process(conn, run_id, now, settings, res)
                except sqlite3.OperationalError as exc:
                    if conn.in_transaction:
                        conn.rollback()
                    if not _is_busy(exc):
                        raise
                    res["busy"] = True
                    _release(conn, claimed[i:], now)     # os não decididos voltam à fila, sem falha
                    break
        except sqlite3.OperationalError as exc:
            if conn.in_transaction:
                conn.rollback()
            if not _is_busy(exc):
                raise
            res["busy"] = True               # outro tick ou escritor segura o banco: tenta no próximo minuto
        # Alertas (fase 2): batimento do tick + detectores + reavisos, só SQLite. Nunca derruba o tick.
        try:
            from server import alerts

            res["alerts"] = alerts.tick_step(conn, now, tick_ok=not res["busy"])
        except Exception as exc:  # noqa: BLE001 - alerta com defeito não pode parar o relógio
            if conn.in_transaction:
                conn.rollback()
            res["alerts"] = {"error": type(exc).__name__}
        elapsed = _monotonic() - t0
        res["elapsed_ms"] = int(elapsed * 1000)
        if elapsed > SLOW_TICK_S:
            try:
                emit(conn, "tick.slow", f"tick demorou {elapsed:.1f} s (limite {SLOW_TICK_S:g} s)", severity="aviso",
                     detail={"elapsed_ms": res["elapsed_ms"], "disparos": len(res["fired"])})
                conn.commit()
            except sqlite3.Error:
                if conn.in_transaction:
                    conn.rollback()
    finally:
        conn.close()
    return res


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="server.routines", description="Relógio das rotinas do z-cockpit (1 volta)")
    ap.add_argument("--tick", action="store_true", required=True, help="processa as rotinas vencidas e termina")
    ap.parse_args(argv)
    migrate()
    print(json.dumps(tick(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
