"""Expressão cron de 5 campos (minuto hora dia mês dia-da-semana), validação estrita e próximo disparo.

Aceita só dígitos ASCII, `*`, `,`, `-` e `/`. Sem nomes (MON, JAN), sem macros (@daily), sem segundos.
Dia do mês e dia da semana restritos ao mesmo tempo seguem a regra do cron: vale um OU o outro.
Expressão que nunca dispara (ex.: 31 de fevereiro) é recusada. O cálculo é feito no fuso da rotina.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

MAX_LEN = 100
MAX_ITEMS = 60          # itens de lista por campo
SEARCH_DAYS = 366 * 8   # janela de busca do próximo disparo (cobre 29/02)

_FIELD_RE = re.compile(r"^[0-9*,/\-]{1,40}$")
_PART_RE = re.compile(r"^(\*|[0-9]{1,2}|[0-9]{1,2}-[0-9]{1,2})(/[0-9]{1,2})?$")
_BOUNDS = [("minuto", 0, 59), ("hora", 0, 23), ("dia do mês", 1, 31), ("mês", 1, 12), ("dia da semana", 0, 7)]


class CronError(ValueError):
    """Expressão recusada; a mensagem é em português e segura para mostrar."""


@dataclass(frozen=True)
class CronSpec:
    minutes: frozenset
    hours: frozenset
    days: frozenset
    months: frozenset
    weekdays: frozenset          # 0 = domingo
    dom_any: bool                # campo começa com *
    dow_any: bool
    text: str


def _field(raw: str, name: str, lo: int, hi: int) -> tuple[frozenset, bool]:
    if not _FIELD_RE.match(raw):
        raise CronError(f"{name}: caracteres não permitidos")
    parts = raw.split(",")
    if len(parts) > MAX_ITEMS:
        raise CronError(f"{name}: lista grande demais")
    values: set[int] = set()
    for part in parts:
        m = _PART_RE.match(part)
        if not m:
            raise CronError(f"{name}: item inválido {part[:20]!r}")
        base, step = m.group(1), m.group(2)
        if base == "*":
            a, b = lo, hi
        elif "-" in base:
            a, b = (int(x) for x in base.split("-"))
            if a > b:
                raise CronError(f"{name}: intervalo invertido {base}")
        else:
            a = b = int(base)
            if step:
                b = hi
        if a < lo or b > hi:
            raise CronError(f"{name}: fora de {lo}-{hi}")
        n = int(step[1:]) if step else 1
        if n < 1:
            raise CronError(f"{name}: passo precisa ser pelo menos 1")
        values.update(range(a, b + 1, n))
    return frozenset(values), raw.startswith("*")


def parse(expr: object) -> CronSpec:
    if not isinstance(expr, str):
        raise CronError("a expressão precisa ser um texto")
    if len(expr) > MAX_LEN:
        raise CronError(f"expressão grande demais (máximo {MAX_LEN} caracteres)")
    if any(c not in " 0123456789*,/-" for c in expr):
        raise CronError("expressão com caracteres não permitidos (use só dígitos, espaço e * , - /)")
    fields = expr.split()
    if len(fields) != 5:
        raise CronError("a expressão precisa de 5 campos: minuto hora dia mês dia-da-semana")
    parsed = [_field(f, name, lo, hi) for f, (name, lo, hi) in zip(fields, _BOUNDS)]
    weekdays = frozenset(0 if d == 7 else d for d in parsed[4][0])
    spec = CronSpec(parsed[0][0], parsed[1][0], parsed[2][0], parsed[3][0], weekdays,
                    dom_any=fields[2].startswith("*"), dow_any=fields[4].startswith("*"),
                    text=" ".join(fields))
    probe = next_after(spec, datetime(2026, 1, 1, tzinfo=timezone.utc), "UTC")
    if probe is None:
        raise CronError("a expressão nunca dispara")
    return spec


def validate(expr: object) -> str:
    """Expressão normalizada (espaços simples) ou CronError."""
    return parse(expr).text


def check_timezone(name: object) -> str:
    if not isinstance(name, str) or not name or len(name) > 64 or name not in _zones():
        raise CronError("fuso horário desconhecido (use um nome IANA, ex.: America/Sao_Paulo)")
    return name


_ZONES: Optional[frozenset] = None


def _zones() -> frozenset:
    global _ZONES
    if _ZONES is None:
        _ZONES = frozenset(available_timezones()) | {"UTC"}
    return _ZONES


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(check_timezone(name))
    except (ZoneInfoNotFoundError, ValueError):
        raise CronError("fuso horário desconhecido") from None


def _day_ok(spec: CronSpec, d: date) -> bool:
    if d.month not in spec.months:
        return False
    dom = d.day in spec.days
    dow = (d.isoweekday() % 7) in spec.weekdays
    if spec.dom_any or spec.dow_any:        # regra do cron (vixie): campo começando com * não restringe sozinho
        return dom and dow
    return dom or dow


def next_after(spec: CronSpec, after: datetime, tz: str) -> Optional[datetime]:
    """Primeiro instante (UTC) estritamente depois de `after` que casa com a expressão no fuso `tz`."""
    z = ZoneInfo(tz) if tz == "UTC" else zone(tz)
    local = after.astimezone(z).replace(second=0, microsecond=0, tzinfo=None) + timedelta(minutes=1)
    hours = sorted(spec.hours)
    minutes = sorted(spec.minutes)
    day = local.date()
    for i in range(SEARCH_DAYS):
        d = day + timedelta(days=i)
        if not _day_ok(spec, d):
            continue
        for h in hours:
            for m in minutes:
                cand = datetime.combine(d, time(h, m))
                if cand < local:
                    continue
                out = cand.replace(tzinfo=z).astimezone(timezone.utc)
                if out > after:
                    return out
    return None
