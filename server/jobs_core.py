"""Núcleo compartilhado de jobs: relógio, allowlists, validação de payload, expiração e eventos.

Usado pela API (server/api_jobs.py) e pelo runner (server/runner.py). Nada aqui executa comando.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from server import executors
from server.collectors import iso
from server.config import job_targets_file

KINDS = ("run_agent", "deploy", "restart_service", "backup", "docs_write", "script")
# `docs_write` (gestão dos docs, fase 2) só nasce de `POST /api/knowledge/changes` (hil, sessão local), só é aprovado
# por `POST /api/knowledge/changes/{id}/approve` e só roda no executor próprio (`python -m server.docs_writer`, unidade
# z-cockpit-docs-writer). Nenhum outro caminho (produtor, modelo, rotina, despacho, runner genérico) o aceita.
KNOWLEDGE_ONLY_KINDS = ("docs_write",)
RUNNER_KINDS = tuple(k for k in KINDS if k not in KNOWLEDGE_ONLY_KINDS)
STATES = ("requested", "approved", "rejected", "running", "done", "failed", "expired")
DOUBLE_CONFIRM_KINDS = ("deploy", "restart_service")
from server import executors as _registry   # fonte única da lista de agentes (.docs/fonte-unica.md)
AGENTS = _registry.AUTO_AGENTS                  # podem rodar sozinhos (rotina, permissão automática)
ON_REQUEST_AGENTS = _registry.ON_REQUEST_AGENTS  # só quando o Hil pede; não entram em rotina nem permissão automática
# a MALICE só roda a pedido do Hil: ela chega ao servidor com acesso total, então fica fora das listas acima
TIERS = ("junior", "padrao", "senior", "light", "heavy")
Tier = Literal["junior", "padrao", "senior", "light", "heavy"]

EXPIRE_AFTER = timedelta(hours=24)
CONFIRM_TTL = timedelta(minutes=5)
# O prompt vai ao agente como um argumento de processo só: o Linux aceita até 128 KiB, e um caractere ocupa até 4 bytes.
MAX_PROMPT = 24000
MAX_PENDING = 200          # jobs `requested` ao mesmo tempo; acima disso a criação recusa (429)

TARGET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
UNIT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._-]{0,100}\.service$")


def utcnow() -> datetime:
    """Relógio do módulo (os testes trocam esta função)."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- allowlist de alvos

def _valid_script(value: Any) -> bool:
    return (isinstance(value, str) and value.startswith("/") and "\x00" not in value
            and ".." not in value.split("/") and len(value) < 4096)


DEPLOY_ENVS = ("homol", "prod")
_DEPLOY_META_KEYS = {"script", "project", "env"}
_DEPLOY_OPTION_KEYS = {"revision"}       # alvo que publica/instala uma revisão explícita recebe o commit como argumento


def _read_targets_file() -> dict:
    try:
        path = job_targets_file()
        if os.path.getsize(path) > 65536:
            return {}
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def load_targets() -> dict[str, dict[str, str]]:
    """Alvos permitidos por kind, lidos do arquivo do servidor a cada chamada.

    Formato: {"deploy": {"nome": "/caminho/absoluto/script"}, "backup": {...},
              "restart_service": {"nome": "unidade.service"}}.
    Deploy aceita também a forma objeto {"script": "/caminho", "project": "<slug>", "env": "homol|prod"}: o
    projeto e o ambiente servem só para gravar a publicação em `deploys` (ver `deploy_target_meta`); aqui só o
    script conta. Entrada inválida é descartada. Sem arquivo, nenhum alvo (deploy/backup/restart recusados).
    """
    out: dict[str, dict[str, str]] = {"deploy": {}, "restart_service": {}, "backup": {}, "script": {}}
    data = _read_targets_file()
    for kind in out:
        section = data.get(kind)
        if not isinstance(section, dict):
            continue
        for name, value in section.items():
            if not isinstance(name, str) or not TARGET_RE.match(name):
                continue
            if kind == "deploy" and isinstance(value, dict):
                value = value.get("script")
            ok = bool(UNIT_RE.match(value)) if kind == "restart_service" and isinstance(value, str) \
                else _valid_script(value)
            if ok:
                out[kind][name] = value
    return out


