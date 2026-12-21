"""Curated script inventory. Editing prepares a review task and never runs code."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from server.script_catalog import SCRIPT_EXTENSIONS, inventory, load_curated
from server.api_run_grants import local_owner_dependency
from server.api_tasks import TaskCreate, create_task
from server.auth import Principal, require_principal
from server.collectors._util import redact
from server.collectors._util import project_dir, read_inside
from server.collectors._util import projects_with_path
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/scripts", tags=["scripts"])
require_owner = local_owner_dependency("edição de scripts")


def _source_ref(script: dict) -> str | None:
    project, path = script.get("project"), script.get("path")
    if not isinstance(project, str) or not isinstance(path, str) or path.startswith("/"):
        return None
    return path if path.startswith(project + "/") else f"{project}/{path}"


def _editable_repositories(conn: sqlite3.Connection) -> dict[str, tuple[Path, set[str]]]:
    repositories = {}
    for row in projects_with_path(conn):
        root = project_dir(row["local_path"]) if row["is_git"] else None
        if root is None:
            continue
        try:
            tracked = subprocess.run(
                ["git", "-c", f"safe.directory={root}", "-C", str(root), "ls-files", "-z"],
                check=True,
                capture_output=True,
                timeout=5,
            ).stdout.decode("utf-8").split("\x00")
        except (OSError, UnicodeError, subprocess.SubprocessError):
            continue
        repositories[row["slug"]] = (root, set(tracked))
    return repositories


def _editable_source(script: dict, repositories: dict[str, tuple[Path, set[str]]]) -> bool:
    ref = _source_ref(script)
    if not ref:
        return False
    relative = ref.split("/", 1)[1]
    repository = repositories.get(script["project"])
    if not repository or relative not in repository[1]:
        return False
    try:
        source = repository[0].joinpath(*relative.split("/")).resolve(strict=True)
        source.relative_to(repository[0])
        return source.is_file() and source.stat().st_size <= 65536 and os.access(source, os.R_OK)
    except (OSError, ValueError):
        return False


def project_root(conn: sqlite3.Connection, slug: str) -> Path | None:
    row = conn.execute(
        "SELECT a.local_path, a.is_git FROM projects p "
        "JOIN project_access a ON a.project_id = p.id "
        "WHERE p.slug = ? AND p.stage != 'arquivado'",
        (slug,),
    ).fetchone()
    if not row or not row["is_git"]:
        return None
    return project_dir(row["local_path"])


_SECRET_SOURCE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}\b"
    r"|\bxox[baprs]-[A-Za-z0-9-]{20,}\b"
    r"|\bAIza[A-Za-z0-9_-]{30,}\b"
    r"|\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"
    r"|\bsk-(?:proj-|org-)?[A-Za-z0-9_-]{20,}\b"
    r"|\bxai-[A-Za-z0-9_-]{20,}\b"
    r"|\bhf_[A-Za-z0-9]{20,}\b"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
    re.IGNORECASE,
)


def _safe_content(content: str) -> None:
    if "\ufffd" in content or redact(content) != content or _SECRET_SOURCE.search(content):
        raise HTTPException(409, "Conteúdo sensível ou inválido; editor bloqueado.")


def source_path(path: str, conn: sqlite3.Connection) -> dict:
    if not isinstance(path, str) or len(path) > 512 or "\x00" in path or "\\" in path:
        raise HTTPException(404, "Script fora do catálogo")
    parts = path.split("/")
    if len(parts) < 3 or any(part in ("", ".", "..") for part in parts):
        raise HTTPException(404, "Script fora do catálogo")
    slug, relative = parts[0], "/".join(parts[1:])
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", slug):
        raise HTTPException(404, "Script fora do catálogo")
    allowed = next(
        (script for script in inventory(conn)["scripts"] if _source_ref(script) == path),
        None,
    )
    if not allowed or Path(relative).suffix not in SCRIPT_EXTENSIONS:
        raise HTTPException(404, "Script fora do catálogo")
    root = project_root(conn, slug)
    if root is None:
        raise HTTPException(404, "Projeto indisponível")
    try:
        subprocess.run(
            [
                "git",
                "-c",
                f"safe.directory={root}",
                "-C",
                str(root),
                "ls-files",
                "--error-unmatch",
                "--",
                relative,
            ],
            check=True,
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(404, "Script fora do catálogo") from None
    content = read_inside(root, root.joinpath(*parts[1:]), max_size=65536)
    if content is None:
        raise HTTPException(404, "Script indisponível")
    _safe_content(content)
    return {
        "content": content,
        "revision": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "project": slug,
        "relative_path": relative,
    }


def propose_path(path: str, body: "Proposal", principal: Principal, conn: sqlite3.Connection) -> dict:
    current = source_path(path, conn)
    if current["revision"] != body.revision:
        raise HTTPException(409, "O script mudou. Reabra o editor antes de propor a edição.")
    _safe_content(body.content)
    if current["content"] == body.content:
        raise HTTPException(422, "Nenhuma alteração")
    patch = "\n".join(
        difflib.unified_diff(
            current["content"].splitlines(),
            body.content.splitlines(),
            f"a/{current['relative_path']}",
            f"b/{current['relative_path']}",
            lineterm="",
        )
    )
    return create_task(
        TaskCreate(
            scope="projeto",
            project=current["project"],
            status="proposta",
            title=f"Revisar alteração em {Path(current['relative_path']).name}",
            body=f"{redact(body.reason)}\n\nRevisão de base: `{body.revision}`\n\n````diff\n{redact(patch)}\n````",
        ),
        principal,
        conn,
    )


@router.get("", dependencies=[Depends(require_principal)])
def catalog(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    scripts = inventory(conn)["scripts"]
    repositories = _editable_repositories(conn)
    for script in scripts:
        ref = _source_ref(script)
        if not ref:
            continue
        script["editable"] = _editable_source(script, repositories)
        if not script["editable"]:
            script["gaps"].append("Fonte bloqueada pelas permissões do projeto; consulta apenas.")
    return {"scripts": scripts}


@router.get("/source", dependencies=[Depends(require_owner)])
def catalog_source(path: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return source_path(path, conn)


@router.get("/{name}", dependencies=[Depends(require_owner)])
def source(name: str) -> dict:
    curated = load_curated()
    if name not in curated["scripts"]:
        raise HTTPException(404, "Script fora do catálogo")
    path = Path(curated["root"]) / curated["folder"] / name
    if path.resolve() != path or not path.is_file():
        raise HTTPException(404, "Arquivo indisponível")
    with path.open("rb") as file:
        data = file.read(65537)
    if len(data) > 65536:
        raise HTTPException(413, "Script excede 64 KB")
    content = data.decode("utf-8")
    _safe_content(content)
    return {"content": content, "revision": hashlib.sha256(data).hexdigest()}


class Proposal(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    content: str = Field(max_length=65536)
    reason: str = Field(min_length=3, max_length=500)


async def proposal_body(request: Request) -> Proposal:
    try:
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise ValueError()
        raw = await request.body()
        if len(raw) > 524288:
            raise ValueError()
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError()
        return Proposal.model_validate(body)
    except (ValueError, UnicodeError, ValidationError, HTTPException):
        raise HTTPException(422, "Pedido de proposta inválido.") from None


@router.post("/propose", status_code=201, dependencies=[Depends(require_write)])
def catalog_propose(
    path: str,
    body: Proposal = Depends(proposal_body),
    principal: Principal = Depends(require_owner),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    return propose_path(path, body, principal, conn)


@router.post("/{name}/propose", status_code=201, dependencies=[Depends(require_write)])
def propose(name: str, body: Proposal = Depends(proposal_body), principal: Principal = Depends(require_owner),
            conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    current = source(name)
    if current["revision"] != body.revision:
        raise HTTPException(409, "O script mudou. Reabra o editor antes de propor a edição.")
    _safe_content(body.content)
    if current["content"] == body.content:
        raise HTTPException(422, "Nenhuma alteração")
    curated = load_curated()
    path = f"{curated['folder']}/{name}"
    patch = "\n".join(difflib.unified_diff(current["content"].splitlines(), body.content.splitlines(),
                                          f"a/{path}", f"b/{path}", lineterm=""))
    return create_task(TaskCreate(scope="projeto", project=curated["project"], status="proposta",
                                  title=f"Revisar alteração em {name}",
                                  body=f"{redact(body.reason)}\n\nRevisão de base: `{body.revision}`\n\n"
                                       f"````diff\n{redact(patch)}\n````"),
                       principal, conn)
