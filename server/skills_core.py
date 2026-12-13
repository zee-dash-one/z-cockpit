"""Skills: leitura do acervo (z-skills, a fonte de verdade) e do inventário do que cada agente tem instalado.

Só biblioteca padrão. A API (`api_skills`) lê; quem grava é `skills_sync`, que roda como melchior.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Optional

SEGMENT = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_TEXT = 200_000
MAX_DESCRIPTION = 1024
AGENT_DIRS = {"claude": ".claude/skills", "codex": ".codex/skills", "gemini": ".gemini/skills", "opencode": ".config/opencode/skills"}
CONTAINERS = {"malice": "malice-hermes", "cubu": "cubu-brain-hil-hermes-1"}
LABELS = {"claude": "Claude", "codex": "Codex", "gemini": "Gemini", "opencode": "OpenCode", "malice": "MALICE", "cubu": "CUBU"}


def agents() -> list[dict]:
    """Quem pode ter skills: `local` recebe cópia pela tela; os contêineres têm instalador próprio (só leitura)."""
    return [{"id": a, "label": LABELS.get(a, a), "local": a in AGENT_DIRS} for a in (*AGENT_DIRS, *CONTAINERS)]

# Skills nossas que ainda vivem fora do z-skills, ao lado do instalador que as lê (pasta relativa a /data/git/z-one).
OUTSIDE_DIRS = {"z-server-01/scripts/hermes/box-tools/skills": "box (instalador do z-server-01)",
                "reserva-em-dia-bots/malice/skills": "MALICE (instalador do reserva-em-dia-bots)",
                "cubu_bot/core/hermes/skills": "cubu_bot"}
CATEGORIES = ("conteudo/textos", "conteudo/localizacao", "engenharia", "midia/audio", "midia/imagem", "midia/video",
              "operacao", "projetos/devotio")


def repo_dir() -> Path:
    return Path(os.environ.get("COCKPIT_SKILLS_REPO") or "/data/git/z-one/z-skills")


def state_dir() -> Path:
    return Path(os.environ.get("COCKPIT_SKILLS_STATE") or "/opt/data/z-cockpit/skills")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def front_matter(text: str) -> dict:
    """`name` e `description` do cabeçalho YAML (linha simples, entre aspas ou bloco `>`/`|`). {} sem cabeçalho."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict = {}
    i = 1
    while i < len(lines) and lines[i].strip() != "---":
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if value[:1] in (">", "|"):
            block = []
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()) and lines[i].strip() != "---":
                block.append(lines[i].strip())
                i += 1
            value = " ".join(b for b in block if b)
        elif len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            try:
                value = json.loads(value) if value[0] == '"' else value[1:-1].replace("''", "'")
            except ValueError:
                value = value[1:-1]
        out[key] = value
    return out if i < len(lines) else {}


def problems(text: str) -> list[str]:
    """Por que este texto não pode ser gravado como SKILL.md (vazio = pode)."""
    if len(text.encode()) > MAX_TEXT:
        return ["o texto passa de 200 KB"]
    meta = front_matter(text)
    if not meta:
        return ["falta o cabeçalho entre linhas --- (name e description)"]
    out = []
    if not str(meta.get("name", "")).strip():
        out.append("o cabeçalho precisa de name")
    desc = str(meta.get("description", "")).strip()
    if not desc:
        out.append("o cabeçalho precisa de description (é o que faz o agente escolher a skill)")
    elif len(desc) > MAX_DESCRIPTION:
        out.append(f"description com {len(desc)} caracteres; o limite é {MAX_DESCRIPTION}")
    return out


def skill_path(repo: Path, rel: str) -> Path:
    """`categoria/nome/SKILL.md` dentro do acervo, sem fuga nem link simbólico. Levanta ValueError."""
    parts = str(rel).split("/")
    if len(parts) < 3 or parts[-1] != "SKILL.md" or not all(SEGMENT.match(p) for p in parts[:-1]):
        raise ValueError("caminho de skill inválido")
    path = repo.joinpath(*parts)
    probe = repo
    for p in parts:
        probe = probe / p
        if probe.is_symlink():
            raise ValueError("o caminho passa por um link simbólico")
    return path


def tree_sha(folder: Path) -> str:
    """Um hash da pasta inteira da skill (nome e conteúdo de cada arquivo), para dizer se a cópia está em dia."""
    h = hashlib.sha256()
    for f in sorted(folder.rglob("*")):
        if f.is_file() and not f.is_symlink() and "__pycache__" not in f.parts and f.stat().st_size < 2_000_000:
            h.update(f.relative_to(folder).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def repo_skills(repo: Path) -> list[dict]:
    out = []
    for f in sorted(repo.rglob("SKILL.md")):
        rel = f.relative_to(repo).as_posix()
        try:
            skill_path(repo, rel)
            text = f.read_text(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            continue
        meta = front_matter(text)
        parts = rel.split("/")
        out.append({"id": rel, "name": parts[-2], "category": "/".join(parts[:-2]), "title": str(meta.get("name") or parts[-2]),
                    "description": str(meta.get("description") or ""), "sha": sha(f.read_bytes()), "tree": tree_sha(f.parent),
                    "updated_at": int(f.stat().st_mtime)})
    return out


def inventory() -> dict:
    try:
        return json.loads((state_dir() / "inventory.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sampled_at": None, "installed": []}


def catalog(repo: Optional[Path] = None) -> dict:
    """O que a tela mostra: skills do z-skills com quem as tem, e as nossas que ainda estão fora dele."""
    repo = repo or repo_dir()
    inv = inventory()
    installed = inv.get("installed") or []
    skills = repo_skills(repo)
    names = {s["name"] for s in skills}
    for s in skills:
        rows = []
        for i in installed:
            if i.get("name") != s["name"]:
                continue
            same = i.get("tree") == s["tree"] if i.get("tree") else i.get("sha") == s["sha"]
            rows.append({"agent": i["agent"], "state": "em_dia" if same else "diferente", "local": i["agent"] in AGENT_DIRS})
        s["installed"] = rows
        s["source"] = "z-skills"
    outside: dict = {}
    for i in installed:
        if i.get("name") in names or not i.get("ours"):
            continue
        row = outside.setdefault(i["name"], {"id": f"fora:{i['name']}", "name": i["name"], "category": "fora do z-skills",
                                             "title": i["name"], "description": i.get("description") or "", "source": "fora",
                                             "installed": []})
        row["installed"].append({"agent": i["agent"], "state": "fora", "local": i["agent"] in AGENT_DIRS})
    for s in skills:
        s.pop("tree", None)
    return {"sampled_at": inv.get("sampled_at"), "skills": skills + sorted(outside.values(), key=lambda x: x["name"]),
            "agents": agents(), "categories": list(CATEGORIES)}
