"""Preparação padrão de um projeto: pasta, git, AGENTS.md, .docs/ e o `zk` em arquivo único.

Roda no executor de agentes (usuário dono dos repositórios), logo antes da primeira execução no projeto. Só cria o
que falta: nunca sobrescreve arquivo existente. `repo_state` é a leitura (só `stat`) usada pela tela.
"""

from __future__ import annotations

import io
import os
import subprocess
import zipfile
from pathlib import Path
from typing import Optional

from server import jobs_core as jc
from server.config import repos_base

ZK_DIR = Path(__file__).resolve().parents[1] / "zk"
ZK_MODULES = ("__init__.py", "cli.py", "core.py")
ZK_MAIN = "from zk.cli import main\n\nraise SystemExit(main())\n"
ZK_SHEBANG = b"#!/usr/bin/env python3\n"
API = "http://127.0.0.1:9090/api"


def zk_bundle() -> bytes:
    """`zk` como zipapp determinístico: fontes iguais dão bytes iguais (datas e ordem fixas)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        entries = [("__main__.py", ZK_MAIN.encode())] + [(f"zk/{n}", (ZK_DIR / n).read_bytes()) for n in ZK_MODULES]
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return ZK_SHEBANG + buf.getvalue()


def project_dir(slug: str) -> str:
    """Caminho do projeto dentro da base; recusa slug inválido ou caminho que saia da base."""
    if not jc.valid_slug(slug):
        raise ValueError("slug inválido")
    base = os.path.realpath(repos_base())
    path = os.path.realpath(os.path.join(base, slug))
    if os.path.dirname(path) != base:
        raise ValueError("pasta fora da base dos repositórios")
    return path


def agents_md(slug: str, name: str) -> str:
    return f"""# {name}

> **Antes de procurar nos docs: use `python3 zk find --q <termos>` (na raiz), não `grep -r`.** Depois
> `python3 zk show <id> --toc` e `python3 zk show <id> --section <âncora>`.

Projeto gerenciado pelo z-cockpit. As tarefas moram no cockpit, não em arquivos.

## Como trabalhar numa tarefa

1. Leia a tarefa: `curl -s {API}/tasks/<id>` (o id vem no pedido). Contexto do projeto:
   `curl -s "{API}/agent/context?project={slug}"`.
2. Trabalhe só nesta pasta. Teste antes do código quando houver código.
3. Documentação em português, em `.docs/` (um arquivo por assunto, com o cabeçalho de `.docs/INDEX.md`).
   Rode `python3 zk build && python3 zk validate` depois de mexer em `.docs/`.
4. Faça commit do que mudou (mensagem em inglês). Não faça push, deploy nem convite de bot sem pedido do Hil.
5. O pedido do Hil já é a aprovação: uma tarefa por pedido, executada até o fim. Não abra tarefa nova para o que sobrou nem
   para o Hil: o que só ele pode fazer vai numa lista curta no relatório. Pedido sem tarefa: `POST {API}/tasks` com
   `Authorization: Bearer $(cat /etc/z-cockpit/agent-tokens/opencode.token)` e corpo
   `{{"project": "{slug}", "code": "10", "title": "...", "body": "objetivo e checklist", "depends_on": ["..."]}}`.
   Outro agente deve executar: `POST {API}/tasks/<id>/dispatch` com `{{"agent": "...", "tier": "..."}}`.
6. Nunca grave senha, token ou chave em arquivo, log ou resposta.

O cockpit marca a tarefa como em andamento ao começar e como feita quando você termina sem erro.
"""


def index_md(slug: str, name: str) -> str:
    return f"""---
id: {slug}
title: "{name}: mapa da documentação"
summary: "Mapa dos documentos do projeto {name}."
kind: index
tags: [{slug}]
status: stable
updated: 2026-12-07
---

# {name}

## Contexto

Mapa da documentação. Cada documento novo entra na tabela abaixo.

| Documento | Para que serve |
| --- | --- |
"""


GITIGNORE = ".env\n.env.*\n!.env.example\n*.local\n__pycache__/\nnode_modules/\n"


def ensure_project(slug: str, name: Optional[str] = None) -> list[str]:
    """Cria o que falta para o projeto ficar pronto. Devolve o que foi criado (vazio = já estava pronto)."""
    path = project_dir(slug)
    name = name or slug
    made: list[str] = []
    if not os.path.isdir(path):
        os.mkdir(path, 0o2775)
        made.append("pasta")
    if not os.path.exists(os.path.join(path, ".git")):
        subprocess.run(["git", "init", "-q", "-b", "main", path], check=True, timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        made.append("git")
    files = {"AGENTS.md": agents_md(slug, name), ".gitignore": GITIGNORE,
             os.path.join(".docs", "INDEX.md"): index_md(slug, name)}
    for rel, text in files.items():
        full = os.path.join(path, rel)
        if os.path.lexists(full):
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "x", encoding="utf-8") as fh:
            fh.write(text)
        made.append(rel)
    zk = os.path.join(path, "zk")
    if not os.path.lexists(zk):
        with open(zk, "xb") as fh:
            fh.write(zk_bundle())
        os.chmod(zk, 0o755)
        made.append("zk")
    if made:
        subprocess.run(["python3", "zk", "build"], cwd=path, check=False, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return made


def repo_state(slug: str) -> dict:
    """O que a tela mostra: a pasta existe e já está preparada? Só `stat`, nada é aberto."""
    try:
        path = project_dir(slug)
    except ValueError:
        return {"ready": False, "exists": False, "missing": ["slug inválido"]}
    if not os.path.isdir(path):
        return {"ready": False, "exists": False, "missing": ["pasta", "git", "AGENTS.md", ".docs", "zk"]}
    want = {"git": ".git", "AGENTS.md": "AGENTS.md", ".docs": os.path.join(".docs", "INDEX.md"), "zk": "zk"}
    missing = [k for k, rel in want.items() if not os.path.lexists(os.path.join(path, rel))]
    return {"ready": not missing, "exists": True, "missing": missing,
            "has_todo": os.path.isdir(os.path.join(path, ".todo"))}


def unregistered_folders(known: set) -> list[str]:
    """Pastas da base que ainda não são projeto no cockpit (para cadastrar com um clique)."""
    base = repos_base()
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    return [n for n in names if n not in known and not n.startswith(".") and jc.valid_slug(n)
            and os.path.isdir(os.path.join(base, n)) and not os.path.islink(os.path.join(base, n))]
