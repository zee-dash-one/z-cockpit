"""API da fatia 01: saúde, Hoje e Portfólio (sem coletores, sem jobs).

Regras (ver .docs/visoes.md e .docs/modelo-dados.md):
- Próxima ação: sem próxima ação é neutro (cinza), nunca falha; verde = definida.
- Regra dos 3: acima de 3 projetos ativos gera aviso em /api/today, nunca bloqueia.
- Nenhum handler executa comando. Serviço escuta somente em 127.0.0.1 (ver uvicorn no README).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Iterator, Literal, Optional

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from server.api_agent_runs import router as agent_runs_router
from server.api_executors import router as executors_router
from server.api_alerts import router as alerts_router
from server.api_agents import router as agents_router
from server.api_collect import router as collect_router
from server.api_databases import router as databases_router
from server.api_context import router as context_router
from server.api_prds import router as prds_router
from server.api_prompts import router as prompts_router
from server.api_skills import router as skills_router
from server.api_git import router as git_router
from server.api_knowledge import router as knowledge_router
from server.api_knowledge_changes import router as knowledge_changes_router
from server.api_events import router as events_router
from server.api_infra import router as infra_router
from server.api_browser_access import router as browser_access_router
from server.api_jobs import router as jobs_router
from server.api_projects import router as projects_router
from server.api_memory import router as memory_router
from server.api_network import router as network_router
from server.api_run_grants import router as run_grants_router
from server.api_routines import router as routines_router
from server.api_router import router as management_router
from server.router_service import manager as router_manager
from server.api_secrets import router as secrets_router
from server.api_traffic import router as traffic_router
from server.api_scripts import router as scripts_router
from server.api_tasks import router as tasks_router
from server.api_thresholds import router as thresholds_router
from server.config import readonly
from server.db import migrate
from server.today import ACTIVE_LIMIT, build_today, projects_with_rag as _projects_with_rag
from server.auth import Principal, authorize, require_human_owner, require_principal, validate_config
from server.auth.core import reads_gate
from server.auth.routes import router as auth_router
from server.deps import get_conn, require_write

Stage = Literal["ideia", "prototipo", "mvp", "beta", "producao", "manutencao", "arquivado"]


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    validate_config()   # modo stub sem ACK, modo inválido ou oidc sem implementação: o serviço não sobe
    migrate()
    from server import traffic
    from server.db import connect

    def names() -> list[str]:
        c = connect()
        try:
            return traffic.configured_names(c)
        finally:
            c.close()

    from server import turbo
    traffic.start_sampler(names)
    turbo.start_sampler(names)
    router_manager.stop.clear()
    monitor = threading.Thread(target=router_manager.monitor, daemon=True)
    monitor.start()
    try:
        yield
    finally:
        router_manager.stop.set()
        monitor.join(timeout=1)
        turbo.stop_sampler()
        traffic.stop_sampler()


app = FastAPI(title="z-cockpit", version="0.1.0", lifespan=_lifespan, dependencies=[Depends(reads_gate)])
app.include_router(auth_router)
app.include_router(tasks_router)
app.include_router(projects_router)
app.include_router(memory_router)
app.include_router(prds_router)
app.include_router(prompts_router)
app.include_router(skills_router)
app.include_router(git_router)
app.include_router(context_router)
# agent_runs antes de agents: /api/agents/runs e /overview não podem cair em /api/agents/{slug}.
app.include_router(agent_runs_router)
app.include_router(executors_router)
app.include_router(run_grants_router)
app.include_router(routines_router)
app.include_router(alerts_router)
app.include_router(agents_router)
app.include_router(jobs_router)
app.include_router(collect_router)
app.include_router(infra_router)
app.include_router(browser_access_router)
app.include_router(knowledge_changes_router)
app.include_router(knowledge_router)
app.include_router(scripts_router)
app.include_router(traffic_router)
app.include_router(databases_router)
app.include_router(network_router)
app.include_router(events_router)
app.include_router(thresholds_router)
app.include_router(secrets_router)
app.include_router(management_router)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    next_action: Optional[str] = None
    next_action_at: Optional[str] = None
    stage: Optional[Stage] = None
    is_active: Optional[bool] = None


@app.get("/api/health")
def health(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    conn.execute("SELECT 1").fetchone()
    return {"ok": True, "db": "ok", "readonly": readonly(), "sampled_at": _now()}


@app.get("/api/projects")
def list_projects(
    include_archived: bool = False,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    sql = "SELECT * FROM projects"
    if not include_archived:
        sql += " WHERE stage != 'arquivado'"
    sql += " ORDER BY is_active DESC, parking_lot DESC, name COLLATE NOCASE"
    rows = conn.execute(sql).fetchall()
    return {"sampled_at": _now(), "projects": _projects_with_rag(conn, rows)}


@app.get("/api/today")
def today(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return build_today(conn)


@app.patch("/api/projects/{slug}", dependencies=[Depends(require_write)])
def patch_project(
    slug: str,
    body: ProjectPatch,
    principal: Principal = Depends(require_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="nenhum campo para alterar")

    row = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="projeto não encontrado")
    authorize(conn, principal, "editar", "projetos", row["id"])

    if "is_active" in changes:
        changes["is_active"] = 1 if changes["is_active"] else 0
        # Ativo sai do parking lot; quem deixa de ser ativo volta para ele.
        changes["parking_lot"] = 0 if changes["is_active"] else 1

    sets = ", ".join(f"{k} = ?" for k in changes)
    conn.execute(
        f"UPDATE projects SET {sets}, updated_at = datetime('now') WHERE slug = ?",
        (*changes.values(), slug),
    )
    conn.commit()

    updated = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    payload = {"project": _projects_with_rag(conn, [updated])[0], "warnings": []}
    active_count = conn.execute(
        "SELECT COUNT(*) FROM projects WHERE is_active = 1 AND stage != 'arquivado'"
    ).fetchone()[0]
    if payload["project"]["is_active"] and active_count > ACTIVE_LIMIT:
        payload["warnings"].append(
            f"{active_count} projetos ativos (limite recomendado: {ACTIVE_LIMIT}). Aviso, não bloqueio."
        )
    return payload


# ---------------------------------------------------------------- preferências de tela

TODAY_LAYOUTS = ("cards", "list", "stage")


class TodayLayout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    layout: Literal["cards", "list", "stage"]


@app.get("/api/settings/today_layout")
def get_today_layout(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = conn.execute(
        "SELECT value_json FROM ui_settings WHERE key = 'today_layout'"
    ).fetchone()
    if row is None:
        return {"layout": "cards", "default": True}
    return {**json.loads(row["value_json"]), "default": False}


@app.put("/api/settings/today_layout", dependencies=[Depends(require_write)])
def put_today_layout(body: TodayLayout, _owner: Principal = Depends(require_human_owner),
                     conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    value = json.dumps({"layout": body.layout})
    conn.execute(
        "INSERT INTO ui_settings (key, value_json, updated_at) VALUES ('today_layout', ?, datetime('now')) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (value,),
    )
    conn.commit()
    return {"layout": body.layout, "default": False}
