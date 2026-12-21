"""Sincronia dos repositórios do servidor com o GitHub (roda como melchior: chave SSH e, se houver, `gh`).

`python -m server.git_sync`: atende os pedidos de `<estado>/inbox` e reescreve `<estado>/status.json`.
Por repositório: commita o que está solto, traz a origem (rebase), envia. Em conflito o rebase é desfeito
(o checkout fica como estava, já commitado), o trabalho vai para a branch `sync/...` e abre-se um PR.
Nunca troca de branch, nunca força o envio e nunca toca repositório de outro dono.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from fnmatch import fnmatch
from pathlib import Path

from server import skills_core as sk
from server.collectors._util import redact
from server.skills_sync import SECRET

OWNERS = ("zee-dash-one", "hilderney")
MAX_FILE = 50_000_000
SECRET_NAMES = (".env", ".env.*", "*.pem", "*.p12", "*.pfx", "*.key", "id_rsa*", "id_ed25519*", "credentials*.json", "*.token")
SAFE_NAMES = (".env.example", ".env.sample", ".env.template", "*.pub")
DEPLOYS = ("devotio",)   # publica em produção sem workflow no repositório


class Skip(Exception):
    pass


def base_dir() -> Path:
    return Path(os.environ.get("COCKPIT_REPOS_BASE") or "/data/git/z-one")


def state_dir() -> Path:
    return Path(os.environ.get("COCKPIT_GIT_STATE") or "/opt/data/z-cockpit/git")


def git(repo: Path, *args: str, check: bool = True, timeout: int = 300) -> str:
    env = {"EMAIL": "z-cockpit@localhost", **os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=15"}
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True, timeout=timeout, env=env)
    stdout = r.stdout.decode("utf-8", "replace")
    stderr = r.stderr.decode("utf-8", "replace")
    if check and r.returncode:
        raise Skip(f"git {args[0]} falhou: {redact((stderr or stdout).strip())[-200:]}")
    return stdout.rstrip("\n") if not r.returncode else ""


def repos() -> list[Path]:
    base = base_dir()
    return sorted(d for d in base.iterdir() if (d / ".git").is_dir() and not d.is_symlink()) if base.is_dir() else []


def github_slug(url: str) -> str:
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def deploys_on_push(repo: Path) -> bool:
    flows = repo / ".github" / "workflows"
    return repo.name in DEPLOYS or (flows.is_dir() and any("deploy" in f.name for f in flows.iterdir()))


def dirty_files(repo: Path) -> list[str]:
    out = git(repo, "status", "--porcelain", "--untracked-files=all", check=False)
    return [line[3:].split(" -> ")[-1].strip('"') for line in out.splitlines() if line]


def upstream(repo: Path) -> str:
    return git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False)


def state(repo: Path, *, fetch: bool) -> dict:
    """O que a tela mostra: branch, arquivos soltos, commits a enviar e a trazer."""
    url = git(repo, "remote", "get-url", "origin", check=False)
    slug = github_slug(url)
    row = {"repo": repo.name, "branch": git(repo, "branch", "--show-current", check=False), "github": slug,
           "deploys": deploys_on_push(repo), "dirty": 0, "files": [], "ahead": 0, "behind": 0, "blocked": ""}
    files = dirty_files(repo)
    row["dirty"], row["files"] = len(files), files[:40]
    if not url:
        row["blocked"] = "sem repositório remoto"
    elif url.startswith(("git@", "ssh:", "https:")) and slug.split("/")[0] not in OWNERS:
        row["blocked"] = "o remoto é de outra pessoa"
    elif not row["branch"]:
        row["blocked"] = "HEAD solto (sem branch)"
    elif not upstream(repo):
        row["blocked"] = f"a branch {row['branch']} não tem origem"
    if not row["blocked"]:
        if fetch:
            git(repo, "fetch", "-q", "origin", check=False, timeout=90)
        counts = git(repo, "rev-list", "--left-right", "--count", "@{u}...HEAD", check=False).split()
        if len(counts) == 2:
            row["behind"], row["ahead"] = int(counts[0]), int(counts[1])
    return row


def _refuse_secrets(repo: Path, files: list[str], diff_range: list[str]) -> None:
    for f in files:
        name = Path(f).name
        if any(fnmatch(name, p) for p in SECRET_NAMES) and not any(fnmatch(name, p) for p in SAFE_NAMES):
            raise Skip(f"{f} parece guardar segredo; coloque no .gitignore ou commite à mão")
        path = repo / f
        if path.is_file() and not path.is_symlink() and path.stat().st_size > MAX_FILE:
            raise Skip(f"{f} passa de 50 MB")
    diff = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--text", "-U0", *diff_range, check=False)
    if any(SECRET.search(line) for line in diff.splitlines() if line.startswith("+")):
        raise Skip("há algo que parece chave ou senha nas alterações; nada foi enviado")


def _in_progress(repo: Path) -> bool:
    return any((repo / ".git" / n).exists() for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "index.lock"))


def _open_pr(repo: Path, slug: str, base: str, branch: str, files: list[str]) -> tuple[str, bool]:
    """(endereço, abriu de verdade). Sem `gh` autenticado devolve o link que abre o PR com um clique."""
    body = (f"A sincronia do servidor não conseguiu juntar as alterações locais de `{repo.name}` com `{base}`.\n\n"
            "Arquivos em conflito:\n" + "\n".join(f"- {f}" for f in files[:30]) +
            "\n\nResolva com merge (não use rebase nem squash), para o servidor conseguir avançar depois.")
    gh = os.environ.get("COCKPIT_GH") or "gh"
    for args in (["pr", "create", "-R", slug, "--head", branch, "--base", base, "--title", f"Sincronia do servidor: conflito em {repo.name}", "--body", body],
                 ["pr", "view", branch, "-R", slug, "--json", "url", "-q", ".url"]):
        try:
            r = subprocess.run([gh, *args], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            break
        url = next((w for w in r.stdout.split() if w.startswith("https://github.com/")), "")
        if not r.returncode and url:
            return url, True
    return f"https://github.com/{slug}/compare/{base}...{branch}?expand=1", False


def sync_repo(repo: Path, *, busy: set[str]) -> dict:
    result = {"repo": repo.name, "status": "ok", "message": "", "committed": 0, "sent": 0, "received": 0}
    try:
        row = state(repo, fetch=False)
        result["branch"] = row["branch"]
        if row["blocked"]:
            raise Skip(row["blocked"])
        if repo.name in busy:
            raise Skip("um agente está trabalhando neste projeto agora")
        if _in_progress(repo):
            raise Skip("há um merge, rebase ou outro git em andamento")
        files = dirty_files(repo)
        if files:
            git(repo, "add", "-A")
            try:
                _refuse_secrets(repo, files, ["--cached"])
            except Skip:
                git(repo, "reset", "-q", check=False)   # só desfaz o `add`; os arquivos ficam como estavam
                raise
            git(repo, "commit", "-qm", "chore: save server changes (cockpit sync)")
            result["committed"] = len(files)
        git(repo, "fetch", "-q", "origin", timeout=120)
        behind, ahead = (int(x) for x in git(repo, "rev-list", "--left-right", "--count", "@{u}...HEAD").split())
        if behind:
            before = git(repo, "rev-parse", "HEAD")
            args = ("rebase", "@{u}") if ahead else ("merge", "--ff-only", "@{u}")
            try:
                git(repo, *args)
            except Skip:
                if not ahead:
                    raise
                clash = git(repo, "diff", "--name-only", "--diff-filter=U", check=False).splitlines()
                git(repo, "rebase", "--abort", check=False)
                if git(repo, "rev-parse", "HEAD") != before:
                    raise Skip("o rebase não pôde ser desfeito; confira o repositório à mão") from None
                return _conflict(repo, row, result, clash)
            result["received"] = behind
        ahead = int(git(repo, "rev-list", "--count", "@{u}..HEAD"))
        if ahead:
            _refuse_secrets(repo, [], ["@{u}..HEAD"])
            git(repo, "push", "-q", "origin", f"HEAD:{upstream(repo).split('/', 1)[1]}")
            result["sent"] = ahead
        parts = [f"{result['committed']} arquivo(s) salvos" if result["committed"] else "",
                 f"{result['sent']} commit(s) enviados" if result["sent"] else "",
                 f"{result['received']} commit(s) trazidos" if result["received"] else ""]
        result["message"] = ", ".join(p for p in parts if p) or "já estava em dia"
    except Skip as exc:
        result.update(status="skipped", message=str(exc))
    except Exception as exc:  # noqa: BLE001 - um repositório com problema não para os outros
        result.update(status="skipped", message=f"falha ({type(exc).__name__})")
    return result


def _conflict(repo: Path, row: dict, result: dict, clash: list[str]) -> dict:
    base = upstream(repo).split("/", 1)[1]
    head = git(repo, "rev-parse", "--short", "HEAD")
    branch = f"sync/{socket.gethostname().split('.')[0]}-{head}"   # mesmo trabalho, mesma branch: clicar de novo não duplica
    _refuse_secrets(repo, [], ["@{u}...HEAD"])
    git(repo, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    url, opened = _open_pr(repo, row["github"], base, branch, clash) if row["github"] else ("", False)
    result.update(status="conflict", conflict={"branch": branch, "base": base, "url": url, "opened": opened, "files": clash[:30]},
                  message=("conflito: PR aberto" if opened else f"conflito: enviado para a branch {branch}; falta abrir o PR"))
    return result


# ---------------------------------------------------------------- estado e pedidos

def _write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.chmod(tmp, 0o664)
    os.replace(tmp, path)


def read_status() -> dict:
    try:
        return json.loads((state_dir() / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sampled_at": None, "repos": []}


def refresh(results: dict, *, fetch: bool = True) -> None:
    last = {r["repo"]: r.get("last") for r in read_status()["repos"]}
    rows = []
    for repo in repos():
        try:
            row = state(repo, fetch=fetch)
        except Exception as exc:  # noqa: BLE001
            row = {"repo": repo.name, "blocked": f"falha ao ler ({type(exc).__name__})", "branch": "", "dirty": 0, "files": [], "ahead": 0, "behind": 0}
        seen = results.get(repo.name) or last.get(repo.name)
        if seen and seen["status"] == "conflict" and repo.name not in results and not row["ahead"]:
            seen = None   # o PR foi resolvido: o que estava aqui já está na origem
        row["last"] = seen
        rows.append(row)
    _write(state_dir() / "status.json", {"sampled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repos": rows})


def run() -> int:
    base = state_dir()
    inbox, done = base / "inbox", base / "done"
    for d in (inbox, done):
        d.mkdir(parents=True, exist_ok=True)
    sk.state_dir().mkdir(parents=True, exist_ok=True)
    # o mesmo cadeado das skills: os dois escrevem no z-skills
    with open(sk.state_dir() / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        results: dict = {}
        answers: list = []
        for f in sorted(inbox.glob("*.json")):
            working = f.with_suffix(".processing")
            os.replace(f, working)   # sai da entrada antes de rodar: um pedido ruim não dispara o serviço em laço
            answer = {"state": "failed", "message": "o serviço parou no meio do pedido", "results": []}
            try:
                req = json.loads(working.read_text(encoding="utf-8"))
                wanted = [] if req.get("check") else [r for r in repos() if req.get("repo") in (None, r.name)]
                rows = [sync_repo(r, busy=set(req.get("busy") or [])) for r in wanted]
                results.update({r["repo"]: r for r in rows})
                answer = {"state": "done", "message": "", "results": rows}
            except Exception as exc:  # noqa: BLE001
                answer["message"] = f"falha ao sincronizar ({type(exc).__name__})"
            answers.append((f.name, working, answer))
        try:
            # com alguém esperando na tela não busca a origem de todos de novo; o relógio faz isso
            refresh(results, fetch=not answers)
        except Exception as exc:  # noqa: BLE001
            print(f"estado falhou: {type(exc).__name__}", file=sys.stderr)
        for name, working, answer in answers:   # a resposta só sai depois do estado novo
            _write(done / name, answer)
            working.unlink(missing_ok=True)
        for old in done.glob("*.json"):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
    return len(answers)


if __name__ == "__main__":
    print(f"pedidos atendidos: {run()}")
