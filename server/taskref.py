"""Identificador legível de uma tarefa: `projeto#código` (ou `servidor#código`) e o link que abre a tarefa na tela.

O `id` numérico do banco é interno: só serve nos caminhos da API. Quem fala com uma pessoa (agente, relatório,
mensagem) cita sempre o `ref` completo, com o `url`, porque o código sozinho (`05`) existe em todo projeto."""
import os
import re
import sqlite3
from typing import Optional
from urllib.parse import quote

APP_URL = os.environ.get("COCKPIT_PUBLIC_URL", "https://z-server-01.mandrill-court.ts.net/cockpit/app/").rstrip("/") + "/"


def task_ref(scope: str, slug: Optional[str], code: str) -> str:
    return f"{slug}#{code}" if scope == "projeto" and slug else f"servidor#{code}"


def task_url(ref: str) -> str:
    return f"{APP_URL}#/tarefas?q={quote(ref, safe='')}"


def doc_url(doc_id: str, project: Optional[str] = None) -> str:
    base = f"{APP_URL}#/conhecimento/{quote(doc_id, safe='.-_')}"
    if project and project != "z-cockpit":
        return f"{base}?projeto={quote(project, safe='')}"
    return base


_SUMMARY_RE = re.compile(r"^Tarefa\s+(\S+#\S+)")


def ref_from_summary(summary: Optional[str]) -> Optional[str]:
    """Só para job antigo, sem task_id: lê o ref do resumo ("Tarefa devotio#05 → codex")."""
    m = _SUMMARY_RE.match(summary or "")
    return m.group(1) if m else None


_DEP_REF_RE = re.compile(r"^([a-z0-9][a-z0-9-]{0,63})#([A-Za-z0-9][A-Za-z0-9._-]{0,39})$")
_LOCAL_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


def parse_dep_ref(raw: str, default_scope: str = "projeto",
                  default_slug: Optional[str] = None) -> Optional[tuple[str, Optional[str], str]]:
    """Parse local ('01') or cross-project ('z-cockpit#28', 'servidor#S-01') dependency into (scope, slug, code)."""
    s = (raw or "").strip()
    if not s:
        return None
    if "#" in s:
        m = _DEP_REF_RE.match(s)
        if not m:
            return None
        target, code = m.group(1), m.group(2)
        if target == "servidor":
            return ("servidor", None, code)
        return ("projeto", target, code)
    if not _LOCAL_CODE_RE.match(s):
        return None
    if default_scope == "servidor":
        return ("servidor", None, s)
    return ("projeto", default_slug, s)


def job_task_ref(conn: sqlite3.Connection, payload: object, summary: Optional[str]) -> Optional[str]:
    return job_task_info(conn, payload, summary)[0]


def job_task_info(conn: sqlite3.Connection, payload: object, summary: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Ref da tarefa de um job de agente: lido pelo `task_id` do payload (fonte única); o resumo é só o plano B."""
    tid = payload.get("task_id") if isinstance(payload, dict) else None
    if isinstance(tid, int):
        r = conn.execute("SELECT t.scope, t.code, t.status, p.slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
                         "WHERE t.id = ?", (tid,)).fetchone()
        if r:
            return task_ref(r["scope"], r["slug"], r["code"]), r["status"]
    return ref_from_summary(summary), None
