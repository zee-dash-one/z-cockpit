"""Régua única de faixas dos sinais (aviso e perigo), definida pelo usuário.

Nenhuma faixa vive fixa no código de derivação: `derive.py` e `api_infra.py` leem a régua efetiva daqui.
Os padrões de fábrica abaixo valem só até o humano (o Hil) mudar algo na tela de configuração.

Persistência: `ui_settings`, chave `signal_thresholds`, guardando só o que difere do padrão (merge na leitura).
Valor salvo corrompido ou inválido gera aviso no log e cai no padrão de fábrica; nunca derruba a leitura.

Regra das bordas (documentada em .docs/visoes.md):
- crescente (cota, commit, backup, banco, rotação): valor < aviso é verde; aviso <= valor <= perigo é amarelo;
  valor > perigo é vermelho;
- invertido (certificado, dias que faltam): valor > aviso é verde; perigo <= valor <= aviso é amarelo;
  valor < perigo é vermelho;
- rede: latência da última medição boa pela régua crescente (ms); falhas seguidas como o uptime;
  `stale_after_s` é a idade a partir da qual a medição vira "desatualizada" (nunca verde);
- uptime (falhas seguidas): falhas >= aviso é amarelo; falhas >= perigo é vermelho;
- deploy: mais de `warn_days_without` dias sem deploy é amarelo (o vermelho é "último deploy falhou");
- disco (uso em %, crescente): base do alerta "disco enchendo" (aviso no amarelo, crítico no vermelho).

A cota (`quota`) e o disco (`disk`) também são a régua dos alertas (server/alert_detectors.py): não há faixa
duplicada em outro lugar.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Annotated, Any, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

log = logging.getLogger("z-cockpit.thresholds")

KEY = "signal_thresholds"

Pct = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=1000)]
Days = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=3650)]
Fails = Annotated[int, Field(strict=True, ge=1, le=100)]
Mb = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=10_000_000)]
FreePct = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=100)]
Ms = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=1, le=60_000)]
Mbps = Annotated[float, Field(strict=True, allow_inf_nan=False, gt=0, le=100_000)]
Seconds = Annotated[int, Field(strict=True, ge=120, le=86_400)]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    enabled: bool = True
    # A unidade é fixa por sinal. Aceita-se só para recusar quem tenta trocá-la.
    unit: Optional[str] = Field(default=None, exclude=True)

    def _check_unit(self, expected: str) -> None:
        if self.unit is not None and self.unit != expected:
            raise ValueError(f"a unidade deste sinal é fixa ({expected}); recebido {self.unit!r}")


def _asc(m, warn: str, danger: str, unit: str) -> None:
    m._check_unit(unit)
    if getattr(m, warn) >= getattr(m, danger):
        raise ValueError(f"{warn} ({getattr(m, warn):g}) precisa ser menor que {danger} ({getattr(m, danger):g})")


class Quota(_Base):
    warn_pct: Pct = 70
    danger_pct: Pct = 90

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_pct", "danger_pct", "%")
        return self


class Commit(_Base):
    warn_days: Days = 7
    danger_days: Days = 14

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_days", "danger_days", "dias")
        return self


class Backup(_Base):
    warn_days: Days = 3
    danger_days: Days = 7

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_days", "danger_days", "dias")
        return self


class Cert(_Base):
    warn_days_left: Days = 14
    danger_days_left: Days = 7

    @model_validator(mode="after")
    def _v(self):
        self._check_unit("dias")
        if self.warn_days_left <= self.danger_days_left:
            raise ValueError(f"no certificado, menos dias é pior: warn_days_left ({self.warn_days_left:g}) "
                             f"precisa ser maior que danger_days_left ({self.danger_days_left:g})")
        return self


class Uptime(_Base):
    warn_failures: Fails = 1
    danger_failures: Fails = 3

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_failures", "danger_failures", "falhas")
        return self


class Deploy(_Base):
    warn_days_without: Days = 7

    @model_validator(mode="after")
    def _v(self):
        self._check_unit("dias")
        return self


class Database(_Base):
    warn_budget_pct: Pct = 80
    danger_budget_pct: Pct = 100
    wal_warn_mb: Mb = 64                  # WAL acima disso: amarelo (checkpoint atrasado)
    freelist_warn_pct: FreePct = 25       # páginas livres / total acima disso: amarelo
    quick_check_small_days: Days = 7      # janela do quick_check até quick_check_large_mb
    quick_check_large_days: Days = 30     # janela do quick_check acima de quick_check_large_mb
    quick_check_large_mb: Mb = 200
    skip_check_above_mb: Mb = 2048        # acima disso o quick_check nunca roda ("não verificado")

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_budget_pct", "danger_budget_pct", "%")
        if self.quick_check_large_mb >= self.skip_check_above_mb:
            raise ValueError(f"quick_check_large_mb ({self.quick_check_large_mb:g}) precisa ser menor que "
                             f"skip_check_above_mb ({self.skip_check_above_mb:g})")
        if self.quick_check_small_days < 1 or self.quick_check_large_days < 1:
            raise ValueError("as janelas do quick_check precisam ser de pelo menos 1 dia")
        return self


class Network(_Base):
    """Rede (sondas de saída e Tailscale). Falha única não pisca: histerese por falhas seguidas, como o uptime."""

    latency_warn_ms: Ms = 300             # latência da última medição boa: amarelo a partir daqui
    latency_danger_ms: Ms = 2500          # vermelho acima disso (a sonda desiste em 3 s: acima de 3000 nunca dispara)
    warn_failures: Fails = 1              # falhas seguidas de uma sonda: amarelo
    danger_failures: Fails = 3            # falhas seguidas: vermelho
    stale_after_s: Seconds = 300          # medição mais velha que isso é "desatualizada" (coleta a cada 60 s)

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "latency_warn_ms", "latency_danger_ms", "ms")
        _asc(self, "warn_failures", "danger_failures", "falhas")
        if self.latency_danger_ms > 3000:
            raise ValueError(f"latency_danger_ms ({self.latency_danger_ms:g}) acima de 3000 nunca dispara: "
                             "a sonda desiste em 3 s")
        return self


class Traffic(_Base):
    """Tráfego de saída da interface física, em megabits por segundo. Ausente (None) = sem faixa, sem alerta."""

    out_warn_mbps: Optional[Mbps] = None
    out_danger_mbps: Optional[Mbps] = None

    @model_validator(mode="after")
    def _v(self):
        self._check_unit("Mbps")
        if self.out_warn_mbps is not None and self.out_danger_mbps is not None:
            _asc(self, "out_warn_mbps", "out_danger_mbps", "Mbps")
        return self


class Disk(_Base):
    """Uso de cada disco do retrato do host (coletor infra), em % ocupado."""

    warn_pct: FreePct = 80
    danger_pct: FreePct = 90

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_pct", "danger_pct", "%")
        return self


class SecretsRotation(_Base):
    warn_pct: Pct = 80
    danger_pct: Pct = 100

    @model_validator(mode="after")
    def _v(self):
        _asc(self, "warn_pct", "danger_pct", "%")
        return self


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    quota: Quota = Field(default_factory=Quota)
    commit: Commit = Field(default_factory=Commit)
    backup: Backup = Field(default_factory=Backup)
    cert: Cert = Field(default_factory=Cert)
    uptime: Uptime = Field(default_factory=Uptime)
    deploy: Deploy = Field(default_factory=Deploy)
    database: Database = Field(default_factory=Database)
    network: Network = Field(default_factory=Network)
    traffic: Traffic = Field(default_factory=Traffic)
    secrets_rotation: SecretsRotation = Field(default_factory=SecretsRotation)
    disk: Disk = Field(default_factory=Disk)


# Unidade de cada campo (fixa). `enabled` não tem unidade.
UNITS: dict[str, dict[str, str]] = {
    "quota": {"warn_pct": "%", "danger_pct": "%"},
    "commit": {"warn_days": "dias", "danger_days": "dias"},
    "backup": {"warn_days": "dias", "danger_days": "dias"},
    "cert": {"warn_days_left": "dias", "danger_days_left": "dias"},
    "uptime": {"warn_failures": "falhas", "danger_failures": "falhas"},
    "deploy": {"warn_days_without": "dias"},
    "database": {"warn_budget_pct": "%", "danger_budget_pct": "%", "wal_warn_mb": "MB", "freelist_warn_pct": "%",
                 "quick_check_small_days": "dias", "quick_check_large_days": "dias", "quick_check_large_mb": "MB",
                 "skip_check_above_mb": "MB"},
    "network": {"latency_warn_ms": "ms", "latency_danger_ms": "ms", "warn_failures": "falhas",
                "danger_failures": "falhas", "stale_after_s": "s"},
    "traffic": {"out_warn_mbps": "Mbps", "out_danger_mbps": "Mbps"},
    "secrets_rotation": {"warn_pct": "%", "danger_pct": "%"},
    "disk": {"warn_pct": "%", "danger_pct": "%"},
}


def defaults() -> dict:
    return Thresholds().model_dump()


def _merge(base: dict, patch: dict) -> dict:
    out = {k: dict(v) for k, v in base.items()}
    for sig_name, fields in patch.items():
        if isinstance(fields, dict) and isinstance(out.get(sig_name), dict):
            out[sig_name].update(fields)
        else:
            out[sig_name] = fields          # inválido de propósito: a validação recusa
    return out


# ---------------------------------------------------------------- mensagens de erro

_MSG = {
    "float_type": "precisa ser um número",
    "int_type": "precisa ser um número inteiro",
    "bool_type": "precisa ser verdadeiro ou falso",
    "string_type": "precisa ser um texto",
    "model_type": "precisa ser um objeto com os campos do sinal",
    "dict_type": "precisa ser um objeto",
    "finite_number": "precisa ser um número finito",
    "extra_forbidden": "campo desconhecido",
}


def _pt(err: dict) -> str:
    t = err["type"]
    ctx = err.get("ctx") or {}
    if t in ("greater_than_equal", "less_than_equal", "greater_than", "less_than"):
        bound = ctx.get("ge", ctx.get("le", ctx.get("gt", ctx.get("lt"))))
        word = "pelo menos" if t == "greater_than_equal" else "no máximo" if t == "less_than_equal" else "limite"
        return f"fora da faixa plausível: precisa ser {word} {bound:g}" if isinstance(bound, (int, float)) \
            else "fora da faixa plausível"
    if t == "value_error":
        return str(err.get("msg", "valor inválido")).removeprefix("Value error, ")
    return _MSG.get(t, "valor inválido")


def errors_pt(exc: ValidationError) -> list[dict]:
    out = []
    for e in exc.errors():
        field = ".".join(str(p) for p in e["loc"]) or "(corpo)"
        out.append({"field": field, "message": _pt(e)})
    return out


class ThresholdError(ValueError):
    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))


def validate(raw: Any) -> Thresholds:
    if not isinstance(raw, dict):
        raise ThresholdError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        return Thresholds.model_validate(raw)
    except ValidationError as exc:
        raise ThresholdError(errors_pt(exc)) from None


def validate_patch(patch: Any, current_overrides: dict) -> tuple[Thresholds, dict]:
    """Aplica `patch` (parcial) sobre os overrides atuais, valida o todo e devolve (efetivo, overrides novos)."""
    if not isinstance(patch, dict):
        raise ThresholdError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    for name, fields in patch.items():
        if name in UNITS and not isinstance(fields, dict):
            raise ThresholdError([{"field": name, "message": "precisa ser um objeto com os campos do sinal"}])
    merged = _merge(_merge(defaults(), current_overrides), patch)
    eff = validate(merged)
    return eff, diff_from_defaults(eff)


def diff_from_defaults(eff: Thresholds) -> dict:
    d, e = defaults(), eff.model_dump()
    return {s: {k: v for k, v in fields.items() if v != d[s][k]} for s, fields in e.items()
            if any(v != d[s][k] for k, v in fields.items())}


# ---------------------------------------------------------------- persistência

def read_overrides(conn: sqlite3.Connection) -> dict:
    """Overrides salvos; {} se não há nada ou se o valor está corrompido (com aviso no log)."""
    row = conn.execute("SELECT value_json FROM ui_settings WHERE key = ?", (KEY,)).fetchone()
    if row is None:
        return {}
    try:
        data = json.loads(row["value_json"])
        if not isinstance(data, dict):
            raise ValueError("o valor salvo não é um objeto")
        validate(_merge(defaults(), data))
        return data
    except (ValueError, TypeError) as exc:
        log.warning("faixas de sinal salvas estão inválidas; usando o padrão de fábrica (%s)", exc)
        return {}


def load(conn: sqlite3.Connection) -> Thresholds:
    """Régua efetiva (padrão + overrides). Nunca levanta por causa do que está salvo."""
    ov = read_overrides(conn)
    return validate(_merge(defaults(), ov)) if ov else Thresholds()


def snapshot(conn: sqlite3.Connection) -> dict:
    ov = read_overrides(conn)
    eff = validate(_merge(defaults(), ov)).model_dump() if ov else defaults()
    return {"effective": eff, "defaults": defaults(), "overrides": ov, "units": UNITS}


# ---------------------------------------------------------------- níveis (puros)

GREEN, YELLOW, RED = "green", "yellow", "red"


def level_asc(value: float, warn: float, danger: float) -> str:
    return GREEN if value < warn else YELLOW if value <= danger else RED


def level_inverted(days_left: float, warn: float, danger: float) -> str:
    return GREEN if days_left > warn else YELLOW if days_left >= danger else RED


def level_failures(streak: int, warn: int, danger: int) -> str:
    return RED if streak >= danger else YELLOW if streak >= warn else GREEN
