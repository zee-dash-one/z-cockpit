"""Coletor do cofre (zvault): espelha metadados em `secrets`, nunca valor.

Fonte: operação `meta` do broker (socket UNIX), com o `consumer_token` lido de COCKPIT_ZVAULT_TOKEN_FILE a cada
execução. O broker devolve namespace, ambiente, chave, sensibilidade, datas e prazo de rotação; o valor não sai.

Estados (gravados em `collector_runs.detail.vault`):
- `not_configured`: sem COCKPIT_ZVAULT_TOKEN_FILE. Execução ok, cofre "não configurado" (nunca verde).
- `locked`: broker trancado. Execução ok (o coletor funcionou); o espelho fica como estava (última leitura)
  e o cofre aparece como aviso.
- `open`: leitura completa; o espelho é atualizado.
Broker ausente, socket inseguro, token inválido ou recusado: execução com falha (mensagem fixa, sem token).

Chave obrigatória: nome em `.env.example` do repositório do projeto (só o nome; o valor de exemplo nunca é lido
para o banco) que já está no cofre em pelo menos um ambiente do projeto. Ela passa a ser esperada em todo ambiente
em que o projeto tem alguma chave no cofre; faltar num deles = ausente. Nome do `.env.example` que não está em
ambiente nenhum do cofre não gera linha (pode ser só configuração).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from server import vault_client
from server.collectors import CollectResult, iso
from server.collectors._util import project_dir, read_inside
from server.config import zvault_socket, zvault_token_file

ENVS = ("dev", "homol", "prod")
SENSITIVITIES = ("secret", "config", "public")
NAMESPACE_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")
KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
ENV_EXAMPLE_LINE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{0,63})\s*=", re.MULTILINE)
ENV_EXAMPLE_MAX = 64 * 1024
MAX_REQUIRED = 200


def ref_of(namespace: str, env: str, key: str) -> str:
    return f"z-vault://{namespace}/{env}/{key}"


def required_keys(local_path: Optional[str]) -> set[str]:
    """Nomes de variável do `.env.example` (nunca o valor). Pasta inválida ou arquivo ausente: conjunto vazio."""
    root = project_dir(local_path or "")
    if root is None:
        return set()
    text = read_inside(root, root / ".env.example", ENV_EXAMPLE_MAX)
    if not text:
        return set()
    return set(ENV_EXAMPLE_LINE.findall(text)[:MAX_REQUIRED])


def _ts(v) -> Optional[str]:
    return v if isinstance(v, str) and TS_RE.fullmatch(v) else None


def clean_entry(e: dict) -> Optional[dict]:
    """Só os campos de metadado, validados. Qualquer outro campo vindo do broker é descartado."""
    ns, env, key = e.get("namespace"), e.get("env"), e.get("key")
    if not (isinstance(ns, str) and NAMESPACE_RE.fullmatch(ns)) or env not in ENVS:
        return None
    if not (isinstance(key, str) and KEY_RE.fullmatch(key)):
        return None
    sens = e.get("sensitivity") if e.get("sensitivity") in SENSITIVITIES else "secret"
    days = e.get("rotate_days")
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 3650:
        days = None
    changed = _ts(e.get("updated_at")) or _ts(e.get("rotated_at")) or _ts(e.get("created_at"))
    return {"namespace": ns, "env": env, "key": key, "sensitivity": sens, "rotate_days": days,
            "last_rotated_at": changed, "last_used_at": _ts(e.get("last_used_at"))}


def _upsert(conn, project_id: int, ns: str, env: str, key: str, *, present: int, required: int, now_iso: str,
            sensitivity: Optional[str] = None, rotate_days=None, last_rotated_at=None, last_used_at=None) -> None:
    if present:
        conn.execute(
            "INSERT INTO secrets (project_id, env, key, provider, ref, sensitivity, required, rotate_days,"
            " last_rotated_at, last_seen_at, last_used_at, present)"
            " VALUES (?, ?, ?, 'zvault', ?, ?, ?, ?, ?, ?, ?, 1)"
            " ON CONFLICT(project_id, env, key) DO UPDATE SET provider = 'zvault', ref = excluded.ref,"
            " sensitivity = excluded.sensitivity, required = excluded.required, rotate_days = excluded.rotate_days,"
            " last_rotated_at = excluded.last_rotated_at, last_seen_at = excluded.last_seen_at,"
            " last_used_at = excluded.last_used_at, present = 1, updated_at = datetime('now')",
            (project_id, env, key, ref_of(ns, env, key), sensitivity, required, rotate_days, last_rotated_at,
             now_iso, last_used_at))
    else:
        conn.execute(
            "INSERT INTO secrets (project_id, env, key, provider, ref, required, present)"
            " VALUES (?, ?, ?, 'zvault', ?, ?, 0)"
            " ON CONFLICT(project_id, env, key) DO UPDATE SET required = excluded.required, present = 0,"
            " updated_at = datetime('now')",
            (project_id, env, key, ref_of(ns, env, key), required))


def mirror(conn: sqlite3.Connection, entries: list[dict], now: datetime) -> dict:
    """Atualiza `secrets` a partir da listagem completa do cofre. Devolve contagens para o detalhe."""
    now_iso = iso(now)
    by_ns: dict[str, list[dict]] = {}
    for e in entries:
        by_ns.setdefault(e["namespace"], []).append(e)
    projects = conn.execute(
        "SELECT p.id, p.slug, a.local_path FROM projects p LEFT JOIN project_access a ON a.project_id = p.id "
        "ORDER BY p.id").fetchall()
    seen_ns, counts = set(), {"present": 0, "missing_required": 0, "removed": 0, "skipped_projects": 0}
    for p in projects:
        slug = p["slug"]
        if not NAMESPACE_RE.fullmatch(slug):
            counts["skipped_projects"] += 1       # slug com . ou _ não é namespace válido no zvault
            continue
        seen_ns.add(slug)
        ents = by_ns.get(slug, [])
        envs = {e["env"] for e in ents}
        # Obrigatória = nome do .env.example que já está no cofre em algum ambiente do projeto. "Ausente" quer
        # dizer "existe em um ambiente e falta em outro": o cockpit não distingue config de segredo pelo nome.
        req = (required_keys(p["local_path"]) & {e["key"] for e in ents}) if ents else set()
        keep: set[tuple[str, str]] = set()
        for e in ents:
            _upsert(conn, p["id"], slug, e["env"], e["key"], present=1, required=int(e["key"] in req), now_iso=now_iso,
                    sensitivity=e["sensitivity"], rotate_days=e["rotate_days"],
                    last_rotated_at=e["last_rotated_at"], last_used_at=e["last_used_at"])
            keep.add((e["env"], e["key"]))
            counts["present"] += 1
        for env in envs:
            for key in sorted(req):
                if (env, key) not in keep:
                    _upsert(conn, p["id"], slug, env, key, present=0, required=1, now_iso=now_iso)
                    keep.add((env, key))
                    counts["missing_required"] += 1
        for row in conn.execute("SELECT id, env, key FROM secrets WHERE project_id = ? AND provider = 'zvault'",
                                (p["id"],)).fetchall():
            if (row["env"], row["key"]) not in keep:
                counts["removed"] += conn.execute(
                    "UPDATE secrets SET present = 0, required = 0, updated_at = datetime('now') "
                    "WHERE id = ? AND (present IS NOT 0 OR required != 0)", (row["id"],)).rowcount
    counts["orphan_namespaces"] = len(set(by_ns) - seen_ns)
    conn.commit()
    return counts


def _motivo(exc: Exception) -> str:
    """Código fixo do erro (para o alerta "broker fora do ar"; nunca o texto da exceção)."""
    if isinstance(exc, vault_client.VaultUnavailable):
        return "broker_fora"
    if isinstance(exc, vault_client.VaultUnsafe):
        return "socket_inseguro"
    if isinstance(exc, vault_client.VaultTokenError):
        return "token"
    if isinstance(exc, vault_client.VaultForbidden):
        return "recusado"
    return "outro"


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    token_path = sources["vault_token_file"] if "vault_token_file" in sources else zvault_token_file()
    sock = sources["vault_socket"] if "vault_socket" in sources else zvault_socket()
    if not token_path:
        return CollectResult(detail={"vault": "not_configured"})
    try:
        token = vault_client.read_token(token_path)
    except vault_client.VaultClientError as exc:
        return CollectResult(status="failed", error=str(exc), detail={"vault": "error", "motivo": _motivo(exc)})
    try:
        raw = vault_client.meta(sock, token)
    except vault_client.VaultLocked:
        n = conn.execute("SELECT COUNT(*) FROM secrets WHERE provider = 'zvault'").fetchone()[0]
        return CollectResult(items=0, detail={"vault": "locked", "mirrored": n})
    except vault_client.VaultClientError as exc:
        return CollectResult(status="failed", error=str(exc), detail={"vault": "error", "motivo": _motivo(exc)})
    finally:
        del token
    entries, bad = [], 0
    for e in raw:
        c = clean_entry(e)
        if c is None:
            bad += 1
        else:
            entries.append(c)
    counts = mirror(conn, entries, now)
    res = CollectResult(items=len(entries), detail={"vault": "open", "entries": len(entries), **counts})
    if bad:
        res.warnings.append(f"{bad} entrada(s) do cofre com formato inválido ignorada(s)")
    return res
