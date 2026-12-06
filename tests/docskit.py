"""Apoio dos testes da gestão de docs (fase 2): repositório git temporário com `.docs/` em níveis.

Nunca toca repositório real: tudo nasce em `tmp_path/repos/<slug>`. O git dos testes roda sem configuração
global nem de sistema (sem hooks ou filtros do usuário que roda a suíte).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from tests.authkit import ORIGIN, add_user, session_headers  # noqa: F401
from tests.conftest import add_access
from tests.zkkit import node, put
from zk import core as zk

AUTHOR_NAME = "Hil Teste"
AUTHOR_EMAIL = "hil@example.test"


def git_env(home: Path) -> dict:
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "LANG": "C.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}


def git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          env=git_env(repo.parent), check=False)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {args} falhou: {proc.stderr}")
    return proc.stdout


def sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


ROOT_BODY = ("## Áreas\n\n- [Segurança](seguranca.md): quem pode o quê.\n- [Guia](guia.md): como usar.\n")
AREA_BODY = "## Filhos\n\n- [Autenticação](seguranca/auth.md)\n- [Segredos](seguranca/segredos.md)\n"


def leaf(id_: str, title: str, parent: str, body: str = "## Detalhe\n\nTexto do detalhe.\n") -> str:
    return node(id_, title, f"{title}: quando ler.", kind="reference", parent=parent, body=body)


def build_repo(root: Path) -> Path:
    """Raiz (L1) → área `seguranca` (L2) → duas folhas; e um guia solto ligado à raiz. Índice gerado e commitado."""
    put(root, ".docs/INDEX.md", node("demo", "Documentação do demo", "Mapa das áreas do demo: comece aqui.",
                                     kind="index", tags=["mapa"], body=ROOT_BODY))
    put(root, ".docs/seguranca.md", node("demo.seguranca", "Segurança", "Índice de segurança.", kind="index",
                                         parent="demo", tags=["seguranca"], body=AREA_BODY))
    put(root, ".docs/seguranca/auth.md", leaf("demo.seguranca.auth", "Autenticação", "demo.seguranca"))
    put(root, ".docs/seguranca/segredos.md", leaf("demo.seguranca.segredos", "Segredos", "demo.seguranca"))
    put(root, ".docs/guia.md", leaf("demo.guia", "Guia", "demo"))
    put(root, "README.md", "# Demo\n")
    put(root, "server/app.py", "print('oi')\n")
    zk.write_index(zk.scan(root))
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", AUTHOR_NAME)
    git(root, "config", "user.email", AUTHOR_EMAIL)
    git(root, "add", "-A")
    git(root, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "inicial")
    return root


@pytest.fixture
def docs_env(tmp_path, monkeypatch, conn, pid):
    """Repositório `alpha` gravável (lista do servidor), cadastrado no projeto `alpha`."""
    base = tmp_path / "repos"
    repo = build_repo(base / "alpha")
    (base / "beta").mkdir(parents=True)
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_DOCS_WRITE_REPOS", "alpha")
    add_access(conn, pid["alpha"], repo)
    return {"base": base, "repo": repo}


@pytest.fixture
def hil(client, conn, local_mode):  # noqa: F811 - local_mode vem do authkit via import no teste
    add_user(conn)
    return session_headers(client)


def read(repo: Path, rel: str) -> str:
    return (repo / rel).read_text(encoding="utf-8")


def create_op(path: str, content: str) -> dict:
    return {"op": "create", "path": path, "content": content}


def update_op(repo: Path, path: str, content: str) -> dict:
    return {"op": "update", "path": path, "content": content, "base_sha256": sha((repo / path).read_bytes())}


def delete_op(repo: Path, path: str, **extra) -> dict:
    return {"op": "delete", "path": path, "base_sha256": sha((repo / path).read_bytes()), **extra}


def propose(client, headers, ops, project="alpha", reason="ajuste de teste"):
    return client.post("/api/knowledge/changes", json={"project": project, "reason": reason, "ops": ops},
                       headers=headers)


def approve(client, headers, change_id):
    return client.post(f"/api/knowledge/changes/{change_id}/approve", headers=headers)


def run_writer():
    from server import docs_writer

    return docs_writer.run_once(max_jobs=5)


def head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def changed_in(repo: Path, rev: str = "HEAD") -> set[str]:
    out = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", rev)
    return {ln for ln in out.splitlines() if ln}
