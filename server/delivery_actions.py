"""Ações propostas ao fim de uma execução de agente no z-cockpit.

A proposta é derivada pelo servidor dos commits e arquivos que a execução deixou no repositório
(nunca do texto do relatório). Ações e destinos são fixos:

- `publish_front`: muda só `web/` -> publica o front do commit aprovado (job `deploy` no alvo
  `z-cockpit-front`, que precisa declarar `revision: true` na allowlist do servidor).
- `install_cockpit`: muda backend e a cópia instalada não corresponde ao commit -> instala o commit e
  reinicia `z-cockpit.service` (job `deploy` no alvo `z-cockpit` com `revision: true`).
- `restart_cockpit`: muda backend e a cópia instalada já corresponde ao commit -> só reinicia a unidade
  já instalada (job `restart_service` no alvo `z-cockpit`).

Sem commit ou sem arquivo relevante, nenhuma ação é proposta. A UI só exibe o que está em `report.actions`.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Callable, Optional

from server import jobs_core as jc

PROJECT = "z-cockpit"
FRONT_TARGET = "z-cockpit-front"
BACKEND_TARGET = "z-cockpit"
RESTART_TARGET = "z-cockpit"
STATIC_PREFIXES = ("web/",)
BACKEND_PREFIXES = ("server/", "zk/", "db/", "requirements.txt")
APP_PREFIXES = ("server/", "zk/", "db/", "requirements.txt")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")

FIXED = {
    "publish_front": ("deploy", FRONT_TARGET),
    "install_cockpit": ("deploy", BACKEND_TARGET),
    "restart_cockpit": ("restart_service", RESTART_TARGET),
}
ACTION_KEYS = {"id", "label", "kind", "target", "commit", "commit_short", "effect", "steps", "available", "reason", "job_id"}


def app_dir() -> str:
    return (os.environ.get("COCKPIT_APP_DIR") or "").strip() or "/opt/z-cockpit/app"


def classify(files: list[str]) -> dict:
    """Separa os caminhos tocados em front estático, backend e o resto (docs, testes)."""
    static = [f for f in files if any(f.startswith(p) for p in STATIC_PREFIXES)]
    backend = [f for f in files if any(f.startswith(p) for p in BACKEND_PREFIXES)]
    return {"static": static, "backend": backend}


def installed_matches(cwd: str, commit: str, files: list[str], directory: Optional[str] = None,
                      run: Callable = subprocess.run) -> bool:
    """True quando todos os arquivos de app tocados no commit são idênticos aos da cópia instalada.

    Sem arquivos de app no commit (ex.: só `deploy/`) não dá para afirmar que a unidade já tem a mudança:
    exige instalação. Qualquer diferença, arquivo ausente ou erro do git conta como não instalado.
    """
    app_files = [f for f in files if any(f.startswith(p) for p in APP_PREFIXES)]
    if not app_files:
        return False
    base = directory or app_dir()
    for path in app_files:
        if ".." in path.split("/") or path.startswith("/"):
            return False
        r = run(["git", "-C", cwd, "show", f"{commit}:{path}"], capture_output=True)
        if getattr(r, "returncode", 1) != 0:
            return False
        data = r.stdout if isinstance(r.stdout, bytes) else str(r.stdout).encode("utf-8")
        try:
            with open(os.path.join(base, path), "rb") as fh:
                if fh.read() != data:
                    return False
        except OSError:
            return False
    return True


def availability(action) -> tuple[bool, Optional[str]]:
    """Se o destino fixo da ação está na allowlist atual do servidor (com revisão, quando é deploy)."""
    if not isinstance(action, dict):
        return False, "ação inválida"
    if set(action) - ACTION_KEYS:
        return False, "ação com campo não permitido"
    spec = FIXED.get(action.get("id"))
    if spec is None:
        return False, "ação desconhecida"
    kind, target = spec
    if action.get("kind") != kind or action.get("target") != target:
        return False, "ação fora da definição fixa do servidor"
    targets = jc.load_targets()
    if kind == "restart_service":
        if target in targets["restart_service"]:
            return True, None
        return False, "alvo fora da allowlist do servidor"
    if target not in targets["deploy"]:
        return False, "alvo fora da allowlist do servidor"
    if not jc.deploy_accepts_revision(target):
        return False, "alvo de deploy não aceita revisão explícita"
    return True, None


def action_payload(action) -> tuple[Optional[dict], Optional[str]]:
    """Valida a forma da ação guardada no relatório e devolve {kind, payload} fixos, ou (None, motivo)."""
    if not isinstance(action, dict):
        return None, "ação inválida"
    if set(action) - ACTION_KEYS:
        return None, "ação com campo não permitido"
    spec = FIXED.get(action.get("id"))
    if spec is None:
        return None, "ação desconhecida"
    kind, target = spec
    if action.get("kind") != kind or action.get("target") != target:
        return None, "ação fora da definição fixa do servidor"
    if kind == "restart_service":
        return {"kind": kind, "payload": {"target": target}}, None
    commit = action.get("commit")
    if not isinstance(commit, str) or not COMMIT_RE.match(commit):
        return None, "commit inválido"
    return {"kind": kind, "payload": {"target": target, "commit": commit}}, None


def _deploy_revision_ok(target: str, targets: dict) -> bool:
    """Lê `revision` da allowlist passada (forma objeto) ou, quando ela já veio normalizada em scripts, do arquivo."""
    entry = targets.get("deploy", {}).get(target)
    if isinstance(entry, dict):
        return entry.get("revision") is True
    return jc.deploy_accepts_revision(target)


def _deploy_action(action_id: str, label: str, target: str, commit: str, effect: str, steps: list[str],
                   targets: dict) -> dict:
    in_allowlist = target in targets.get("deploy", {})
    rev_ok = in_allowlist and _deploy_revision_ok(target, targets)
    if not in_allowlist:
        reason = "alvo fora da allowlist do servidor"
    elif not rev_ok:
        reason = "alvo de deploy não aceita revisão explícita"
    else:
        reason = None
    return {
        "id": action_id, "label": label, "kind": "deploy", "target": target, "commit": commit,
        "commit_short": commit[:7], "effect": effect, "steps": steps,
        "available": rev_ok, "reason": reason, "job_id": None,
    }


def propose(project: Optional[str], git: Optional[dict], targets: Optional[dict] = None,
            app_directory: Optional[str] = None, cwd: Optional[str] = None,
            run: Callable = subprocess.run) -> list[dict]:
    """Ações propostas para a execução, a partir do git conferido pelo servidor."""
    if project != PROJECT or not isinstance(git, dict):
        return []
    commits = git.get("commits") or []
    head = git.get("head")
    if not commits or not isinstance(head, str) or not COMMIT_RE.match(head):
        return []
    files = [f for f in (git.get("files") or []) if isinstance(f, str)]
    if not files:
        return []
    targets = targets if targets is not None else jc.load_targets()
    parts = classify(files)
    short = head[:7]
    actions: list[dict] = []
    if parts["static"]:
        actions.append(_deploy_action(
            "publish_front", "Publicar front", FRONT_TARGET, head,
            f"Publicar o front do commit {short} em /opt/data/z-cockpit/www (/cockpit/app/) sem reiniciar a API.",
            [f"Publicar os arquivos versionados de web/ no commit {short} em www"], targets))
    if parts["backend"]:
        installed = bool(cwd) and installed_matches(cwd, head, parts["backend"], directory=app_directory, run=run)
        if installed:
            ok = RESTART_TARGET in targets.get("restart_service", {})
            actions.append({
                "id": "restart_cockpit", "label": "Reiniciar Cockpit", "kind": "restart_service",
                "target": RESTART_TARGET, "commit": head, "commit_short": short,
                "effect": f"Reinicia z-cockpit.service (unidade já instalada) para carregar o commit {short}.",
                "steps": ["Reiniciar a unidade z-cockpit.service"], "available": ok,
                "reason": None if ok else "alvo fora da allowlist do servidor", "job_id": None,
            })
        else:
            actions.append(_deploy_action(
                "install_cockpit", "Instalar código e reiniciar", BACKEND_TARGET, head,
                f"Instala o commit {short} em /opt/z-cockpit/app e reinicia z-cockpit.service (instalação e reinício).",
                [f"Instalar o código versionado do commit {short} em /opt/z-cockpit/app",
                 "Reiniciar a unidade z-cockpit.service"], targets))
    return actions
