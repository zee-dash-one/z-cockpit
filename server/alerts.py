"""Alertas (plano 09, fase 2): motor de transição, catálogo, canais, regras de aviso, reaviso e configuração.

Fluxo: os detectores (server/alert_detectors.py) leem `pipeline_events` (por cursor) e as fontes do catálogo e
devolvem achados. O motor abre, atualiza ou resolve alertas por TRANSIÇÃO, com dedupe por `fingerprint` (no máximo
um alerta vivo por fingerprint; voltar depois de resolvido abre linha nova). Ao abrir, a regra de aviso escolhe os
canais e o motor grava as entregas (uma por canal, únicas por par). O reaviso rearma as MESMAS entregas; nunca há
escalada para outro canal. Quem manda para fora é `python -m server.notify --deliver` (passo separado, com rede e
cofre); o tick só lê e grava SQLite.

Tudo que é texto de alerta passa por `redact` e é montado de modelo fixo: segredo, token e texto livre de atacante
(usuário de login) não entram. A entrega usa só texto puro (sem HTML nem markdown).
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from server import cronexpr
from server import jobs_core as jc
from server.collectors import iso, parse_iso
from server.collectors._util import redact

SEVERITIES = ("info", "aviso", "critico")
SEV_RANK = {"info": 0, "aviso": 1, "critico": 2}
LIVE = ("aberto", "reconhecido")
SUMMARY_MAX = 300
DETAIL_MAX = 16_000
EVENT_BATCH = 500
RETENTION_DAYS = 90
SININHO_ID = 1
KIND_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*\Z")
_BIDI = re.compile(r"[​-‏‪-‮⁦-⁩﻿]")


class AlertError(ValueError):
    """Pedido recusado; `errors` = [{"field", "message"}] em português; `status` 422, 404 ou 409."""

    def __init__(self, errors: list[dict], status: int = 422):
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))
        self.errors = errors
        self.status = status


def plain(text: Any, limit: int = 4000) -> str:
    """Texto seguro para canal externo e tela: sem controle (fica só \\n), sem bidi/zero-width, redigido."""
    s = redact(str(text).replace("\t", " ").replace("\r\n", "\n").replace("\r", "\n"))
    s = _BIDI.sub("", s)
    return s[:limit]


def one_line(text: Any, limit: int = SUMMARY_MAX) -> str:
    return " ".join(plain(text, limit * 2).split())[:limit]


# ---------------------------------------------------------------- catálogo (tipos de alerta)

@dataclass(frozen=True)
class Kind:
    title: str
    description: str
    channels: Optional[tuple[str, ...]] = None     # padrão de canais por tipo (senão, pela severidade)
    oneshot: bool = False                          # evento único: nasce resolvido, é entregue uma vez
    resolve_on_ack: bool = False                   # "Ciente" resolve


KINDS: dict[str, Kind] = {
    "rotina.falhou": Kind("Rotina falhou", "falha final de um disparo (sem nova tentativa); resolve no próximo sucesso"),
    "rotina.pausada": Kind("Rotina pausada por falhas", "o portão pausou a rotina; resolve quando o Hil retoma"),
    "relogio.parado": Kind("Relógio parado", "tick sem rodar além do prazo; resolve quando o tick volta"),
    "job.aprovacao_atrasada": Kind("Job esperando aprovação", "job requested além do prazo; resolve ao aprovar/rejeitar"),
    "publicacao.prod.concluida": Kind("Publicação em prod concluída", "evento único", ("sininho", "telegram"),
                                      oneshot=True),
    "publicacao.prod.falhou": Kind("Publicação em prod falhou", "resolve na próxima publicação ok"),
    "publicacao.homol.concluida": Kind("Publicação em homol concluída", "evento único", oneshot=True),
    "publicacao.homol.falhou": Kind("Publicação em homol falhou", "resolve na próxima publicação ok",
                                    ("sininho", "telegram")),
    "tarefa.danger": Kind("Tarefa em danger", "alta sem responsável, em andamento parada ou bloqueada por "
                                              "dependência parada; resolve quando a tarefa muda"),
    "cofre.broker_fora": Kind("Cofre: broker fora do ar", "resolve quando o broker responde"),
    "cofre.trancado_em_uso": Kind("Cofre trancado com rotina que precisa dele", "trancado sozinho não alerta"),
    "backup.atrasado": Kind("Backup atrasado", "faixa do usuário (aviso/perigo); resolve com backup ok"),
    "certificado.vencendo": Kind("Certificado perto de vencer", "faixa do usuário; resolve ao renovar"),
    "servico.fora": Kind("Serviço ou contêiner fora do ar", "resolve quando volta"),
    "cota.agente": Kind("Cota de agente", "janelas configuradas por provedor (padrão semanal e mensal; OpenRouter "
                                          "diária por conta); faixa da régua do usuário (thresholds.quota)"),
    "rotina.aviso": Kind("Rotina: só avisar", "rotina com a regra so_avisar disparou (severidade da regra); resolve "
                                              "quando a rotina para de só avisar, é pausada, desligada ou apagada"),
    "disco.enchendo": Kind("Disco enchendo", "uso do disco na faixa da régua do usuário (thresholds.disk); resolve "
                                             "quando volta abaixo do aviso"),
    "git.main_a_frente_de_prod": Kind("Main à frente de prod", "a main local tem commit diferente do último deploy "
                                                                "ok em prod (info: só histórico e resumo diário); "
                                                                "resolve quando publicado"),
    "deploy.sem_backup": Kind("Deploy sem backup recente", "deploy em prod sem backup ok dentro da faixa do usuário "
                                                           "(thresholds.backup) no momento do deploy; resolve com "
                                                           "backup ok"),
    "triagem.rodada_atrasada": Kind("Triagem: rodada atrasada", "evento de alerta aberto pela triagem de notícias "
                                                                "(uma por rodada); resolve quando o evento é resolvido"),
    "seguranca.login_serie": Kind("Segurança: login falhando em série", "resolve quando o Hil dá Ciente",
                                  resolve_on_ack=True),
    "radar.semana": Kind("Huggin Radar: modelos sem resposta", "níveis da última semana fechada, uma mensagem por "
                                                              "semana", ("sininho", "telegram", "email"),
                         oneshot=True),
    "radar.mensal": Kind("Huggin Radar: melhores do mês", "cinco melhores de cada ranking medido, uma por mês",
                         ("email",), oneshot=True),
    "resumo.diario": Kind("Resumo diário", "rotina das 7h (script fixo)", oneshot=True),
    "canal.teste": Kind("Teste de canal", "mensagem de teste pedida pelo Hil", oneshot=True),
}

NOT_IMPLEMENTED = {
    "cofre.acesso_incomum": "acesso incomum ao cofre: não há definição de 'incomum' nem fonte de auditoria do broker "
                            "(pendente de definição do Hil)",
    "cota.agente (openrouter, coletor)": "cota OpenRouter por conta: detector e coletor `ninerouter` prontos; falta "
                                         "instalar o exportador do 9router (unidade systemd, exige o sim do Hil)",
}


def default_channel_kinds(severity: str, kind: str) -> tuple[str, ...]:
    """Padrão global (sem regra de aviso que case): tipo, senão severidade. info = só histórico e resumo."""
    k = KINDS.get(kind)
    if k is not None and k.channels is not None:
        return k.channels
    return {"info": (), "aviso": ("sininho",), "critico": ("sininho", "telegram")}[severity]


# ---------------------------------------------------------------- configuração (chaves fechadas)

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


_HHMM = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]\Z")
_PROVIDER = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}\Z")
_ACCOUNT = re.compile(r"^[a-z0-9][a-z0-9_]{0,23}\Z")
Hours = Optional[int]
Window = Literal["daily", "weekly", "monthly"]


class Reaviso(_Strict):
    aviso: Optional[int] = Field(default=24, ge=1, le=168)
    critico: Optional[int] = Field(default=4, ge=1, le=168)
    por_tipo: dict[str, Optional[int]] = Field(default_factory=dict, max_length=50)

    @field_validator("por_tipo")
    @classmethod
    def _tipos(cls, v):
        for k, h in v.items():
            if k not in KINDS:
                raise ValueError(f"tipo de alerta desconhecido: {str(k)[:40]}")
            if h is not None and (isinstance(h, bool) or not isinstance(h, int) or not 1 <= h <= 168):
                raise ValueError("reaviso por tipo: horas de 1 a 168 ou null (nunca)")
        return v


class SilencioNoturno(_Strict):
    ligado: bool = True
    inicio: str = "22:00"
    fim: str = "06:00"
    fuso: str = Field(default="America/Sao_Paulo", max_length=64)
    canais: list[Literal["telegram", "email"]] = Field(default_factory=lambda: ["telegram"], min_length=1,
                                                       max_length=2)

    @field_validator("inicio", "fim")
    @classmethod
    def _hora(cls, v):
        if not _HHMM.match(v):
            raise ValueError("horário no formato HH:MM")
        return v

    @field_validator("fuso")
    @classmethod
    def _fuso(cls, v):
        try:
            return cronexpr.check_timezone(v)
        except cronexpr.CronError as exc:
            raise ValueError(str(exc)) from None

    @model_validator(mode="after")
    def _dif(self):
        if self.inicio == self.fim:
            raise ValueError("início e fim iguais")
        return self


SILENCE_MAX = timedelta(hours=24)


class Silencio(_Strict):
    tipo: Optional[str] = Field(default=None, max_length=60)
    rotina_id: Optional[int] = Field(default=None, ge=1)
    ate: str = Field(max_length=40)

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        if v is not None and v not in KINDS:
            raise ValueError("tipo de alerta desconhecido")
        return v

    @field_validator("ate")
    @classmethod
    def _ate(cls, v):
        dt = parse_iso(v)
        if dt is None or "T" not in v:
            raise ValueError("data ISO 8601 com fuso (ex.: 2026-12-31T23:00:00Z)")
        return iso(dt)

    @model_validator(mode="after")
    def _alvo(self):
        if (self.tipo is None) == (self.rotina_id is None):
            raise ValueError("informe tipo OU rotina_id")
        return self


class Silencios(_Strict):
    itens: list[Silencio] = Field(default_factory=list, max_length=50)


class ResumoDiario(_Strict):
    canais: list[Literal["sininho", "telegram", "email"]] = Field(default_factory=lambda: ["sininho", "email"],
                                                                  max_length=3)


class QuotaWindows(_Strict):
    padrao: list[Window] = Field(default_factory=lambda: ["weekly", "monthly"], max_length=3)
    por_provedor: dict[str, list[Window]] = Field(default_factory=lambda: {"openrouter": ["daily"]}, max_length=50)

    @field_validator("por_provedor")
    @classmethod
    def _prov(cls, v):
        for k, w in v.items():
            if not _PROVIDER.match(k):
                raise ValueError(f"provedor inválido: {str(k)[:32]}")
            if len(w) > 3:
                raise ValueError("no máximo 3 janelas")
        return v


class Conta(_Strict):
    nome: str = Field(max_length=24)
    limite: int = Field(ge=1, le=10_000_000)

    @field_validator("nome")
    @classmethod
    def _nome(cls, v):
        if not _ACCOUNT.match(v):
            raise ValueError("nome da conta: minúsculas, dígitos e _ (até 24)")
        return v


class ProvedorContas(_Strict):
    unidade: Literal["requests", "tokens"] = "requests"
    contas: list[Conta] = Field(min_length=1, max_length=20)

    @field_validator("contas")
    @classmethod
    def _unicas(cls, v):
        if len({c.nome for c in v}) != len(v):
            raise ValueError("nome de conta repetido")
        return v


class QuotaContas(_Strict):
    provedores: dict[str, ProvedorContas] = Field(default_factory=dict, max_length=20)

    @field_validator("provedores")
    @classmethod
    def _prov(cls, v):
        for k in v:
            if not _PROVIDER.match(k) or "-" in k:
                raise ValueError(f"provedor inválido (sem '-'): {str(k)[:32]}")
        return v


class Tarefas(_Strict):
    alta_sem_responsavel_dias: int = Field(default=3, ge=1, le=365)
    em_andamento_parada_dias: int = Field(default=7, ge=1, le=365)
    bloqueada_parada_dias: int = Field(default=7, ge=1, le=365)


class Prazos(_Strict):
    aprovacao_horas: int = Field(default=4, ge=1, le=168)
    relogio_parado_min: int = Field(default=5, ge=2, le=1440)
    login_falhas: int = Field(default=10, ge=3, le=10_000)
    login_janela_min: int = Field(default=15, ge=1, le=1440)


class Entrega(_Strict):
    max_tentativas: int = Field(default=3, ge=1, le=5)
    esperas_min: list[int] = Field(default_factory=lambda: [1, 5, 30], min_length=1, max_length=5)
    timeout_s: int = Field(default=10, ge=1, le=30)
    # Falha em que a mensagem não saiu (rede, cofre fechado): insiste na última espera por até estas horas. 0 = não.
    insistir_h: int = Field(default=24, ge=0, le=72)
    lote: int = Field(default=20, ge=1, le=100)
    link_base: Optional[str] = Field(default=None, max_length=200)

    @field_validator("esperas_min")
    @classmethod
    def _esperas(cls, v):
        if any(d < 1 or d > 1440 for d in v):
            raise ValueError("cada espera entre 1 e 1440 minutos")
        return v

    @field_validator("link_base")
    @classmethod
    def _link(cls, v):
        if v is None:
            return v
        from urllib.parse import urlsplit

        p = urlsplit(v)
        if (p.scheme != "https" or not p.hostname or p.username or p.password or p.query or p.fragment
                or any(c in v for c in " \"'<>\\\n\r\t")):
            raise ValueError("link_base: URL https sem usuário, consulta nem fragmento (ex.: https://host/cockpit/)")
        return v if v.endswith("/") else v + "/"


SETTINGS_MODELS: dict[str, type[_Strict]] = {
    "reaviso": Reaviso, "silencio_noturno": SilencioNoturno, "silencios": Silencios,
    "resumo_diario": ResumoDiario, "quota_alert_windows": QuotaWindows,
    "quota_contas": QuotaContas, "tarefas": Tarefas, "prazos": Prazos, "entrega": Entrega,
}


def default_settings() -> dict:
    return {k: m().model_dump() for k, m in SETTINGS_MODELS.items()}


def get_settings(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """Configuração efetiva. Valor ausente ou inválido no banco = padrão do código (falha segura). Silêncio
    vencido ou acima de 24 h (adulterado) é descartado: na dúvida, avisa."""
    out = default_settings()
    try:
        rows = conn.execute("SELECT key, value_json FROM alert_settings").fetchall()
    except sqlite3.Error:
        return out
    for r in rows:
        model = SETTINGS_MODELS.get(r["key"])
        if model is None:
            continue
        try:
            out[r["key"]] = model.model_validate(json.loads(r["value_json"])).model_dump()
        except (ValueError, TypeError, ValidationError, RecursionError):
            continue
    now = now or jc.utcnow()
    live = []
    for s in out["silencios"]["itens"]:
        until = parse_iso(s["ate"])
        if until is not None and now < until <= now + SILENCE_MAX:
            live.append(s)
    out["silencios"]["itens"] = live
    return out


def set_settings(conn: sqlite3.Connection, data: Any, *, actor: str) -> dict:
    """Grava as chaves enviadas (cada uma inteira e validada). Silêncio: no máximo 24 h a partir de agora."""
    from server.gate import errors_pt
    from server.routines import emit

    if not isinstance(data, dict) or not data:
        raise AlertError([{"field": "(corpo)", "message": "precisa ser um objeto JSON com ao menos uma chave"}])
    clean: dict[str, dict] = {}
    for key, value in data.items():
        model = SETTINGS_MODELS.get(key)
        if model is None:
            raise AlertError([{"field": str(key)[:40], "message": "campo desconhecido"}])
        if not isinstance(value, dict):
            raise AlertError([{"field": key, "message": "precisa ser um objeto JSON"}])
        try:
            clean[key] = model.model_validate(value).model_dump()
        except ValidationError as exc:
            raise AlertError(errors_pt(exc, key)) from None
    now = jc.utcnow()
    for i, s in enumerate(clean.get("silencios", {}).get("itens", [])):
        until = parse_iso(s["ate"])
        if until is None or until <= now or until > now + SILENCE_MAX:
            raise AlertError([{"field": f"silencios.itens.{i}.ate",
                               "message": "silêncio no futuro e de no máximo 24 h (segurança)"}])
        if s["rotina_id"] is not None and conn.execute("SELECT 1 FROM routines WHERE id = ?",
                                                       (s["rotina_id"],)).fetchone() is None:
            raise AlertError([{"field": f"silencios.itens.{i}.rotina_id", "message": "rotina não existe"}])
    conn.execute("BEGIN IMMEDIATE")
    try:
        for k, v in clean.items():
            conn.execute("INSERT INTO alert_settings (key, value_json, updated_by, updated_at) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, "
                         "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                         (k, json.dumps(v, ensure_ascii=False, sort_keys=True), actor, iso(now)))
        emit(conn, "alert_settings.updated", f"configuração dos alertas alterada por {actor} "
             f"({', '.join(sorted(clean))})", detail=clean)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return get_settings(conn)


# ---------------------------------------------------------------- estado do motor

def state_get(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM engine_state WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def state_set(conn: sqlite3.Connection, key: str, value: str, now: datetime) -> None:
    conn.execute("INSERT INTO engine_state (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE "
                 "SET value = excluded.value, updated_at = excluded.updated_at", (key, value, iso(now)))


def tick_status(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """Último tick bem-sucedido e idade (base do detector `relogio.parado` e de GET /api/routines/status)."""
    now = now or jc.utcnow()
    last = parse_iso(state_get(conn, "tick_last_at"))
    age = None if last is None else max(0, int((now - last).total_seconds()))
    limit = get_settings(conn, now)["prazos"]["relogio_parado_min"]
    return {"last_tick_at": iso(last) if last else None, "tick_age_s": age, "stall_after_min": limit,
            "stalled": age is not None and age > limit * 60}


# ---------------------------------------------------------------- achados e transições

@dataclass
class Finding:
    fingerprint: str
    kind: str
    severity: str
    summary: str
    detail: Optional[dict] = None
    routine_id: Optional[int] = None
    job_id: Optional[int] = None
    project: Optional[str] = None
    agent: Optional[str] = None
    bump: bool = False                     # nova ocorrência (evento): soma na contagem


@dataclass
class Result:
    findings: list[Finding] = field(default_factory=list)
    complete: bool = False                 # o conjunto é o estado atual: vivo do detector fora dele resolve
    keep: set[str] = field(default_factory=set)        # fingerprints sem dado agora: não resolver
    resolve: list[tuple[str, str]] = field(default_factory=list)   # (fingerprint, motivo)


def _detail_json(detail: Optional[dict]) -> Optional[str]:
    from server.routines import _clean

    if detail is None:
        return None
    blob = json.dumps(_clean(detail), ensure_ascii=False, sort_keys=True, default=str)
    if len(blob) > DETAIL_MAX:
        blob = json.dumps({"truncado": True}, ensure_ascii=False)
    return blob


def _emit(conn, kind: str, message: str, **kw) -> None:
    from server.routines import emit

    emit(conn, kind, message, **kw)


def _silenced(settings: dict, alert) -> bool:
    for s in settings["silencios"]["itens"]:
        if s["tipo"] is not None and s["tipo"] == alert["kind"]:
            return True
        if s["rotina_id"] is not None and s["rotina_id"] == alert["routine_id"]:
            return True
    return False


def _rule_channels(conn: sqlite3.Connection, alert) -> Optional[list[int]]:
    """Canais da regra de aviso mais específica que casa; None = nenhuma regra (vale o padrão)."""
    best, best_score = None, -1
    for r in conn.execute("SELECT * FROM notify_rules WHERE enabled = 1 ORDER BY id").fetchall():
        score = 0
        ok = True
        for col, val in (("severity", alert["severity"]), ("routine_id", alert["routine_id"]),
                         ("agent", alert["agent"]), ("project", alert["project"])):
            if r[col] is not None:
                ok = ok and r[col] == val
                score += 1
        if r["kind"] is not None:
            rk = r["kind"]
            ok = ok and (alert["kind"] == rk or (rk.endswith(".*") and alert["kind"].startswith(rk[:-1])))
            score += 1
        if ok and score > best_score:
            best, best_score = r, score
    if best is None:
        return None
    try:
        ids = json.loads(best["channels_json"])
        return [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]
    except (ValueError, TypeError):
        return []          # regra com lixo no banco: só histórico (nada sai)


def _plan_deliveries(conn: sqlite3.Connection, alert, now: datetime, settings: dict,
                     only_channel: Optional[int] = None) -> int:
    """Grava as entregas do alerta recém-aberto. Única por (alerta, canal): INSERT OR IGNORE."""
    if only_channel is not None:
        chans = conn.execute("SELECT * FROM channels WHERE id = ?", (only_channel,)).fetchall()
    elif alert["kind"] == "resumo.diario":
        kinds = settings["resumo_diario"]["canais"]
        chans = conn.execute(f"SELECT * FROM channels WHERE kind IN ({','.join('?' * len(kinds))}) ORDER BY id",
                             kinds).fetchall() if kinds else []
    else:
        ids = _rule_channels(conn, alert)
        if ids is None:
            kinds = default_channel_kinds(alert["severity"], alert["kind"])
            chans = conn.execute(f"SELECT * FROM channels WHERE kind IN ({','.join('?' * len(kinds))}) ORDER BY id",
                                 kinds).fetchall() if kinds else []
        else:
            chans = conn.execute(f"SELECT * FROM channels WHERE id IN ({','.join('?' * len(ids))}) ORDER BY id",
                                 ids).fetchall() if ids else []
    n = 0
    t = iso(now)
    for c in chans:
        if c["kind"] == "sininho":
            state, reason, sent = "enviada", None, t
        elif not c["enabled"] and alert["kind"] != "canal.teste":
            state, reason, sent = "pulada", "canal desligado", None
        elif _silenced(settings, alert) and alert["kind"] != "canal.teste":
            state, reason, sent = "pulada", "silenciado (silêncio temporário)", None
        else:
            state, reason, sent = "pendente", None, None
        n += conn.execute("INSERT OR IGNORE INTO deliveries (alert_id, channel_id, state, next_attempt_at, sent_at, "
                          "reason, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (alert["id"], c["id"], state, t if state == "pendente" else None, sent, reason, t,
                           t)).rowcount
    return n


def _skip_open_deliveries(conn: sqlite3.Connection, alert_id: int, reason: str, now: datetime) -> None:
    conn.execute("UPDATE deliveries SET state = 'pulada', reason = ?, claimed_at = NULL, claim_id = NULL, "
                 "next_attempt_at = NULL, updated_at = ? WHERE alert_id = ? AND (state = 'pendente' OR "
                 "(state = 'falhou' AND next_attempt_at IS NOT NULL))", (reason, iso(now), alert_id))


def _insert_alert(conn: sqlite3.Connection, source: str, f: Finding, now: datetime, settings: dict,
                  only_channel: Optional[int] = None):
    k = KINDS[f.kind]
    t = iso(now)
    state = "resolvido" if k.oneshot else "aberto"
    aid = conn.execute(
        "INSERT INTO alerts (fingerprint, source, kind, severity, state, summary, detail_json, oneshot, "
        "resolve_on_ack, first_at, last_at, resolved_at, resolved_reason, last_notified_at, routine_id, job_id, "
        "project, agent) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f.fingerprint[:200], source, f.kind, f.severity, state, one_line(f.summary), _detail_json(f.detail),
         int(k.oneshot), int(k.resolve_on_ack), t, t, t if k.oneshot else None,
         "evento único" if k.oneshot else None, t, f.routine_id, f.job_id,
         one_line(f.project, 80) if f.project else None, one_line(f.agent, 40) if f.agent else None)).lastrowid
    row = conn.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone()
    planned = _plan_deliveries(conn, row, now, settings, only_channel)
    _emit(conn, "alert.raised", f"alerta {f.severity}: {one_line(f.summary, 200)}", severity=f.severity,
          routine_id=f.routine_id, job_id=f.job_id, agent=f.agent,
          detail={"alert_id": aid, "kind": f.kind, "fingerprint": f.fingerprint[:200], "entregas": planned})
    return row


def _resolve(conn: sqlite3.Connection, alert, reason: str, now: datetime) -> bool:
    n = conn.execute("UPDATE alerts SET state = 'resolvido', resolved_at = ?, resolved_reason = ?, last_at = ? "
                     "WHERE id = ? AND state IN ('aberto', 'reconhecido')",
                     (iso(now), one_line(reason, 200), iso(now), alert["id"])).rowcount
    if n != 1:
        return False
    if not alert["oneshot"]:
        _skip_open_deliveries(conn, alert["id"], "resolvido antes do envio", now)
    _emit(conn, "alert.resolved", f"alerta resolvido: {one_line(alert['summary'], 200)} ({one_line(reason, 100)})",
          severity="info", routine_id=alert["routine_id"], job_id=alert["job_id"],
          detail={"alert_id": alert["id"], "kind": alert["kind"]})
    return True


def apply_result(conn: sqlite3.Connection, source: str, res: Result, now: datetime, settings: dict) -> dict:
    """Aplica o achado de um detector (dentro da transação de quem chama). Devolve contagens."""
    out = {"raised": 0, "resolved": 0, "updated": 0}
    seen: set[str] = set()
    for f in res.findings:
        if f.kind not in KINDS or f.severity not in SEVERITIES:
            continue
        seen.add(f.fingerprint)
        if KINDS[f.kind].oneshot:
            if conn.execute("SELECT 1 FROM alerts WHERE fingerprint = ?", (f.fingerprint,)).fetchone() is None:
                _insert_alert(conn, source, f, now, settings)
                out["raised"] += 1
            continue
        live = conn.execute("SELECT * FROM alerts WHERE fingerprint = ? AND state IN ('aberto', 'reconhecido')",
                            (f.fingerprint,)).fetchone()
        if live is not None and live["severity"] == f.severity:
            conn.execute("UPDATE alerts SET last_at = ?, count = count + ?, summary = ?, detail_json = "
                         "COALESCE(?, detail_json) WHERE id = ?",
                         (iso(now), 1 if f.bump else 0, one_line(f.summary), _detail_json(f.detail), live["id"]))
            out["updated"] += 1
            continue
        if live is not None:
            _resolve(conn, live, f"mudou para {f.severity}", now)
            out["resolved"] += 1
        _insert_alert(conn, source, f, now, settings)
        out["raised"] += 1
    for fp, reason in res.resolve:
        live = conn.execute("SELECT * FROM alerts WHERE fingerprint = ? AND state IN ('aberto', 'reconhecido')",
                            (fp,)).fetchone()
        if live is not None and _resolve(conn, live, reason, now):
            out["resolved"] += 1
    if res.complete:
        for live in conn.execute("SELECT * FROM alerts WHERE source = ? AND state IN ('aberto', 'reconhecido') "
                                 "AND resolve_on_ack = 0", (source,)).fetchall():
            if live["fingerprint"] not in seen and live["fingerprint"] not in res.keep:
                if _resolve(conn, live, "voltou ao normal", now):
                    out["resolved"] += 1
    return out


# ---------------------------------------------------------------- reaviso (mesmos canais; sem escalada)

def reminder_hours(settings: dict, alert) -> Optional[int]:
    r = settings["reaviso"]
    if alert["kind"] in r["por_tipo"]:
        return r["por_tipo"][alert["kind"]]
    return {"aviso": r["aviso"], "critico": r["critico"]}.get(alert["severity"])


def remind(conn: sqlite3.Connection, now: datetime, settings: dict) -> int:
    """Rearma as entregas de alertas abertos (não reconhecidos nem dispensados) vencidos pelo reaviso."""
    n = 0
    t = iso(now)
    rows = conn.execute("SELECT * FROM alerts WHERE state = 'aberto' AND dismissed_at IS NULL AND oneshot = 0 "
                        "ORDER BY id LIMIT 500").fetchall()
    for a in rows:
        hours = reminder_hours(settings, a)
        base = parse_iso(a["last_notified_at"] or a["first_at"])
        if hours is None or base is None or now - base < timedelta(hours=hours) or _silenced(settings, a):
            continue
        dl = conn.execute("SELECT d.*, c.kind ckind, c.enabled cen FROM deliveries d JOIN channels c "
                          "ON c.id = d.channel_id WHERE d.alert_id = ?", (a["id"],)).fetchall()
        for d in dl:
            if d["ckind"] == "sininho":
                conn.execute("UPDATE deliveries SET round = round + 1, sent_at = ?, updated_at = ? WHERE id = ?",
                             (t, t, d["id"]))
            elif d["cen"] and d["state"] in ("enviada", "falhou"):
                conn.execute("UPDATE deliveries SET state = 'pendente', round = round + 1, attempts = 0, "
                             "next_attempt_at = ?, error = NULL, claimed_at = NULL, claim_id = NULL, updated_at = ? "
                             "WHERE id = ? AND state = ?", (t, t, d["id"], d["state"]))
        conn.execute("UPDATE alerts SET last_notified_at = ?, reminders = reminders + 1 WHERE id = ? AND "
                     "state = 'aberto'", (t, a["id"]))
        _emit(conn, "alert.reminded", f"reaviso ({hours} h): {one_line(a['summary'], 200)}", severity=a["severity"],
              routine_id=a["routine_id"], detail={"alert_id": a["id"], "reaviso": a["reminders"] + 1})
        n += 1
    return n


# ---------------------------------------------------------------- passos (tick e entrega)

def run_detectors(conn: sqlite3.Connection, now: datetime, *, where: str) -> dict:
    """Roda os detectores do lugar (`tick` ou `entrega`) numa transação só (BEGIN IMMEDIATE). Detector com defeito
    é isolado (savepoint) e não derruba os outros."""
    from server import alert_detectors

    settings = get_settings(conn, now)
    out: dict = {"raised": 0, "resolved": 0, "updated": 0, "reminded": 0, "errors": []}
    ctx = alert_detectors.Context(conn, now, settings)
    conn.execute("BEGIN IMMEDIATE")
    try:
        for det in alert_detectors.REGISTRY:
            if where not in det.where:
                continue
            conn.execute("SAVEPOINT det")
            try:
                res = det.run(ctx)
                if res is not None:
                    for k, v in apply_result(conn, det.name, res, now, settings).items():
                        out[k] += v
                conn.execute("RELEASE det")
            except sqlite3.OperationalError:
                raise
            except Exception as exc:  # noqa: BLE001 - um detector com defeito não para os outros
                conn.execute("ROLLBACK TO det")
                conn.execute("RELEASE det")
                out["errors"].append(f"{det.name}: {type(exc).__name__}")
        if where == "tick":
            out["reminded"] = remind(conn, now, settings)
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return out


def tick_step(conn: sqlite3.Connection, now: datetime, *, tick_ok: bool = True) -> dict:
    """Passo do tick: grava o batimento (se a volta das rotinas foi bem) e roda os detectores locais. Banco
    ocupado: sai limpo (o próximo tick tenta)."""
    try:
        if tick_ok:
            conn.execute("BEGIN IMMEDIATE")
            state_set(conn, "tick_last_at", iso(now), now)
            conn.commit()
        return run_detectors(conn, now, where="tick")
    except sqlite3.OperationalError as exc:
        if conn.in_transaction:
            conn.rollback()
        text = str(exc).lower()
        if "locked" in text or "busy" in text:
            return {"busy": True}
        raise


# ---------------------------------------------------------------- ações do hil

def get_alert(conn: sqlite3.Connection, aid: int):
    return conn.execute("SELECT * FROM alerts WHERE id = ?", (aid,)).fetchone()


def acknowledge(conn: sqlite3.Connection, aid: int, *, actor: str) -> dict:
    """"Ciente": para o reaviso e os outros canais. Tipo `resolve_on_ack` (segurança) resolve."""
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        a = get_alert(conn, aid)
        if a is None:
            raise AlertError([{"field": "id", "message": "alerta não encontrado"}], status=404)
        if a["state"] == "resolvido":
            raise AlertError([{"field": "state", "message": "alerta já resolvido"}], status=409)
        if a["state"] == "aberto":
            if a["resolve_on_ack"]:
                conn.execute("UPDATE alerts SET state = 'resolvido', resolved_at = ?, resolved_reason = ?, "
                             "acked_at = ?, acked_by = ? WHERE id = ?",
                             (iso(now), "Ciente do hil", iso(now), actor, aid))
            else:
                conn.execute("UPDATE alerts SET state = 'reconhecido', acked_at = ?, acked_by = ? WHERE id = ? "
                             "AND state = 'aberto'", (iso(now), actor, aid))
            _skip_open_deliveries(conn, aid, "reconhecido pelo hil (Ciente)", now)
            _emit(conn, "alert.acknowledged", f"alerta #{aid} reconhecido por {actor}", routine_id=a["routine_id"],
                  detail={"alert_id": aid, "kind": a["kind"]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return alert_dict(get_alert(conn, aid))


def dismiss(conn: sqlite3.Connection, aid: int, *, actor: str) -> dict:
    """Dispensar: some do sininho na hora; entregas pendentes viram puladas. Se a condição continua, o alerta
    segue vivo (e calado) para não reabrir a cada minuto; resolve quando a condição acaba. Apagado após 90 dias."""
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        a = get_alert(conn, aid)
        if a is None:
            raise AlertError([{"field": "id", "message": "alerta não encontrado"}], status=404)
        if a["dismissed_at"] is None:
            conn.execute("UPDATE alerts SET dismissed_at = ?, dismissed_by = ? WHERE id = ?", (iso(now), actor, aid))
            _skip_open_deliveries(conn, aid, "dispensado pelo hil", now)
            _emit(conn, "alert.dismissed", f"alerta #{aid} dispensado por {actor}", routine_id=a["routine_id"],
                  detail={"alert_id": aid, "kind": a["kind"]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return alert_dict(get_alert(conn, aid))


_PRIORITY = {"critico": "alta", "aviso": "media", "info": "baixa"}


def task_for_alert(conn: sqlite3.Connection, aid: int, *, actor: str) -> dict:
    """Abre ou reusa a tarefa do alerta. O clique seguinte devolve a mesma tarefa, salvo se ela foi descartada."""
    from server import api_tasks

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = get_alert(conn, aid)
        if row is None:
            raise AlertError([{"field": "id", "message": "alerta não encontrado"}], status=404)
        existing = None
        if row["task_id"]:
            existing = conn.execute("SELECT id, status FROM tasks WHERE id = ?", (row["task_id"],)).fetchone()
        if existing is not None and existing["status"] != "descartada":
            conn.commit()
            task = api_tasks._task_dict(api_tasks._task_row(conn, existing["id"]), conn)
            return {"created": False, "alert": alert_dict(get_alert(conn, aid)), "task": task}

        project = row["project"]
        project_id = None
        scope = "servidor"
        if project:
            found = conn.execute("SELECT id FROM projects WHERE slug = ?", (project,)).fetchone()
            if found is not None:
                scope, project_id = "projeto", found["id"]
        code = api_tasks._next_code(conn, scope, project_id)
        title = plain(f"Alerta: {row['summary'] or row['kind']}", 200)
        if len(title) < 3:
            title = "Alerta do cockpit"
        detail = alert_dict(row)["detail"]
        detail_text = plain(json.dumps(detail, ensure_ascii=False), 1500) if detail else "sem detalhe"
        body = "\n".join([
            f"alerta #{aid}",
            f"tipo: {row['kind']}",
            f"severidade: {row['severity']}",
            f"estado: {row['state']}",
            f"resumo: {plain(row['summary'], 300)}",
            f"detalhe: {detail_text}",
            f"primeira: {row['first_at']}",
            f"última: {row['last_at']}",
            f"origem: {row['source']}",
            "",
            "Explique este alerta. Se puder resolver com segurança, diga o passo.",
            "Não reinicie serviço, contêiner ou unidade sem o sim do Hil.",
        ])
        cur = conn.execute(
            "INSERT INTO tasks (scope, project_id, code, title, status, priority, body, origin, kind) "
            "VALUES (?, ?, ?, ?, 'aberta', ?, ?, ?, 'tarefa')",
            (scope, project_id, code, title, _PRIORITY.get(row["severity"], "media"), body, f"alerta:{aid}"),
        )
        task_id = cur.lastrowid
        conn.execute("UPDATE alerts SET task_id = ? WHERE id = ?", (task_id, aid))
        ref = api_tasks.task_ref(scope, project if scope == "projeto" else None, code)
        api_tasks._event(conn, task_id, ref, actor, "create", {"title": title, "status": "aberta", "alert_id": aid})
        _emit(conn, "alert.task", f"alerta #{aid} virou a tarefa {ref}", routine_id=row["routine_id"],
              detail={"alert_id": aid, "task_id": task_id})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    task = api_tasks._task_dict(api_tasks._task_row(conn, task_id), conn)
    return {"created": True, "alert": alert_dict(get_alert(conn, aid)), "task": task}


def apply_retention(conn: sqlite3.Connection, now: datetime) -> int:
    """`pipeline_events` com mais de 90 dias e alertas dispensados há mais de 90 dias (entregas em cascata)."""
    cutoff = iso(now - timedelta(days=RETENTION_DAYS))
    n = conn.execute("DELETE FROM pipeline_events WHERE julianday(ts) < julianday(?)", (cutoff,)).rowcount
    n += conn.execute("DELETE FROM alerts WHERE dismissed_at IS NOT NULL AND julianday(dismissed_at) < julianday(?)",
                      (cutoff,)).rowcount
    return n


# ---------------------------------------------------------------- canais

# z-vault:// = no cofre; z-file:// = arquivo só do serviço (envio sem o cofre aberto). O valor nunca entra no banco.
_SECRET_REF = re.compile(r"^z-(?:vault|file)://[a-z0-9][a-z0-9-]{0,62}/(dev|homol|prod)/[A-Z][A-Z0-9_]{0,127}\Z")
_TOKENISH = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}|(?i:bot\d{5,}:)|-----BEGIN|(?i:xox[abp]-)|(?i:sk-[a-z0-9]{16,})")
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}\Z")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,63}\Z")
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*\Z")
_USER = re.compile(r"^[A-Za-z0-9._%+@-]{1,254}\Z")
_CHAT = re.compile(r"^(-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})\Z")


class TelegramConfig(_Strict):
    chat_id: str = Field(max_length=40)

    @field_validator("chat_id")
    @classmethod
    def _chat(cls, v):
        if not _CHAT.match(v):
            raise ValueError("chat_id: número (pode ser negativo) ou @canal")
        return v


class EmailConfig(_Strict):
    para: str = Field(max_length=254)
    de: str = Field(max_length=254)
    smtp_host: str = Field(max_length=253)
    smtp_porta: int = Field(ge=1, le=65535)
    smtp_usuario: str = Field(max_length=254)
    tls: Literal["ssl", "starttls"]

    @field_validator("para", "de")
    @classmethod
    def _email(cls, v):
        if not _EMAIL.match(v):
            raise ValueError("endereço de e-mail inválido")
        return v

    @field_validator("smtp_host")
    @classmethod
    def _host(cls, v):
        if not _HOST.match(v):
            raise ValueError("host SMTP inválido")
        return v

    @field_validator("smtp_usuario")
    @classmethod
    def _user(cls, v):
        if not _USER.match(v):
            raise ValueError("usuário SMTP inválido (sem espaço; a senha vai no cofre, nunca aqui)")
        return v


CONFIG_MODELS = {"telegram": TelegramConfig, "email": EmailConfig}


class ChannelIn(_Strict):
    kind: Literal["telegram", "email"]
    name: str = Field(max_length=40)
    config: dict
    secret_ref: str = Field(max_length=220)


class ChannelPatch(_Strict):
    name: Optional[str] = Field(default=None, max_length=40)
    config: Optional[dict] = None
    secret_ref: Optional[str] = Field(default=None, max_length=220)
    enabled: Optional[bool] = None


def _no_secret_shape(values: list[Any]) -> None:
    for v in values:
        if isinstance(v, str) and _TOKENISH.search(v):
            raise AlertError([{"field": "(corpo)", "message": "parece um segredo: o segredo fica no cofre; informe "
                                                              "só a referência z-vault:// ou z-file://<ns>/<env>/<CHAVE>"}])


def _flat_strings(obj: Any, depth: int = 0) -> list[str]:
    if depth > 4:
        return []
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for k, v in obj.items() for s in _flat_strings(k, depth + 1) + _flat_strings(v, depth + 1)]
    if isinstance(obj, list):
        return [s for v in obj for s in _flat_strings(v, depth + 1)]
    return []


def _check_ref(ref: str) -> str:
    if not _SECRET_REF.match(ref):
        raise AlertError([{"field": "secret_ref", "message": "referência: z-vault:// ou z-file://<ns>/<env>/<CHAVE> "
                                                             "(env dev, homol ou prod)"}])
    return ref


def _check_config(kind: str, config: Any) -> dict:
    from server.gate import errors_pt

    if not isinstance(config, dict):
        raise AlertError([{"field": "config", "message": "precisa ser um objeto JSON"}])
    try:
        return CONFIG_MODELS[kind].model_validate(config).model_dump()
    except ValidationError as exc:
        raise AlertError(errors_pt(exc, "config")) from None


def channel_dict(row) -> dict:
    try:
        cfg = json.loads(row["config_json"])
    except (ValueError, TypeError):
        cfg = None
    return {"id": row["id"], "kind": row["kind"], "name": row["name"], "enabled": bool(row["enabled"]),
            "config": cfg, "secret_ref": row["secret_ref"], "removable": False,
            "created_by": row["created_by"], "created_at": row["created_at"], "updated_by": row["updated_by"],
            "updated_at": row["updated_at"]}


def create_channel(conn: sqlite3.Connection, data: Any, *, actor: str) -> int:
    """Telegram ou e-mail. Nasce DESLIGADO (o hil testa e liga). Só a referência do segredo é gravada."""
    from server.gate import errors_pt

    if not isinstance(data, dict):
        raise AlertError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    _no_secret_shape(_flat_strings(data))
    try:
        body = ChannelIn.model_validate(data)
    except ValidationError as exc:
        raise AlertError(errors_pt(exc)) from None
    if not _NAME.match(body.name):
        raise AlertError([{"field": "name", "message": "nome com 2 a 40 caracteres: minúsculas, dígitos, - e _"}])
    cfg = _check_config(body.kind, body.config)
    ref = _check_ref(body.secret_ref)
    now = iso(jc.utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("SELECT 1 FROM channels WHERE name = ?", (body.name,)).fetchone():
            raise AlertError([{"field": "name", "message": "já existe um canal com esse nome"}], status=409)
        cid = conn.execute("INSERT INTO channels (kind, name, enabled, config_json, secret_ref, created_by, "
                           "created_at, updated_by, updated_at) VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)",
                           (body.kind, body.name, json.dumps(cfg, sort_keys=True), ref, actor, now, actor,
                            now)).lastrowid
        _emit(conn, "channel.set", f"canal {body.name} ({body.kind}) criado por {actor}, desligado",
              detail={"channel_id": cid, "kind": body.kind, "secret_ref": ref})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return cid


def update_channel(conn: sqlite3.Connection, cid: int, data: Any, *, actor: str) -> None:
    from server.gate import errors_pt

    if not isinstance(data, dict):
        raise AlertError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    _no_secret_shape(_flat_strings(data))
    try:
        body = ChannelPatch.model_validate(data)
    except ValidationError as exc:
        raise AlertError(errors_pt(exc)) from None
    sent = body.model_fields_set
    if not sent:
        raise AlertError([{"field": "(corpo)", "message": "nada para alterar"}])
    row = conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone()
    if row is None:
        raise AlertError([{"field": "id", "message": "canal não encontrado"}], status=404)
    if row["kind"] == "sininho":
        raise AlertError([{"field": "id", "message": "o sininho é fixo: não se edita, não desliga, não apaga"}])
    sets: dict[str, Any] = {}
    for f in sent:
        val = getattr(body, f)
        if val is None:
            raise AlertError([{"field": f, "message": "não pode ser null"}])
    if "name" in sent:
        if not _NAME.match(body.name):
            raise AlertError([{"field": "name", "message": "nome com 2 a 40 caracteres: minúsculas, dígitos, - e _"}])
        sets["name"] = body.name
    if "config" in sent:
        sets["config_json"] = json.dumps(_check_config(row["kind"], body.config), sort_keys=True)
    if "secret_ref" in sent:
        sets["secret_ref"] = _check_ref(body.secret_ref)
    if "enabled" in sent:
        sets["enabled"] = int(body.enabled)
    now = iso(jc.utcnow())
    sets.update(updated_by=actor, updated_at=now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        try:
            conn.execute(f"UPDATE channels SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",
                         (*sets.values(), cid))
        except sqlite3.IntegrityError:
            raise AlertError([{"field": "name", "message": "já existe um canal com esse nome"}], status=409) from None
        if sets.get("enabled") == 0:
            conn.execute("UPDATE deliveries SET state = 'pulada', reason = 'canal desligado', claimed_at = NULL, "
                         "claim_id = NULL, next_attempt_at = NULL, updated_at = ? WHERE channel_id = ? AND "
                         "(state = 'pendente' OR (state = 'falhou' AND next_attempt_at IS NOT NULL))", (now, cid))
        _emit(conn, "channel.set", f"canal {row['name']} alterado por {actor} ({', '.join(sorted(sent))})",
              detail={"channel_id": cid, **{k: v for k, v in sets.items() if k not in ("updated_by", "updated_at")}})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def test_channel(conn: sqlite3.Connection, cid: int, *, actor: str) -> dict:
    """Enfileira uma mensagem de teste só para esse canal (mesmo desligado). A rota não envia nada: quem envia é
    `python -m server.notify --deliver`."""
    now = jc.utcnow()
    row = conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone()
    if row is None:
        raise AlertError([{"field": "id", "message": "canal não encontrado"}], status=404)
    settings = get_settings(conn, now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        f = Finding(f"canal.teste:{cid}:{iso(now)}", "canal.teste", "info",
                    f"teste do canal {row['name']} pedido por {actor}")
        if conn.execute("SELECT 1 FROM alerts WHERE fingerprint = ?", (f.fingerprint,)).fetchone():
            raise AlertError([{"field": "id", "message": "teste já pedido neste segundo"}], status=409)
        a = _insert_alert(conn, "canal.teste", f, now, settings, only_channel=cid)
        _emit(conn, "channel.test", f"teste do canal {row['name']} enfileirado por {actor}",
              detail={"channel_id": cid, "alert_id": a["id"]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    d = conn.execute("SELECT * FROM deliveries WHERE alert_id = ?", (a["id"],)).fetchone()
    return {"alert_id": a["id"], "delivery": delivery_dict(d) if d else None}


# ---------------------------------------------------------------- regras de aviso

def _v_kind(v):
    if v is None:
        return v
    base = v[:-2] if v.endswith(".*") else v
    if not KIND_RE.match(base) or not (v in KINDS or any(k.startswith(base + ".") for k in KINDS)):
        raise ValueError("tipo fora do catálogo (exato ou prefixo terminado em .*)")
    return v


def _v_agent(v):
    if v is not None and v not in jc.AGENTS:
        raise ValueError(f"agente fora da lista ({', '.join(jc.AGENTS)})")
    return v


class RuleIn(_Strict):
    name: str = Field(default="", max_length=80)
    severity: Optional[Literal["info", "aviso", "critico"]] = None
    kind: Optional[str] = Field(default=None, max_length=60)
    routine_id: Optional[int] = Field(default=None, ge=1)
    agent: Optional[str] = Field(default=None, max_length=40)
    project: Optional[str] = Field(default=None, max_length=80)
    channels: list[int] = Field(max_length=10)
    enabled: bool = True

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return _v_kind(v)

    @field_validator("agent")
    @classmethod
    def _agent(cls, v):
        return _v_agent(v)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return one_line(v, 80)


class RulePatch(_Strict):
    name: Optional[str] = Field(default=None, max_length=80)
    severity: Optional[Literal["info", "aviso", "critico"]] = None
    kind: Optional[str] = Field(default=None, max_length=60)
    routine_id: Optional[int] = Field(default=None, ge=1)
    agent: Optional[str] = Field(default=None, max_length=40)
    project: Optional[str] = Field(default=None, max_length=80)
    channels: Optional[list[int]] = Field(default=None, max_length=10)
    enabled: Optional[bool] = None

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return _v_kind(v)

    @field_validator("agent")
    @classmethod
    def _agent(cls, v):
        return _v_agent(v)


def rule_dict(row) -> dict:
    try:
        ch = json.loads(row["channels_json"])
    except (ValueError, TypeError):
        ch = None
    return {"id": row["id"], "name": row["name"], "severity": row["severity"], "kind": row["kind"],
            "routine_id": row["routine_id"], "agent": row["agent"], "project": row["project"], "channels": ch,
            "enabled": bool(row["enabled"]), "created_by": row["created_by"], "created_at": row["created_at"],
            "updated_by": row["updated_by"], "updated_at": row["updated_at"]}


def _check_rule_refs(conn: sqlite3.Connection, vals: dict) -> None:
    if vals.get("routine_id") is not None and conn.execute(
            "SELECT 1 FROM routines WHERE id = ? AND deleted_at IS NULL", (vals["routine_id"],)).fetchone() is None:
        raise AlertError([{"field": "routine_id", "message": "rotina não existe"}])
    if vals.get("project") is not None and conn.execute(
            "SELECT 1 FROM projects WHERE slug = ?", (vals["project"],)).fetchone() is None:
        raise AlertError([{"field": "project", "message": "projeto não existe"}])
    chans = vals.get("channels")
    if chans is not None:
        if len(set(chans)) != len(chans):
            raise AlertError([{"field": "channels", "message": "canal repetido"}])
        for c in chans:
            if conn.execute("SELECT 1 FROM channels WHERE id = ?", (c,)).fetchone() is None:
                raise AlertError([{"field": "channels", "message": f"canal {c} não existe"}])


def create_rule(conn: sqlite3.Connection, data: Any, *, actor: str) -> int:
    from server.gate import errors_pt

    if not isinstance(data, dict):
        raise AlertError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        body = RuleIn.model_validate(data)
    except ValidationError as exc:
        raise AlertError(errors_pt(exc)) from None
    vals = body.model_dump()
    _check_rule_refs(conn, vals)
    now = iso(jc.utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        rid = conn.execute("INSERT INTO notify_rules (name, severity, kind, routine_id, agent, project, channels_json, "
                           "enabled, created_by, created_at, updated_by, updated_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (vals["name"], vals["severity"], vals["kind"], vals["routine_id"], vals["agent"],
                            vals["project"], json.dumps(vals["channels"]), int(vals["enabled"]), actor, now, actor,
                            now)).lastrowid
        _emit(conn, "notify_rule.set", f"regra de aviso #{rid} criada por {actor}", detail={"rule_id": rid, **vals})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return rid


def update_rule(conn: sqlite3.Connection, rid: int, data: Any, *, actor: str) -> None:
    from server.gate import errors_pt

    if not isinstance(data, dict):
        raise AlertError([{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        body = RulePatch.model_validate(data)
    except ValidationError as exc:
        raise AlertError(errors_pt(exc)) from None
    sent = body.model_fields_set
    if not sent:
        raise AlertError([{"field": "(corpo)", "message": "nada para alterar"}])
    if conn.execute("SELECT 1 FROM notify_rules WHERE id = ?", (rid,)).fetchone() is None:
        raise AlertError([{"field": "id", "message": "regra não encontrada"}], status=404)
    vals = {f: getattr(body, f) for f in sent}
    for f in ("channels", "enabled", "name"):
        if f in vals and vals[f] is None:
            raise AlertError([{"field": f, "message": "não pode ser null"}])
    _check_rule_refs(conn, vals)
    cols = {("channels_json" if k == "channels" else k): (json.dumps(v) if k == "channels" else
                                                          int(v) if k == "enabled" else
                                                          one_line(v, 80) if k == "name" else v)
            for k, v in vals.items()}
    now = iso(jc.utcnow())
    cols.update(updated_by=actor, updated_at=now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"UPDATE notify_rules SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?",
                     (*cols.values(), rid))
        _emit(conn, "notify_rule.set", f"regra de aviso #{rid} alterada por {actor} ({', '.join(sorted(sent))})",
              detail={"rule_id": rid, **vals})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def delete_rule(conn: sqlite3.Connection, rid: int, *, actor: str) -> bool:
    conn.execute("BEGIN IMMEDIATE")
    try:
        n = conn.execute("DELETE FROM notify_rules WHERE id = ?", (rid,)).rowcount
        if n:
            _emit(conn, "notify_rule.deleted", f"regra de aviso #{rid} removida por {actor}", detail={"rule_id": rid})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return bool(n)


# ---------------------------------------------------------------- leitura e texto das mensagens

def alert_dict(row) -> dict:
    try:
        det = json.loads(row["detail_json"]) if row["detail_json"] else None
    except (ValueError, TypeError):
        det = None
    k = KINDS.get(row["kind"])
    return {"id": row["id"], "fingerprint": row["fingerprint"], "source": row["source"], "kind": row["kind"],
            "title": k.title if k else row["kind"], "severity": row["severity"], "state": row["state"],
            "summary": row["summary"], "detail": det, "count": row["count"], "oneshot": bool(row["oneshot"]),
            "first_at": row["first_at"], "last_at": row["last_at"], "resolved_at": row["resolved_at"],
            "resolved_reason": row["resolved_reason"], "acked_at": row["acked_at"], "acked_by": row["acked_by"],
            "dismissed_at": row["dismissed_at"], "dismissed_by": row["dismissed_by"],
            "last_notified_at": row["last_notified_at"], "reminders": row["reminders"],
            "routine_id": row["routine_id"], "job_id": row["job_id"], "project": row["project"],
            "agent": row["agent"], "task_id": row["task_id"]}


def delivery_dict(row) -> dict:
    keys = ("id", "alert_id", "channel_id", "state", "round", "attempts", "next_attempt_at", "sent_at", "error",
            "reason", "created_at", "updated_at")
    return {k: row[k] for k in keys}


SEV_LABEL = {"info": "info", "aviso": "AVISO", "critico": "CRÍTICO"}


def message_text(alert, settings: dict) -> tuple[str, str]:
    """(assunto, corpo) em texto puro. Assunto só de partes fixas (sem texto do alerta: nada de injeção de
    cabeçalho). O link de "Ciente" só ABRE a tela: reconhecer exige entrar no cockpit."""
    k = KINDS.get(alert["kind"])
    title = k.title if k else "Alerta"
    subject = f"[z-cockpit] {SEV_LABEL.get(alert['severity'], '')} {title}".strip()
    lines = [f"{SEV_LABEL.get(alert['severity'], '')}: {plain(alert['summary'], SUMMARY_MAX)}"]
    try:
        det = json.loads(alert["detail_json"]) if alert["detail_json"] else None
    except (ValueError, TypeError):
        det = None
    if isinstance(det, dict) and isinstance(det.get("secoes"), list):
        for sec in det["secoes"][:12]:
            if not isinstance(sec, dict):
                continue
            lines.append("")
            lines.append(one_line(sec.get("titulo", ""), 120))
            for ln in (sec.get("linhas") or [])[:30]:
                lines.append("- " + one_line(ln, 300))
    lines.append("")
    base = settings["entrega"]["link_base"]
    if base:
        lines.append(f"Abrir no cockpit: {base}#/notificacoes?alerta={int(alert['id'])}")
        lines.append("(o link só abre a tela; o Ciente exige entrar no cockpit)")
    else:
        lines.append(f"Ciente: cockpit > Notificações > alerta #{int(alert['id'])}")
    return subject[:120], plain("\n".join(lines), 3800)


# ---------------------------------------------------------------- resumo diário (ação de rotina, sem agente)

def build_daily_summary(conn: sqlite3.Connection, now: datetime, tz: str = "America/Sao_Paulo") -> dict:
    """Conteúdo do resumo: info/aviso abertos, resolvidos do dia, jobs, tarefas, cota e mudanças do dia.
    Só leitura; texto de modelo fixo + campos curtos redigidos (títulos e textos são tratados como dado)."""
    from server import derive

    try:
        zone = cronexpr.zone(tz)
    except cronexpr.CronError:
        zone = cronexpr.zone("UTC")
    local = now.astimezone(zone)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start = iso(start_local)
    day = local.date().isoformat()
    open_rows = conn.execute("SELECT * FROM alerts WHERE state IN ('aberto', 'reconhecido') AND dismissed_at IS NULL "
                             "AND severity IN ('info', 'aviso') AND oneshot = 0 ORDER BY id DESC LIMIT 30").fetchall()
    crit = conn.execute("SELECT COUNT(*) FROM alerts WHERE state IN ('aberto', 'reconhecido') AND dismissed_at IS NULL "
                        "AND severity = 'critico'").fetchone()[0]
    resolved = conn.execute("SELECT * FROM alerts WHERE state = 'resolvido' AND oneshot = 0 AND "
                            "julianday(resolved_at) >= julianday(?) ORDER BY id DESC LIMIT 30", (start,)).fetchall()
    since = iso(now - timedelta(hours=24))
    jobs = {r["state"]: r["n"] for r in conn.execute(
        "SELECT state, COUNT(*) n FROM jobs WHERE julianday(COALESCE(ended_at, requested_at)) >= julianday(?) "
        "GROUP BY state", (since,))}
    tasks_open = conn.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('aberta', 'em_andamento')").fetchone()[0]
    danger = conn.execute("SELECT COUNT(*) FROM alerts WHERE kind = 'tarefa.danger' AND state IN ('aberto', "
                          "'reconhecido')").fetchone()[0]
    quota = derive.quota_overview(conn, derive.collector_states(conn, now))
    changes = conn.execute("SELECT c.env, c.kind, c.what_changed, p.slug FROM project_changes c JOIN projects p "
                           "ON p.id = c.project_id WHERE julianday(c.recorded_at) >= julianday(?) "
                           "ORDER BY c.id DESC LIMIT 10", (start,)).fetchall()
    secs = [
        {"titulo": f"Alertas abertos (info e aviso): {len(open_rows)}"
                   + (f" | críticos abertos: {crit}" if crit else ""),
         "linhas": [f"[{a['severity']}] {a['summary']}" for a in open_rows]},
        {"titulo": f"Resolvidos hoje: {len(resolved)}",
         "linhas": [f"[{a['severity']}] {a['summary']}" for a in resolved]},
        {"titulo": "Jobs nas últimas 24 h",
         "linhas": [f"{k}: {v}" for k, v in sorted(jobs.items())] or ["nenhum"]},
        {"titulo": "Tarefas", "linhas": [f"abertas ou em andamento: {tasks_open}", f"em danger: {danger}"]},
        {"titulo": "Cota", "linhas": [one_line(quota.get("reason") or "sem dado", 200)]},
        {"titulo": f"O que mudou hoje: {len(changes)}",
         "linhas": [f"{c['slug']} ({c['env']}, {c['kind']}): {one_line(c['what_changed'], 160)}" for c in changes]},
    ]
    for s in secs:
        s["titulo"] = one_line(s["titulo"], 120)
        s["linhas"] = [one_line(x, 300) for x in s["linhas"]][:30]
    summary = (f"Resumo de {day}: {len(open_rows)} alerta(s) aberto(s), {len(resolved)} resolvido(s) hoje, "
               f"{sum(jobs.values())} job(s) em 24 h")
    return {"day": day, "summary": summary, "secoes": secs}


def daily_summary_action(conn: sqlite3.Connection, *, now: datetime, timezone: str,
                         routine_id: Optional[int] = None) -> dict:
    """Ação `resumo_diario`: grava o resumo como alerta `info` de evento único e enfileira as entregas dos canais
    do resumo. Idempotente: um resumo por dia local (rodar de novo no mesmo dia não duplica)."""
    content = build_daily_summary(conn, now, timezone)
    settings = get_settings(conn, now)
    fp = f"resumo.diario:{content['day']}"
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute("SELECT id FROM alerts WHERE fingerprint = ?", (fp,)).fetchone()
        if existing is None:
            a = _insert_alert(conn, "resumo.diario", Finding(fp, "resumo.diario", "info", content["summary"],
                                                             detail={"secoes": content["secoes"]},
                                                             routine_id=routine_id), now, settings)
            aid, created = a["id"], True
        else:
            aid, created = existing["id"], False
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return {"alert_id": aid, "created_summary": created, "day": content["day"]}
