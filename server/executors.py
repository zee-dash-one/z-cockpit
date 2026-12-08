"""Cadastro de agentes executáveis. O TIPO (fechado aqui) define o comando; a tela só escolhe nome, modelo,
esforço, ordem e liga/desliga. Modelo e esforço são validados e viram argumentos separados, nunca texto de shell."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from typing import Any, Optional

TIER_KEYS = ("junior", "padrao", "senior")
LEGACY_TIERS = {"light": "junior", "heavy": "senior"}
ACCEPTED_TIERS = TIER_KEYS + tuple(LEGACY_TIERS)

MODEL_RE = re.compile(r"^[A-Za-z0-9@][A-Za-z0-9@._:/\-]{0,99}$")
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
RESERVED = ("hil", "runs", "overview", "servidor")
MAX_MODELS = 3   # só o OpenCode aceita lista: o primeiro e as reservas
_LMH = ("low", "medium", "high")
_FIVE = _LMH + ("xhigh", "max")

# FONTE ÚNICA da lista de agentes (.docs/fonte-unica.md): jobs, rotinas, alertas e telas leem daqui, nada repete a lista.
#   on_request: só roda quando o Hil pede (fora de rotina e de permissão automática)
#   direct:     model/effort viram argumentos do próprio programa (sem o gate de cota do wrapper)
#   provider:   quem fornece o modelo (rótulo das telas de cota)
#   ask_first:  vem primeiro na lista de "Pedir a um agente" (o mais barato; o padrão do pedido)
#   quota_prefixes: linhas da tabela `quotas` que pertencem ao agente mas não começam por `<slug>:` (a MALICE usa as
#               contas OpenRouter do 9router: `openrouter-<conta>:requests`)
TYPES: dict[str, dict] = {
    "claude": {"label": "Claude", "efforts": _FIVE, "suggestions": ["opus", "sonnet", "haiku"],
               "on_request": False, "direct": True, "provider": "Anthropic"},
    "codex": {"label": "Codex", "efforts": _LMH + ("xhigh",), "suggestions": [],
              "on_request": False, "direct": True, "provider": "OpenAI"},
    "gemini": {"label": "Gemini", "efforts": (), "suggestions": [],
               "on_request": False, "direct": True, "provider": "Google"},
    "opencode": {"label": "OpenCode", "efforts": _LMH,
                 "suggestions": ["opencode/deepseek-v4.1-flash-free", "opencode/hy4-flash-free",
                                 "9router/opencode_zserver01"],
                 "on_request": False, "direct": False, "provider": "OpenCode", "ask_first": True},
    "agy": {"label": "Antigravity", "efforts": _FIVE,
            "suggestions": ["gemini-4-hydrogen-low", "gemini-4-neon-medium", "gemini-4-neon-high",
                            "claude-sonnet-5-5-medium", "claude-opus-5-5-high"],
            "tier_defaults": {
                "junior": {"model": "gemini-4-hydrogen-low", "effort": "low"},
                "padrao": {"model": "gemini-4-neon-medium", "effort": "medium"},
                "senior": {"model": "gemini-4-neon-high", "effort": "high"},
            },
            "on_request": False, "direct": True, "provider": "Google Antigravity"},
    "malice": {"label": "MALICE (Hermes)", "efforts": ("none", "minimal") + _FIVE + ("ultra",), "suggestions": [],
               "tier_defaults": {
                   "junior": {"effort": "low"},
                   "padrao": {"effort": "medium"},
                   "senior": {"effort": "high"},
               },
               "on_request": True, "direct": False, "provider": "Hermes", "quota_prefixes": ("openrouter-",)},
    "grok": {"label": "Grok Build", "efforts": _LMH + ("xhigh",),
             "suggestions": ["grok-4.7", "grok-4.6", "composer-2.5", "claude-opus-5-5"],
             "on_request": True, "direct": False, "provider": "Grok Build (Cursor)"},
}
for _t in TYPES.values():
    _t.setdefault("quota_prefixes", ())
    _t.setdefault("ask_first", False)
    _t.setdefault("tier_defaults", {})
AUTO_AGENTS = tuple(k for k, v in TYPES.items() if not v["on_request"])      # podem rodar sozinhos
ON_REQUEST_AGENTS = tuple(k for k, v in TYPES.items() if v["on_request"])    # só a pedido do Hil
DIRECT_AGENTS = tuple(k for k, v in TYPES.items() if v["direct"])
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


def normalize_tier(tier: Optional[str]) -> str:
    """Canonical tier key (junior | padrao | senior); maps legacy light/heavy."""
    if not tier:
        return "padrao"
    return LEGACY_TIERS.get(tier, tier)


def clean_tiers(kind: str, value: Optional[dict[str, Any]]) -> Optional[str]:
    """Validate optional per-tier {model, effort} overrides and return compact JSON or None."""
    if not value:
        return None
    if not isinstance(value, dict):
        raise ValueError("níveis: informe um objeto com chaves junior, padrao ou senior")
    out: dict[str, dict[str, Optional[str]]] = {}
    for k, entry in value.items():
        if k not in TIER_KEYS:
            raise ValueError(f"nível desconhecido: {k} (use {', '.join(TIER_KEYS)})")
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"nível {k}: informe model e/ou effort")
        extra = set(entry) - {"model", "effort"}
        if extra:
            raise ValueError(f"nível {k}: campos não aceitos ({', '.join(sorted(extra))})")
        model = clean_model(kind, entry.get("model"))
        effort = clean_effort(kind, entry.get("effort"))
        if model is not None or effort is not None:
            out[k] = {"model": model, "effort": effort}
    return json.dumps(out, ensure_ascii=False) if out else None


def tiers_of(row: sqlite3.Row) -> dict[str, dict[str, Optional[str]]]:
    """Effective {junior, padrao, senior} config merging type defaults, base model/effort, and saved overrides."""
    kind = row["type"]
    defaults = TYPES.get(kind, {}).get("tier_defaults", {})
    raw = row["tiers_json"] if "tiers_json" in row.keys() else None
    saved: dict = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                saved = parsed
        except (TypeError, ValueError):
            saved = {}
    out: dict[str, dict[str, Optional[str]]] = {}
    for k in TIER_KEYS:
        d = defaults.get(k, {})
        s = saved.get(k) if isinstance(saved.get(k), dict) else {}
        model = s["model"] if "model" in s and s["model"] is not None else d.get("model")
        effort = s["effort"] if "effort" in s and s["effort"] is not None else d.get("effort")
        if k == "padrao":
            if model is None:
                model = row["model"]
            if effort is None:
                effort = row["effort"]
        out[k] = {"model": model, "effort": effort}
    return out


def resolve_tier(row: sqlite3.Row, tier: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve effective (model, effort) for an executor and tier, falling back to base model/effort."""
    norm = normalize_tier(tier)
    cfg = tiers_of(row).get(norm, {})
    model = cfg.get("model") if cfg.get("model") is not None else row["model"]
    effort = cfg.get("effort") if cfg.get("effort") is not None else row["effort"]
    return model, effort


def slugify(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40]
