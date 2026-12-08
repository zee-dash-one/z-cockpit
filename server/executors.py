"""Cadastro de agentes executáveis. O TIPO (fechado aqui) define o comando; a tela só escolhe nome, modelo,
esforço, ordem e liga/desliga. Modelo e esforço são validados e viram argumentos separados, nunca texto de shell."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Optional

MODEL_RE = re.compile(r"^[A-Za-z0-9@][A-Za-z0-9@._:/\-]{0,99}$")
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
RESERVED = ("hil", "runs", "overview", "servidor")
MAX_MODELS = 3   # só o OpenCode aceita lista: o primeiro e as reservas
_LMH = ("low", "medium", "high")
_FIVE = _LMH + ("xhigh", "max")

TYPES: dict[str, dict] = {
    "claude": {"label": "Claude", "efforts": _FIVE, "suggestions": ["opus", "sonnet", "haiku"]},
    "codex": {"label": "Codex", "efforts": _LMH + ("xhigh",), "suggestions": []},
    "gemini": {"label": "Gemini", "efforts": (), "suggestions": []},
    "opencode": {"label": "OpenCode", "efforts": _LMH,
                 "suggestions": ["opencode/deepseek-v4.1-flash-free", "opencode/hy4-flash-free",
                                 "9router/opencode_zserver01"]},
    "agy": {"label": "Antigravity", "efforts": _FIVE, "suggestions": []},
    "malice": {"label": "MALICE (Hermes)", "efforts": ("none", "minimal") + _FIVE + ("ultra",), "suggestions": []},
    "grok": {"label": "Grok Build", "efforts": _LMH + ("xhigh",),
             "suggestions": ["grok-4.7", "grok-4.6", "composer-2.5", "claude-opus-5-5"]},
}
BUILTIN = tuple(TYPES)   # um agente de fábrica por tipo, com o mesmo identificador


def get(conn: sqlite3.Connection, slug: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM executors WHERE slug = ?", (slug,)).fetchone()


def enabled(conn: sqlite3.Connection, slug: str) -> Optional[sqlite3.Row]:
    row = get(conn, slug)
    return row if row is not None and row["enabled"] else None


def listing(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM executors ORDER BY position, slug").fetchall()


def models_of(value: Optional[str]) -> list[str]:
    return [m.strip() for m in (value or "").split(",") if m.strip()]


def clean_model(kind: str, value: Optional[str]) -> Optional[str]:
    models = models_of(value)
    if not models:
        return None
    if len(models) > (MAX_MODELS if kind == "opencode" else 1):
        raise ValueError("informe um modelo só (o OpenCode aceita até 3, separados por vírgula)")
    if not all(MODEL_RE.match(m) for m in models):
        raise ValueError("modelo: use letras, números e . _ : / @ - (sem espaço, sem começar por -)")
    return ",".join(models)


def clean_effort(kind: str, value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    allowed = TYPES[kind]["efforts"]
    if value not in allowed:
        raise ValueError(f"esforço aceito por este tipo: {', '.join(allowed)}" if allowed
                         else "este tipo não tem esforço configurável")
    return value


def slugify(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40]
