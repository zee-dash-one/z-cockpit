"""Executor das skills (roda como melchior: lê as pastas dos agentes e tem a credencial de push).

`python -m server.skills_sync`: aplica os pedidos de `<estado>/inbox/*.json` (salvar, criar, instalar, trazer) e
reescreve `<estado>/inventory.json`. A API só grava pedidos, e só a sessão do hil pode pedir.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from server import skills_core as sk
from server.collectors._util import redact

SECRET = re.compile(r"sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|tskey-[a-z]+-")


class Refused(Exception):
    pass


def home() -> Path:
    return Path(os.environ.get("COCKPIT_SKILLS_HOME") or Path.home())


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True, timeout=120,
                       env={"EMAIL": "z-cockpit@localhost", **os.environ})   # só vale sem identidade configurada
    if check and r.returncode:
        raise Refused(f"git {args[0]} falhou: {redact((r.stderr or r.stdout).strip())[:200]}")
    return r.stdout.strip()


# ---------------------------------------------------------------- inventário

def _local(agent: str, folder: Path) -> list[dict]:
    out = []
    if not folder.is_dir():
        return out
    for d in sorted(folder.iterdir()):
        f = d / "SKILL.md"
        if d.name.startswith(".") or d.name == "synced" or not f.is_file():
            continue
        data = f.read_bytes()
        out.append({"agent": agent, "name": d.name, "sha": sk.sha(data), "tree": sk.tree_sha(d), "ours": True,
                    "description": sk.front_matter(data.decode("utf-8", "replace")).get("description", "")[:400]})
    return out


def _container(agent: str, box: str) -> list[dict]:
    """Só leitura. Nos contêineres a maioria é de fábrica do Hermes: `ours` fica falso (só conta se o nome é do acervo)."""
    script = "cd /opt/data/skills 2>/dev/null && find . -name SKILL.md -exec sha256sum {} +"
    try:
        r = subprocess.run(["docker", "exec", box, "sh", "-c", script], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines():
        digest, _, path = line.partition("  ")
        parts = path.split("/")
        if len(parts) >= 3:
            out.append({"agent": agent, "name": parts[-2], "sha": digest, "ours": False})
    return out


def scan() -> list[dict]:
    rows: list[dict] = []
    for agent, rel in sk.AGENT_DIRS.items():
        rows += _local(agent, home() / rel)
    for agent, box in sk.CONTAINERS.items():
        if not os.environ.get("COCKPIT_SKILLS_NO_DOCKER"):
            rows += _container(agent, box)
    base = sk.repo_dir().parent
    for rel, label in sk.OUTSIDE_DIRS.items():
        folder = base / rel
        for f in sorted(folder.rglob("SKILL.md")) if folder.is_dir() else []:
            data = f.read_bytes()
            rows.append({"agent": label, "name": f.parent.name, "sha": sk.sha(data), "ours": True,
                         "description": sk.front_matter(data.decode("utf-8", "replace")).get("description", "")[:400]})
    return rows


def write_inventory() -> None:
    target = sk.state_dir() / "inventory.json"
    body = json.dumps({"sampled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "installed": scan()}, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=sk.state_dir(), prefix=".inv-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.chmod(tmp, 0o664)
    os.replace(tmp, target)


# ---------------------------------------------------------------- pedidos

def _clean(repo: Path, *paths: str) -> None:
    if git(repo, "branch", "--show-current") != "main":
        raise Refused("o z-skills não está na main; alguém está trabalhando nele")
    if git(repo, "status", "--porcelain", "--", *paths):
        raise Refused("há alterações não commitadas neste arquivo; alguém está editando")


def _sync(repo: Path) -> None:
    """Traz a origem antes de escrever, só com a árvore inteira limpa: nunca mexe no que outra pessoa não commitou."""
    if git(repo, "remote") and not git(repo, "status", "--porcelain"):
        git(repo, "pull", "-q", "--ff-only", check=False)


def _commit(repo: Path, paths: list[str], message: str) -> str:
    """Confere o acervo, commita só estes caminhos e envia. Se a conferência falhar, desfaz."""
    check = repo / "tests" / "validar_links.py"
    if check.is_file():
        r = subprocess.run([sys.executable, str(check)], capture_output=True, text=True, timeout=60, cwd=repo)
        if r.returncode:
            git(repo, "checkout", "-q", "--", *[p for p in paths if git(repo, "ls-files", "--", p)], check=False)
            git(repo, "clean", "-qfd", "--", *paths, check=False)
            raise Refused("os testes do z-skills falharam: " + r.stdout.strip()[-200:])
    git(repo, "add", "-A", "--", *paths)
    if not git(repo, "status", "--porcelain", "--", *paths):
        return "nada mudou"
    git(repo, "commit", "-qm", message, "--", *paths)
    if not git(repo, "remote"):
        return "gravado e commitado"
    try:
        git(repo, "push", "-q", "origin", "main")
    except Refused as exc:
        return f"gravado e commitado, mas o envio falhou ({exc}); será preciso enviar depois"
    return "gravado, commitado e enviado"


def _text_ok(text: str, *, flow: bool = False) -> str:
    text = str(text).replace("\r\n", "\n")
    bad = sk.problems(text, flow=flow)
    if SECRET.search(text):
        bad.append("o texto parece conter uma chave ou senha")
    if bad:
        raise Refused("; ".join(bad))
    return text if text.endswith("\n") else text + "\n"


def op_save(repo: Path, req: dict) -> str:
    path = sk.skill_path(repo, req["path"])
    _clean(repo, req["path"])
    _sync(repo)
    if not path.is_file():
        raise Refused("a skill não existe mais")
    if sk.sha(path.read_bytes()) != req.get("base_sha"):
        raise Refused("a skill mudou desde que você abriu; reabra para não apagar a mudança")
    flow = sk.is_flow(req["path"])
    path.write_text(_text_ok(req["text"], flow=flow), encoding="utf-8")
    return _commit(repo, [req["path"]], f"skills: update {path.stem if flow else path.parent.name} (cockpit)")


def _index(repo: Path, rel: str, name: str, category: str, description: str) -> list[str]:
    """O acervo exige que toda skill esteja no catálogo; o inventário do README ganha a entrada na categoria."""
    line = " ".join(description.split())[:200]
    done = []
    readme = repo / "README.md"
    if readme.is_file():
        s = readme.read_text(encoding="utf-8")
        head = f"### `{category}`\n"
        entry = f"\n**[{name}]({rel})**\n\n{line}\n"
        s = s.replace(head, head + entry, 1) if head in s else s.rstrip("\n") + f"\n\n{head}{entry}"
        readme.write_text(s, encoding="utf-8")
        done.append("README.md")
    cat = repo / "CATALOGO.md"
    if cat.is_file():
        s = cat.read_text(encoding="utf-8").rstrip("\n")
        head = "## Novas (criadas pelo cockpit; mover para a seção certa)"
        if head not in s:
            s += f"\n\n{head}\n\n| Tarefa | Skill |\n|---|---|"
        s += f"\n| {line.replace('|', '/')} | [{name}]({rel}) |\n"
        cat.write_text(s, encoding="utf-8")
        done.append("CATALOGO.md")
    return done


def _new_rel(req: dict) -> str:
    category, name = str(req.get("category", "")), str(req.get("name", ""))
    if category not in (*sk.CATEGORIES, sk.FLOWS):
        raise Refused("categoria fora da lista")
    if not sk.SEGMENT.match(name):
        raise Refused("nome com letras minúsculas, números e hífen")
    return f"{category}/{name}.md" if category == sk.FLOWS else f"{category}/{name}/SKILL.md"


def op_create(repo: Path, req: dict) -> str:
    rel = _new_rel(req)
    path = sk.skill_path(repo, rel)
    _clean(repo, "README.md", "CATALOGO.md", rel)
    _sync(repo)
    flow = sk.is_flow(rel)
    if path.exists() or (not flow and any(s["name"] == req["name"] for s in sk.repo_skills(repo))):
        raise Refused("já existe um com esse nome")
    desc = " ".join(str(req.get("description", "")).split())
    if flow:
        title = req["name"].replace("-", " ").capitalize()
        text = _text_ok(f"---\ntitulo: {title}\nquando: {desc}\n---\n1. Entenda o pedido antes de começar.\n2. Faça o trabalho e mostre o resultado.\n", flow=True)
    else:
        text = _text_ok(f"---\nname: {req['name']}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n---\n\n# {req['name']}\n\n"
                        "## Quando usar\n\n\n## Passos\n\n1. \n\n## Como saber que ficou bom\n\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return _commit(repo, [rel, *_index(repo, rel, req["name"], req["category"], desc)], f"skills: add {req['name']} (cockpit)")


def op_install(repo: Path, req: dict) -> str:
    if sk.is_flow(req["path"]):
        raise Refused("fluxo não se instala em pasta de agente; o instalador do bot cuida dele")
    source = sk.skill_path(repo, req["path"]).parent
    agent = req.get("agent")
    if agent not in sk.AGENT_DIRS:
        raise Refused("só instalo nas pastas locais dos agentes; os contêineres têm instalador próprio")
    if not (source / "SKILL.md").is_file() or any(f.is_symlink() for f in source.rglob("*")):
        raise Refused("a skill de origem não existe ou tem link simbólico")
    base = home() / sk.AGENT_DIRS[agent]
    base.mkdir(parents=True, exist_ok=True)
    dest = base / source.name
    if dest.exists() or dest.is_symlink():
        keep = home() / "backups" / "skills" / f"{agent}-{source.name}-{time.strftime('%Y%m%d%H%M%S')}"
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dest), str(keep))
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return f"instalada em {agent}"


def op_import(repo: Path, req: dict) -> str:
    """Traz para o z-skills a versão que um agente local tem (skill nova no acervo, ou atualização da que já existe)."""
    agent, name = req.get("agent"), str(req.get("name", ""))
    if agent not in sk.AGENT_DIRS or not sk.SEGMENT.match(name):
        raise Refused("só trago de uma pasta local de agente")
    source = home() / sk.AGENT_DIRS[agent] / name
    if source.is_symlink() or not (source / "SKILL.md").is_file():
        raise Refused("a skill não está mais nessa pasta")
    files = [f for f in source.rglob("*") if "__pycache__" not in f.parts]
    if any(f.is_symlink() for f in files) or sum(f.stat().st_size for f in files if f.is_file()) > 5_000_000:
        raise Refused("a pasta tem link simbólico ou passa de 5 MB")
    if any(SECRET.search(f.read_text(encoding="utf-8", errors="replace")) for f in files if f.is_file()):
        raise Refused("há algo que parece chave ou senha na pasta")
    text = _text_ok((source / "SKILL.md").read_text(encoding="utf-8"))
    found = next((s for s in sk.repo_skills(repo) if s["name"] == name), None)
    rel = found["id"] if found else _new_rel({"category": req.get("category"), "name": name})
    target = sk.skill_path(repo, rel).parent
    folder = rel.rsplit("/", 1)[0]
    _clean(repo, "README.md", "CATALOGO.md", folder)
    _sync(repo)
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    extra = [] if found else _index(repo, rel, name, req["category"], sk.front_matter(text).get("description", ""))
    return _commit(repo, [folder, *extra], f"skills: import {name} from {agent} (cockpit)")


OPS = {"save": op_save, "create": op_create, "install": op_install, "import": op_import}


def _inventory_safely() -> None:
    try:
        write_inventory()
    except Exception as exc:  # noqa: BLE001 - sem inventário os pedidos ainda têm resposta
        print(f"inventário falhou: {type(exc).__name__}", file=sys.stderr)


def _apply(f: Path, done: Path) -> None:
    """O pedido sai da caixa de entrada antes de rodar: um que derrube o processo não dispara o serviço em laço."""
    working = f.with_suffix(".processing")
    os.replace(f, working)
    result = {"state": "failed", "message": "o serviço parou no meio do pedido"}
    try:
        req = json.loads(working.read_text(encoding="utf-8"))
        result = {"state": "done", "message": OPS[req["op"]](sk.repo_dir(), req)}
    except Refused as exc:
        result = {"state": "failed", "message": str(exc)}
    except Exception as exc:  # noqa: BLE001 - um pedido ruim não derruba os outros
        result = {"state": "failed", "message": f"falha ao aplicar ({type(exc).__name__})"}
    finally:
        _inventory_safely()
        out = done / f.name
        out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        os.chmod(out, 0o664)
        working.unlink(missing_ok=True)


def run() -> int:
    state = sk.state_dir()
    inbox, done = state / "inbox", state / "done"
    for d in (inbox, done):
        d.mkdir(parents=True, exist_ok=True)
    with open(state / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = sorted(inbox.glob("*.json"))
        for f in pending:
            _apply(f, done)
        _inventory_safely()
        for old in done.glob("*.json"):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
    return len(pending)


if __name__ == "__main__":
    print(f"pedidos aplicados: {run()}")