def deploy_target_meta(name: str) -> Optional[dict]:
    """{"project", "env", "revision"} do alvo de deploy na forma objeto, lido do arquivo do servidor (nunca do payload).

    None = alvo antigo (só o script), alvo inválido, chave a mais, ambiente fora de homol/prod, slug inválido ou
    `revision` fora de booleano. `revision: true` autoriza o payload a levar `commit` (último argumento do script).
    """
    if not isinstance(name, str) or not TARGET_RE.match(name):
        return None
    section = _read_targets_file().get("deploy")
    entry = section.get(name) if isinstance(section, dict) else None
    if not isinstance(entry, dict) or not _DEPLOY_META_KEYS <= set(entry) \
            or not set(entry) <= _DEPLOY_META_KEYS | _DEPLOY_OPTION_KEYS or not _valid_script(entry.get("script")):
        return None
    project, env = entry.get("project"), entry.get("env")
    revision = entry.get("revision", False)
    if env not in DEPLOY_ENVS or not valid_slug(project) or not isinstance(revision, bool):
        return None
    return {"project": project, "env": env, "revision": revision}


def deploy_accepts_revision(name: str) -> bool:
    """True só quando o alvo de deploy está na allowlist e declara `revision: true`."""
    meta = deploy_target_meta(name)
    return bool(meta and meta["revision"])


# ---------------------------------------------------------------- payloads por kind

class RunAgentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    agent: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")   # precisa estar ligado no cadastro `executors`
    tier: Tier
    prompt: str = Field(min_length=1, max_length=MAX_PROMPT)
    project: Optional[str] = Field(default=None, max_length=80)
    # Despacho de tarefa (POST /api/tasks/{id}/dispatch): tarefa de origem e pasta de trabalho (slug do projeto).
    task_id: Optional[int] = Field(default=None, ge=1)
    cwd_project: Optional[str] = Field(default=None, max_length=80)

    @field_validator("prompt")
    @classmethod
    def _prompt(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("prompt não pode conter NUL")
        if not v.strip():
            raise ValueError("prompt vazio")
        return v

    @field_validator("project", "cwd_project")
    @classmethod
    def _project(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not valid_slug(v):
            raise ValueError("slug de projeto inválido")
        return v


def valid_slug(value: Any) -> bool:
    """Slug de projeto seguro para virar nome de pasta: regex fechada e sem `..`."""
    return isinstance(value, str) and bool(SLUG_RE.match(value)) and ".." not in value


class TargetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    target: str = Field(min_length=1, max_length=64)

    @field_validator("target")
    @classmethod
    def _target(cls, v: str) -> str:
        if not TARGET_RE.match(v):
            raise ValueError("target inválido")
        return v


class DeployPayload(TargetPayload):
    # Revisão explícita (sha hex minúsculo): só aceita quando o alvo declara `revision: true` na allowlist.
    commit: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")


class PayloadError(Exception):
    def __init__(self, errors: list[dict]):
        super().__init__("payload inválido")
        self.errors = errors


def _clean_errors(exc: ValidationError) -> list[dict]:
    return [{"loc": [str(x) for x in e["loc"]], "msg": str(e["msg"])[:200], "type": e["type"]}
            for e in exc.errors(include_input=False, include_url=False, include_context=False)][:10]


def validate_payload(kind: str, raw: Any, conn: sqlite3.Connection) -> tuple[dict, Optional[int]]:
    """Valida o payload do kind. Devolve (payload normalizado, project_id). Levanta PayloadError."""
    if kind not in KINDS:
        raise PayloadError([{"loc": ["kind"], "msg": "kind fora da allowlist", "type": "literal_error"}])
    if kind in KNOWLEDGE_ONLY_KINDS:
        raise PayloadError([{"loc": ["kind"], "msg": "docs_write só nasce de um pedido do hil na gestão de docs "
                             "(POST /api/knowledge/changes)", "type": "value_error"}])
    if not isinstance(raw, dict):
        raise PayloadError([{"loc": ["payload"], "msg": "payload deve ser um objeto", "type": "dict_type"}])
    model = RunAgentPayload if kind == "run_agent" else DeployPayload if kind == "deploy" else TargetPayload
    try:
        parsed = model.model_validate(raw)
    except ValidationError as exc:
        raise PayloadError(_clean_errors(exc)) from None
    data = parsed.model_dump()
    if kind == "deploy" and data.get("commit") is None:
        data.pop("commit", None)             # payload antigo fica idêntico
    project_id = None
    if kind == "run_agent":
        if executors.enabled(conn, data["agent"]) is None:
            raise PayloadError([{"loc": ["payload", "agent"], "msg": "agente não cadastrado ou desligado",
                                 "type": "value_error"}])
        # campos opcionais do despacho só entram quando presentes: payloads antigos ficam idênticos
        for key in ("task_id", "cwd_project"):
            if data[key] is None:
                data.pop(key)
        if "cwd_project" in data and data["cwd_project"] != data["project"]:
            raise PayloadError([{"loc": ["payload", "cwd_project"], "msg": "cwd_project deve ser igual a project",
                                 "type": "value_error"}])
        if "task_id" in data and conn.execute("SELECT 1 FROM tasks WHERE id = ?", (data["task_id"],)).fetchone() is None:
            raise PayloadError([{"loc": ["payload", "task_id"], "msg": "tarefa não existe", "type": "value_error"}])
        if data["project"] is not None:
            row = conn.execute("SELECT id FROM projects WHERE slug = ?", (data["project"],)).fetchone()
            if row is None:
                raise PayloadError([{"loc": ["payload", "project"], "msg": "projeto não existe",
                                     "type": "value_error"}])
            project_id = row["id"]
    else:
        if data["target"] not in load_targets()[kind]:
            raise PayloadError([{"loc": ["payload", "target"], "msg": "target fora da allowlist do servidor",
                                 "type": "value_error"}])
        if kind == "deploy" and data.get("commit") is not None and not deploy_accepts_revision(data["target"]):
            raise PayloadError([{"loc": ["payload", "commit"], "msg": "alvo de deploy não aceita revisão explícita",
                                 "type": "value_error"}])
    return data, project_id


def docs_write_payload(change_id: Any, plan_sha256: Any) -> dict:
    """Payload do `docs_write`: só a referência à mudança e o hash do plano (o conteúdo fica em knowledge_changes)."""
    if not isinstance(change_id, int) or isinstance(change_id, bool) or change_id < 1:
        raise PayloadError([{"loc": ["payload", "change_id"], "msg": "id de mudança inválido", "type": "value_error"}])
    if not isinstance(plan_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", plan_sha256):
        raise PayloadError([{"loc": ["payload", "plan_sha256"], "msg": "hash do plano inválido", "type": "value_error"}])
    return {"change_id": change_id, "plan_sha256": plan_sha256}


# ---------------------------------------------------------------- expiração e eventos

def add_event(conn: sqlite3.Connection, project_id: Optional[int], body: str, severity: str = "info") -> None:
    conn.execute("INSERT INTO events (project_id, ts, kind, severity, body) VALUES (?, ?, 'note', ?, ?)",
                 (project_id, iso(utcnow()), severity, body[:500]))


def expire_stale(conn: sqlite3.Connection, now: Optional[datetime] = None) -> int:
    """`requested` há mais de 24h vira `expired`. Idempotente; seguro com vários processos."""
    now = now or utcnow()
    cutoff = iso(now - EXPIRE_AFTER)
    ids = conn.execute(
        "SELECT id, project_id, payload_json FROM jobs WHERE state = 'requested' AND julianday(requested_at) <= julianday(?)",
        (cutoff,)).fetchall()
    n = 0
    for row in ids:
        cur = conn.execute(
            "UPDATE jobs SET state = 'expired', ended_at = ?, confirm_hash = NULL, confirm_expires_at = NULL "
            "WHERE id = ? AND state = 'requested' AND julianday(requested_at) <= julianday(?)",
            (iso(now), row["id"], cutoff))
        if cur.rowcount == 1:
            add_event(conn, row["project_id"], f"job #{row['id']} expirou sem aprovação em 24h", "warning")
            release_task(conn, row["payload_json"], now)
            n += 1
    if ids:
        conn.commit()
    return n


def _task_id_of(payload_json) -> Optional[int]:
    try:
        v = json.loads(payload_json).get("task_id")
    except (ValueError, AttributeError, TypeError):
        return None
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def hold_task(conn: sqlite3.Connection, task_id, now: Optional[datetime] = None) -> Optional[str]:
    """Tarefa despachada (job esperando aprovação, na fila ou rodando) fica `em_andamento`. Devolve o estado anterior ou None.
    `feita` só chega aqui quando o Hil mandou uma instrução nova (a rota já checou). Não faz commit."""
    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return None
    before = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if before is None or before["status"] not in ("aberta", "feita"):
        return None
    conn.execute("UPDATE tasks SET status = 'em_andamento', completed_at = NULL, updated_at = ? WHERE id = ?",
                 (iso(now or utcnow()), task_id))
    return before["status"]


def release_task(conn: sqlite3.Connection, payload_json, now: Optional[datetime] = None) -> None:
    """Job que não vai rodar (rejeitado, expirado, cancelado): se a tarefa não tem outro job esperando ou rodando, volta a `aberta`.
    Não faz commit."""
    task_id = _task_id_of(payload_json)
    if task_id is None:
        return
    busy = conn.execute("SELECT 1 FROM jobs WHERE kind = 'run_agent' AND state IN ('requested', 'approved', 'running') "
                        "AND json_extract(payload_json, '$.task_id') = ? LIMIT 1", (task_id,)).fetchone()
    if busy is None:
        conn.execute("UPDATE tasks SET status = 'aberta', updated_at = ? WHERE id = ? AND status = 'em_andamento'",
                     (iso(now or utcnow()), task_id))


def sync_parent(conn: sqlite3.Connection, task_id) -> None:
    """Tarefa complexa: o status da mãe vem das subtarefas (todas feitas = feita; alguma andando ou feita =
    em_andamento; senão aberta). Não mexe em mãe `proposta` ou `descartada`. Não faz commit."""
    if not isinstance(task_id, int) or isinstance(task_id, bool):
        return
    row = conn.execute("SELECT parent_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None or row["parent_id"] is None:
        return
    parent = conn.execute("SELECT id, status, scope, project_id, code FROM tasks WHERE id = ?",
                          (row["parent_id"],)).fetchone()
    if parent is None or parent["status"] in ("proposta", "descartada"):
        return
    live = [r["status"] for r in conn.execute(
        "SELECT status FROM tasks WHERE parent_id = ? AND status != 'descartada'", (parent["id"],))]
    if live and all(st == "feita" for st in live):
        new = "feita"
    elif any(st in ("em_andamento", "feita") for st in live):
        new = "em_andamento"
    else:
        new = "aberta"
    if new == parent["status"]:
        return
    now = iso(utcnow())
    conn.execute("UPDATE tasks SET status = ?, updated_at = ?, completed_at = ? WHERE id = ?",
                 (new, now, now if new == "feita" else None, parent["id"]))
    ref = (f"{conn.execute('SELECT slug FROM projects WHERE id = ?', (parent['project_id'],)).fetchone()['slug']}#"
           if parent["scope"] == "projeto" else "servidor#") + parent["code"]
    conn.execute("INSERT INTO task_events (task_id, task_ref, ts, actor, action, detail_json) VALUES (?, ?, ?, 'cockpit', ?, ?)",
                 (parent["id"], ref, now, "complete" if new == "feita" else "update",
                  json.dumps({"message": f"subtarefas: {new.replace('_', ' ')}", "status": new})))
