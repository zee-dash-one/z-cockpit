"""Cross-project task delegation and dependency DAG (`DELEGAR:` + state `aguardando`).

Keeps `kind = 'complexa'` untouched for intra-project sequential plans while allowing any running
agent (or `/api/tasks/{id}/delegate`) to spawn an executable task in another project/server scope
with strict anti-laziness, depth, fan-out, cycle, and run_grant governance rules.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Optional

from server import executors
from server import jobs_core as jc
from server import run_grants
from server.collectors import iso
from server.collectors._util import redact
from server.taskref import parse_dep_ref, task_ref, task_url

MAX_DELEGATION_DEPTH = 2
MAX_FANOUT_PER_JOB = 3
MAX_OPEN_DELEGATIONS = 5
DETAIL_MIN = 15
SERVER_CODE_PREFIX = "S-"
MODES = ("handoff", "retomar", "paralelo")


class DelegationError(ValueError):
    """Validation failure when creating a cross-project delegation."""


def _loads_deps(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return [c for c in val if isinstance(c, str) and c.strip()] if isinstance(val, list) else []


def _slug_of(conn: sqlite3.Connection, row: sqlite3.Row) -> Optional[str]:
    if "project_slug" in row.keys():
        return row["project_slug"]
    if row["scope"] == "projeto" and row["project_id"] is not None:
        p = conn.execute("SELECT slug FROM projects WHERE id = ?", (row["project_id"],)).fetchone()
        return p["slug"] if p else None
    return None


def resolve_dep(conn: sqlite3.Connection, dep_str: str, default_scope: str,
                default_project_id: Optional[int], default_slug: Optional[str] = None) -> Optional[sqlite3.Row]:
    """Resolve a local code or `project#code` / `servidor#code` reference to its `tasks` row."""
    parsed = parse_dep_ref(dep_str, default_scope, default_slug)
    if parsed is None:
        return None
    scope, slug, code = parsed
    if scope == "servidor":
        return conn.execute(
            "SELECT t.*, NULL AS project_slug FROM tasks t WHERE t.scope = 'servidor' AND t.code = ?",
            (code,),
        ).fetchone()
    if slug:
        return conn.execute(
            "SELECT t.*, p.slug AS project_slug FROM tasks t JOIN projects p ON p.id = t.project_id "
            "WHERE t.scope = 'projeto' AND p.slug = ? AND t.code = ?",
            (slug, code),
        ).fetchone()
    if default_project_id is not None:
        return conn.execute(
            "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
            "WHERE t.scope = 'projeto' AND t.project_id = ? AND t.code = ?",
            (default_project_id, code),
        ).fetchone()
    return None


def deps_status(conn: sqlite3.Connection, task_row: sqlite3.Row) -> dict[str, Any]:
    """Evaluate all `depends_on` entries (local and cross-project) of `task_row`. Fail-closed on corrupt JSON."""
    raw_json = task_row["depends_on"]
    if not raw_json:
        return {"ready": True, "blocking": [], "discarded": [], "missing": []}
    try:
        parsed_raw = json.loads(raw_json)
    except (ValueError, TypeError):
        return {"ready": False, "blocking": ["depends_on ilegível"], "discarded": [], "missing": ["depends_on ilegível"]}
    if not isinstance(parsed_raw, list) or not all(isinstance(c, str) and c.strip() for c in parsed_raw):
        return {"ready": False, "blocking": ["depends_on inválido"], "discarded": [], "missing": ["depends_on inválido"]}
    deps = [c.strip() for c in parsed_raw]
    if not deps:
        return {"ready": True, "blocking": [], "discarded": [], "missing": []}
    slug = _slug_of(conn, task_row)
    blocking: list[str] = []
    discarded: list[str] = []
    missing: list[str] = []
    for raw in deps:
        target = resolve_dep(conn, raw, task_row["scope"], task_row["project_id"], slug)
        if target is None:
            missing.append(raw)
            blocking.append(raw)
            continue
        t_ref = task_ref(target["scope"], target["project_slug"], target["code"])
        label = t_ref if "#" in raw or target["project_id"] != task_row["project_id"] else raw
        if target["status"] == "feita":
            continue
        blocking.append(label)
        if target["status"] == "descartada":
            discarded.append(label)
    return {
        "ready": not blocking,
        "blocking": blocking,
        "discarded": discarded,
        "missing": missing,
    }


def has_cycle(conn: sqlite3.Connection, source_id: int, candidate_deps: list[str],
              source_scope: str, source_project_id: Optional[int], source_slug: Optional[str]) -> bool:
    """Return True if setting `candidate_deps` on `source_id` introduces a dependency cycle."""
    visited: set[int] = set()

    def dfs(deps: list[str], sc: str, pid: Optional[int], sl: Optional[str]) -> bool:
        for d in deps:
            target = resolve_dep(conn, d, sc, pid, sl)
            if target is None:
                continue
            tid = target["id"]
            if tid == source_id:
                return True
            if tid in visited:
                continue
            visited.add(tid)
            sub_deps = _loads_deps(target["depends_on"])
            if sub_deps and dfs(sub_deps, target["scope"], target["project_id"], target["project_slug"]):
                return True
        return False

    return dfs(candidate_deps, source_scope, source_project_id, source_slug)


def validate_depends_list(conn: sqlite3.Connection, deps: list[str], *, source_id: Optional[int],
                          scope: str, project_id: Optional[int], slug: Optional[str]) -> list[str]:
    """Validate format (and cycle freedom when updating an existing task) of `depends_on`."""
    cleaned: list[str] = []
    for d in deps:
        s = (d or "").strip()
        if not s:
            continue
        if parse_dep_ref(s, scope, slug) is None:
            raise DelegationError(f"referência de dependência inválida: {s[:40]}")
        if s not in cleaned:
            cleaned.append(s)
    if source_id is not None and cleaned:
        if has_cycle(conn, source_id, cleaned, scope, project_id, slug):
            raise DelegationError("ciclo detectado em depends_on")
    return cleaned


def delegation_depth(conn: sqlite3.Connection, task_id: int) -> int:
    """Number of `delegated_from_id` hops up to the root task (guarded against cycles)."""
    depth = 0
    cur_id: Optional[int] = task_id
    seen: set[int] = {task_id}
    while cur_id is not None and depth < 20:
        row = conn.execute("SELECT delegated_from_id FROM tasks WHERE id = ?", (cur_id,)).fetchone()
        nxt = row["delegated_from_id"] if row else None
        if nxt is None or nxt in seen:
            break
        seen.add(nxt)
        depth += 1
        cur_id = nxt
    return depth


def _next_code(conn: sqlite3.Connection, scope: str, project_id: Optional[int]) -> str:
    if scope == "servidor":
        rows = conn.execute("SELECT code FROM tasks WHERE scope = 'servidor'").fetchall()
        prefix = SERVER_CODE_PREFIX
    else:
        rows = conn.execute(
            "SELECT code FROM tasks WHERE scope = 'projeto' AND project_id = ?", (project_id,)
        ).fetchall()
        prefix = ""
    numbers = [int(r["code"][len(prefix):]) for r in rows if r["code"][len(prefix):].isdigit()]
    return f"{prefix}{(max(numbers) + 1 if numbers else 1):02d}"


def _event(conn: sqlite3.Connection, task_id: int, ref: str, actor: str, action: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO task_events (task_id, task_ref, actor, action, detail_json) VALUES (?, ?, ?, ?, ?)",
        (task_id, ref, actor, action, json.dumps(detail, ensure_ascii=False)),
    )


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def create_delegation(
    conn: sqlite3.Connection,
    *,
    source_row: sqlite3.Row,
    target: str,
    mode: str,
    title: str,
    detail: str,
    actor: str,
    agent_hint: Optional[str] = None,
    job_id: Optional[int] = None,
    git_dirty: int = 0,
    pending: bool = False,
) -> dict[str, Any]:
    """Create a cross-project delegated task `B`, transition `source_row` (`A`) to `aguardando`,
    and auto-enqueue `B` through `run_grants` when eligible.

    `paralelo` leaves `A` untouched. A `handoff` whose report still has `pending` work becomes `retomar`,
    so finishing `B` cannot silently close `A`."""
    target_clean = (target or "").strip().lower()
    if not target_clean:
        raise DelegationError("informe o projeto destino (ou 'servidor')")
    if target_clean == "servidor":
        t_scope, t_project_id, t_slug = "servidor", None, None
    else:
        p = conn.execute("SELECT id, slug FROM projects WHERE slug = ?", (target_clean,)).fetchone()
        if p is None:
            raise DelegationError(f"projeto destino não encontrado: {target_clean[:40]}")
        t_scope, t_project_id, t_slug = "projeto", p["id"], p["slug"]

    src_slug = _slug_of(conn, source_row)
    if t_scope == source_row["scope"] and t_project_id == source_row["project_id"]:
        raise DelegationError("delegação para o mesmo escopo/projeto é proibida; resolva na própria tarefa")

    mode_clean = (mode or "").strip().lower()
    if mode_clean not in MODES:
        raise DelegationError("modo inválido: use 'handoff', 'retomar' ou 'paralelo'")
    title_clean = " ".join(redact(title or "").split())[:200]
    if len(title_clean) < 3:
        raise DelegationError("título da delegação muito curto (mínimo 3 caracteres)")
    detail_clean = redact(detail or "").strip()[:3000]
    if len(detail_clean) < DETAIL_MIN:
        raise DelegationError(f"detalhe da delegação muito curto (mínimo {DETAIL_MIN} caracteres)")

    open_count = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE delegated_from_id = ? AND status NOT IN ('feita', 'descartada')",
        (source_row["id"],),
    ).fetchone()[0]
    if open_count >= MAX_OPEN_DELEGATIONS:
        raise DelegationError(f"limite de {MAX_OPEN_DELEGATIONS} delegações abertas por tarefa atingido")

    # Deduplicate identical delegation for the same source task
    existing = conn.execute(
        "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
        "WHERE t.delegated_from_id = ? AND t.scope = ? AND t.project_id IS ? AND t.status != 'descartada'",
        (source_row["id"], t_scope, t_project_id),
    ).fetchall()
    for ex_row in existing:
        if _norm_key(ex_row["title"]) == _norm_key(title_clean):
            ex_ref = task_ref(ex_row["scope"], ex_row["project_slug"], ex_row["code"])
            return {"task_id": ex_row["id"], "ref": ex_ref, "status": ex_row["status"],
                    "mode": source_row["awaiting_mode"] or mode_clean, "job_id": None, "deduped": True}

    downgraded = False
    effective_mode = mode_clean
    if effective_mode == "handoff" and git_dirty > 0:
        effective_mode = "retomar"
        downgraded = True
    downgraded_pending = effective_mode == "handoff" and pending
    if downgraded_pending:
        effective_mode = "retomar"

    depth = delegation_depth(conn, source_row["id"]) + 1
    candidate_agent = (agent_hint or source_row["assigned_to"] or "").strip() or None
    if candidate_agent:
        ex_row = executors.enabled(conn, candidate_agent)
        if ex_row is None or ex_row["type"] in executors.ON_REQUEST_AGENTS:
            candidate_agent = None

    force_proposal = depth > MAX_DELEGATION_DEPTH or candidate_agent is None
    b_status = "proposta" if force_proposal else "aberta"

    src_ref = task_ref(source_row["scope"], src_slug, source_row["code"])
    code = _next_code(conn, t_scope, t_project_id)
    b_ref = task_ref(t_scope, t_slug, code)
    now_str = iso(jc.utcnow())
    body = (
        f"**Originada por delegação de [{src_ref}]({task_url(src_ref)})** "
        f"(modo: `{effective_mode}`, profundidade: `{depth}`).\n\n"
        f"{detail_clean}\n"
    )

    cur = conn.execute(
        "INSERT INTO tasks (scope, project_id, code, title, status, priority, body, depends_on, "
        "proposed_by, origin, created_at, updated_at, assigned_to, kind, delegated_from_id, delegated_by_job_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, 'tarefa', ?, ?)",
        (
            t_scope,
            t_project_id,
            code,
            title_clean,
            b_status,
            source_row["priority"] or "alta",
            body,
            actor if b_status == "proposta" else None,
            f"delegacao:{src_ref}",
            now_str,
            now_str,
            candidate_agent,
            source_row["id"],
            job_id,
        ),
    )
    b_id = cur.lastrowid
    _event(conn, b_id, b_ref, actor, "propose" if b_status == "proposta" else "create",
           {"title": title_clean, "status": b_status, "delegated_from": src_ref, "depth": depth})

    merged_mode = effective_mode
    if effective_mode == "paralelo":
        _event(conn, source_row["id"], src_ref, actor, "update", {
            "delegated": b_ref, "message": f"abriu {b_ref} em paralelo"})
    else:
        cur_deps = _loads_deps(source_row["depends_on"])
        if b_ref not in cur_deps:
            cur_deps.append(b_ref)
        if has_cycle(conn, source_row["id"], cur_deps, source_row["scope"], source_row["project_id"], src_slug):
            conn.rollback()
            raise DelegationError("delegação criaria ciclo de dependência")

        prev_mode = source_row["awaiting_mode"] if "awaiting_mode" in source_row.keys() else None
        merged_mode = "retomar" if "retomar" in (prev_mode, effective_mode) else effective_mode
        conn.execute(
            "UPDATE tasks SET status = 'aguardando', awaiting_mode = ?, depends_on = ?, updated_at = ? WHERE id = ?",
            (merged_mode, json.dumps(cur_deps), now_str, source_row["id"]),
        )
        _event(conn, source_row["id"], src_ref, actor, "update", {
            "status": [source_row["status"], "aguardando"],
            "awaiting_mode": merged_mode,
            "delegated": b_ref,
            "downgraded_dirty": downgraded,
            "downgraded_pending": downgraded_pending,
            "message": f"aguardando {b_ref} ({merged_mode})",
        })
    conn.commit()

    dispatched_job_id: Optional[int] = None
    approval_info: Optional[dict] = None
    if b_status == "aberta" and candidate_agent:
        dispatched_job_id, approval_info = _try_enqueue_delegated(conn, b_id, candidate_agent, src_ref)

    return {
        "task_id": b_id,
        "ref": b_ref,
        "status": b_status,
        "mode": merged_mode,
        "downgraded_dirty": downgraded,
        "downgraded_pending": downgraded_pending,
        "depth": depth,
        "job_id": dispatched_job_id,
        "approval": approval_info,
    }


def _try_enqueue_delegated(conn: sqlite3.Connection, task_id: int, agent: str,
                           src_ref: str) -> tuple[Optional[int], Optional[dict]]:
    """Create a `run_agent` job for `task_id`: `approved` when covered by `run_grant`, else `requested` (1-click)."""
    from fastapi import HTTPException
    from server.api_tasks import build_dispatch

    row = conn.execute(
        "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id WHERE t.id = ?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None, None
    tier = "senior" if row["priority"] == "alta" and run_grants.evaluate(
        conn, agent=agent, tier="senior", project_slug=row["project_slug"], task=row, now=jc.utcnow()
    )[0] is not None else "padrao"
    try:
        ref, payload, project_id = build_dispatch(conn, row, agent, tier)
        job_id, approval = run_grants.create_dispatch_job(
            conn,
            payload=payload,
            project_id=project_id,
            task=row,
            summary=f"Tarefa {ref} → {agent} (de {src_ref})"[:200],
            requested_by=f"delegacao:{src_ref}"[:80],
            require_grant=False,
        )
    except (HTTPException, run_grants.NoGrant, run_grants.Skipped):
        return None, None
    jc.hold_task(conn, task_id)
    _event(conn, task_id, ref, "cockpit", "update", {
        "job_id": job_id,
        "approved_by": approval["approved_by"],
        "auto_approval": approval["reason"],
        "message": f"despachada da delegação {src_ref} ({'aprovada' if approval['approved'] else 'aguarda aprovação'})",
    })
    conn.commit()
    return job_id, approval


def apply_from_report(conn: sqlite3.Connection, *, task_id: Optional[int], job_id: int,
                      agent: str, report: dict) -> list[dict]:
    """Process `DELEGAR:` items extracted from a run report. Returns created delegation summaries."""
    items = report.get("delegar") or []
    if not items or not isinstance(task_id, int) or isinstance(task_id, bool):
        return []
    created: list[dict] = []
    errors: list[str] = []
    git_dirty = int((report.get("git") or {}).get("dirty") or 0)
    pending = bool(report.get("nao_feito") or report.get("precisa"))
    for idx, item in enumerate(items):
        if idx >= MAX_FANOUT_PER_JOB:
            errors.append(f"item #{idx + 1} ignorado: máximo de {MAX_FANOUT_PER_JOB} delegações por execução")
            break
        source_row = conn.execute(
            "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if source_row is None:
            break
        try:
            res = create_delegation(
                conn,
                source_row=source_row,
                target=item.get("target", ""),
                mode=item.get("mode", "retomar"),
                title=item.get("title", ""),
                detail=item.get("detail", ""),
                actor=agent,
                agent_hint=item.get("agent") or agent,
                job_id=job_id,
                git_dirty=git_dirty,
                pending=pending,
            )
            created.append(res)
        except DelegationError as exc:
            errors.append(str(exc))
    if created:
        report["delegations"] = created
    if errors:
        report["delegation_errors"] = errors
        # A refused sibling leaves work behind: the origin must not close by itself.
        conn.execute("UPDATE tasks SET awaiting_mode = 'retomar' WHERE id = ? AND status = 'aguardando' "
                     "AND awaiting_mode = 'handoff'", (task_id,))
        conn.commit()
        report.setdefault("nao_feito", []).extend(f"delegação recusada pelo cockpit: {e}"[:300] for e in errors)
    return created


def on_task_finished(conn: sqlite3.Connection, finished_task_id: int, new_status: str,
                     now_iso: Optional[str] = None, _seen: Optional[set[int]] = None) -> None:
    """Re-evaluate any task waiting on `finished_task_id` when it becomes `feita` or `descartada`."""
    if new_status not in ("feita", "descartada"):
        return
    seen = _seen if _seen is not None else set()
    if finished_task_id in seen:
        return
    seen.add(finished_task_id)
    fin = conn.execute(
        "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id WHERE t.id = ?",
        (finished_task_id,),
    ).fetchone()
    if fin is None:
        return
    fin_ref = task_ref(fin["scope"], fin["project_slug"], fin["code"])
    now_str = now_iso or iso(jc.utcnow())

    waiters = conn.execute(
        "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
        "WHERE t.status IN ('aguardando', 'aberta') AND t.depends_on IS NOT NULL"
    ).fetchall()
    for w in waiters:
        deps = _loads_deps(w["depends_on"])
        w_slug = w["project_slug"]
        matched = any(
            (r := resolve_dep(conn, d, w["scope"], w["project_id"], w_slug)) is not None and r["id"] == finished_task_id
            for d in deps
        )
        if not matched:
            continue
        w_ref = task_ref(w["scope"], w_slug, w["code"])
        if new_status == "descartada":
            _event(conn, w["id"], w_ref, "cockpit", "update", {
                "blocking_discarded": fin_ref,
                "message": f"dependência {fin_ref} foi descartada; aguarda decisão do Hil",
            })
            conn.commit()
            continue
        st = deps_status(conn, w)
        if not st["ready"]:
            continue
        if w["status"] == "aguardando" and w["awaiting_mode"] == "handoff":
            conn.execute(
                "UPDATE tasks SET status = 'feita', awaiting_mode = NULL, completed_at = ?, updated_at = ? WHERE id = ?",
                (now_str, now_str, w["id"]),
            )
            _event(conn, w["id"], w_ref, "cockpit", "complete", {
                "status": ["aguardando", "feita"],
                "completed_via": fin_ref,
                "message": f"concluída automaticamente após handoff {fin_ref}",
            })
            jc.sync_parent(conn, w["id"])
            conn.commit()
            on_task_finished(conn, w["id"], "feita", now_str, seen)
        elif w["status"] == "aguardando":
            conn.execute(
                "UPDATE tasks SET status = 'aberta', awaiting_mode = NULL, unlocked_at = ?, updated_at = ? WHERE id = ?",
                (now_str, now_str, w["id"]),
            )
            _event(conn, w["id"], w_ref, "cockpit", "update", {
                "status": ["aguardando", "aberta"],
                "unlocked_by": fin_ref,
                "message": f"desbloqueada após conclusão de {fin_ref}; pronta para retomar",
            })
            conn.commit()


def completed_deps_context(conn: sqlite3.Connection, task_row: sqlite3.Row, limit: int = 700) -> str:
    """Compact `<<<DEPENDENCIAS ... DEPENDENCIAS>>>` summary of completed dependencies for resumed tasks."""
    deps = _loads_deps(task_row["depends_on"])
    if not deps:
        return ""
    slug = _slug_of(conn, task_row)
    lines: list[str] = []
    for raw in deps:
        target = resolve_dep(conn, raw, task_row["scope"], task_row["project_id"], slug)
        if target is None or target["status"] != "feita":
            continue
        t_ref = task_ref(target["scope"], target["project_slug"], target["code"])
        job_row = conn.execute(
            "SELECT report_json FROM jobs WHERE kind = 'run_agent' AND report_json IS NOT NULL "
            "AND json_extract(payload_json, '$.task_id') = ? ORDER BY id DESC LIMIT 1",
            (target["id"],),
        ).fetchone()
        summary_parts = [f"- {t_ref} ({target['title']}): concluída"]
        if job_row:
            try:
                rep = json.loads(job_row["report_json"])
                commits = (rep.get("git") or {}).get("commits") or []
                if commits:
                    summary_parts.append(f"  commit: {commits[0]}")
                for item in (rep.get("feito") or [])[:4]:
                    summary_parts.append(f"  feito: {item}")
                for item in (rep.get("encaminhamento") or [])[:3]:
                    summary_parts.append(f"  encaminhamento: {item}")
            except (ValueError, TypeError):
                pass
        lines.extend(summary_parts)
    if not lines:
        return ""
    blob = "\n".join(lines)
    if len(blob) > limit:
        blob = blob[: max(0, limit - 20)] + "\n  [resumo cortado]"
    return f"<<<DEPENDENCIAS\nDependências concluídas que desbloquearam esta tarefa:\n{blob}\nDEPENDENCIAS>>>\n"
