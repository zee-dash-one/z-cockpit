"""Configuração do serviço, lida de variáveis de ambiente (em produção: /etc/z-cockpit/cockpit.env)."""

from __future__ import annotations

import os


def readonly() -> bool:
    """Escrita desligada por padrão até a autenticação de agentes e do Hil existir."""
    return os.environ.get("COCKPIT_READONLY", "1") != "0"


def env_path(name: str) -> str | None:
    """Caminho vindo do ambiente, ou None se a variável não existir ou estiver vazia."""
    value = os.environ.get(name, "").strip()
    return value or None


# Fontes dos coletores (todas opcionais; sem elas o coletor responde "unavailable").
AGENT_CONTROL_DEFAULT = "/opt/data/MALICE/scripts/agent-control.sh"
RATE_LIMITER_DEFAULT = "/opt/data/MALICE/scripts/rate-limiter.sh"


def host_snapshot_dir() -> str | None:
    """Pasta com o retrato do host gravado por uma unidade root (docker ps e status de cotas).

    Quando definida, os coletores docker e quotas leem os arquivos daqui em vez de executar
    comandos que exigiriam o grupo docker ou acesso aos scripts privados da MALICE.
    """
    return env_path("COCKPIT_HOST_SNAPSHOT_DIR")


def agent_control_path() -> str:
    return env_path("COCKPIT_AGENT_CONTROL") or AGENT_CONTROL_DEFAULT


def rate_limiter_path() -> str:
    return env_path("COCKPIT_RATE_LIMITER") or RATE_LIMITER_DEFAULT


def backup_dir() -> str | None:
    return env_path("COCKPIT_BACKUP_DIR")


WWW_DEFAULT = "/opt/data/z-cockpit/www"


def www_dir() -> str:
    """Diretório publicado pelo nginx em /cockpit/ (casca, app e snapshot.json)."""
    return env_path("COCKPIT_WWW") or WWW_DEFAULT


ZLAB_SNAPSHOT_DEFAULT = "http://127.0.0.1:9087/snapshot"


def zlab_snapshot_url() -> str:
    """URL do /snapshot do zlab-dashboard. Fixa no servidor; o coletor só aceita loopback."""
    return env_path("COCKPIT_ZLAB_SNAPSHOT_URL") or ZLAB_SNAPSHOT_DEFAULT


def notifications_db() -> str | None:
    return env_path("COCKPIT_NOTIFICATIONS_DB")


def docker_map() -> dict[str, str]:
    """Mapa projeto -> container. COCKPIT_DOCKER_MAP='slug=container,...' ou COCKPIT_DOCKER_MAP_FILE (JSON)."""
    import json

    out: dict[str, str] = {}
    f = env_path("COCKPIT_DOCKER_MAP_FILE")
    if f:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                out.update({str(k): str(v) for k, v in data.items() if isinstance(v, str)})
        except (OSError, ValueError):
            pass
    for pair in (env_path("COCKPIT_DOCKER_MAP") or "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------- jobs e runner (tarefa 03)

PRODUCER_TOKEN_DEFAULT = "/opt/data/z-cockpit/producer.token"
JOB_LOG_DIR_DEFAULT = "/opt/data/z-cockpit/logs"
JOB_TARGETS_DEFAULT = "/etc/z-cockpit/job-targets.json"
AGENT_FALLBACK_DEFAULT = "/opt/data/MALICE/scripts/agent-fallback.sh"
SYSTEMCTL_DEFAULT = "/usr/bin/systemctl"

# Timeout (segundos) por kind. Sobrescreve com COCKPIT_JOB_TIMEOUT_<KIND>.
JOB_TIMEOUTS = {"script": 600, "run_agent": 900, "deploy": 300, "restart_service": 60, "backup": 3600, "docs_write": 120}


def producer_token_file() -> str:
    return env_path("COCKPIT_PRODUCER_TOKEN_FILE") or PRODUCER_TOKEN_DEFAULT


def job_log_dir() -> str:
    return env_path("COCKPIT_JOB_LOG_DIR") or JOB_LOG_DIR_DEFAULT


def job_targets_file() -> str:
    return env_path("COCKPIT_JOB_TARGETS_FILE") or JOB_TARGETS_DEFAULT


OPENCODE_DEFAULT = "/home/melchior/.opencode/bin/opencode"


def opencode_path() -> str:
    return env_path("COCKPIT_OPENCODE") or OPENCODE_DEFAULT


# OpenCode usa o serviço de fundo compartilhado, modelo fixo e chamadas serializadas e espaçadas.
OPENCODE_MODEL_DEFAULT = "opencode/hy4-flash-free"
OPENCODE_INTERVAL_DEFAULT = 12.0   # segundos mínimos entre o fim de uma chamada e o início da próxima
OPENCODE_BACKOFF_429_DEFAULT = (20.0, 40.0, 60.0)   # esperas antes de retentar o 429 do free tier
OPENCODE_PACE_FILE_DEFAULT = "/opt/data/z-cockpit/opencode-pace.lock"


def opencode_models() -> list[str]:
    """Modelo configurado para o OpenCode; lista mantém o contrato do cadastro, sem fallback."""
    raw = env_path("COCKPIT_OPENCODE_MODELS") or OPENCODE_MODEL_DEFAULT
    models = [m.strip() for m in raw.split(",") if m.strip()]
    return models[:1]


def opencode_interval() -> float:
    raw = env_path("COCKPIT_OPENCODE_INTERVAL")
    return float(raw) if raw else OPENCODE_INTERVAL_DEFAULT


def opencode_backoff_429() -> tuple[float, ...]:
    raw = env_path("COCKPIT_OPENCODE_BACKOFF")
    if not raw:
        return OPENCODE_BACKOFF_429_DEFAULT
    return tuple(float(x.strip()) for x in raw.split(",") if x.strip())


def opencode_pace_file() -> str:
    return env_path("COCKPIT_OPENCODE_PACE_FILE") or OPENCODE_PACE_FILE_DEFAULT


def docker_path() -> str:
    return env_path("COCKPIT_DOCKER") or "/usr/bin/docker"


def program_path(name: str) -> str:
    """Programa chamado direto quando o agente tem modelo ou esforço (COCKPIT_CLAUDE, COCKPIT_CODEX etc.)."""
    default = "/usr/local/bin/codex" if name == "codex" else f"/home/melchior/.local/bin/{name}"
    return env_path(f"COCKPIT_{name.upper()}") or default


def grok_path() -> str:
    return env_path("COCKPIT_GROK") or "/home/melchior/.local/bin/grok"


def malice_container() -> str:
    return env_path("COCKPIT_MALICE_CONTAINER") or "malice-hermes"


def malice_hermes() -> str:
    return env_path("COCKPIT_MALICE_HERMES") or "/opt/hermes/.venv/bin/hermes"


def malice_ssh() -> str:
    """Como a MALICE, de dentro do container dela, chega ao servidor."""
    return env_path("COCKPIT_MALICE_SSH") or "usuario@servidor.local"


def agent_fallback_path() -> str:
    return env_path("COCKPIT_AGENT_FALLBACK") or AGENT_FALLBACK_DEFAULT


def systemctl_path() -> str:
    return env_path("COCKPIT_SYSTEMCTL") or SYSTEMCTL_DEFAULT


REPOS_BASE_DEFAULT = "/data/git/z-one"


def repos_base() -> str:
    """Pasta-base dos repositórios: o projeto `slug` fica em `<base>/<slug>` (cwd do agente despachado)."""
    return env_path("COCKPIT_REPOS_BASE") or REPOS_BASE_DEFAULT


def job_timeout(kind: str) -> float:
    raw = env_path(f"COCKPIT_JOB_TIMEOUT_{kind.upper()}")
    if raw:
        try:
            return max(0.1, min(float(raw), 7200.0))
        except ValueError:
            pass
    return float(JOB_TIMEOUTS[kind])


# Um script de rotina que passou do limite volta com mais tempo: cada nova tentativa ganha metade do limite inicial.
# Teto abaixo do TimeoutStartSec=3900 de z-cockpit-script-runner.service: quem encerra o script é o runner, não o systemd.
SCRIPT_TIMEOUT_MAX = 3600


def script_timeout(attempt: int = 1) -> float:
    """Segundos de um script na tentativa `attempt` (1 = primeira): 100%, 150%, 200%... do limite, até o teto."""
    return min(job_timeout("script") * (1 + 0.5 * (max(1, attempt) - 1)), float(SCRIPT_TIMEOUT_MAX))


def agent_dispatch_daily() -> int:
    """Quantas vezes por dia agentes podem despachar a mesma tarefa. O Hil não tem esse limite."""
    raw = os.environ.get("COCKPIT_AGENT_DISPATCH_DAILY", "").strip()
    return int(raw) if raw.isdigit() and 1 <= int(raw) <= 100 else 5


# Limite de um job run_agent por nível. O sênior faz trabalho longo (treino, build, testes grandes) e precisa de mais
# tempo que o júnior. Teto abaixo do TimeoutStartSec=3900 de z-cockpit-agent-runner@.service: o runner precisa de folga
# para matar o agente, gravar o log e o relatório antes que o systemd mate o próprio runner.
AGENT_TIMEOUTS = {"junior": 900, "padrao": 1800, "senior": 3600}
AGENT_TIMEOUT_MAX = 3840
_LEGACY_TIER = {"light": "junior", "heavy": "senior"}


def agent_timeout(tier: str | None) -> float:
    """Segundos de um run_agent no nível. Ordem: COCKPIT_JOB_TIMEOUT_RUN_AGENT_<NIVEL>, COCKPIT_JOB_TIMEOUT_RUN_AGENT, padrão."""
    norm = _LEGACY_TIER.get(tier or "", tier or "padrao")
    if norm not in AGENT_TIMEOUTS:
        norm = "padrao"
    for name in (f"COCKPIT_JOB_TIMEOUT_RUN_AGENT_{norm.upper()}", "COCKPIT_JOB_TIMEOUT_RUN_AGENT"):
        raw = env_path(name)
        if raw:
            try:
                return max(0.1, min(float(raw), float(AGENT_TIMEOUT_MAX)))
            except ValueError:
                pass
    return float(AGENT_TIMEOUTS[norm])


# ---------------------------------------------------------------- cofre (zvault, fase 3)

ZVAULT_SOCKET_DEFAULT = "/run/z-vault/broker.sock"


def zvault_token_file() -> str | None:
    """Arquivo com o consumer_token do zvault (base64, 0400 do usuário do serviço). Sem ele: cofre não configurado.

    O token nunca vai para o banco, resposta, log ou variável de ambiente; é relido a cada uso.
    """
    return env_path("COCKPIT_ZVAULT_TOKEN_FILE")


def zvault_socket() -> str:
    return env_path("COCKPIT_ZVAULT_SOCKET") or ZVAULT_SOCKET_DEFAULT


CHANNEL_SECRETS_DEFAULT = "/etc/z-cockpit/channel-secrets"


def channel_secrets_dir() -> str:
    """Pasta dos segredos de canal guardados em arquivo (referência z-file://), só do usuário do serviço."""
    return env_path("COCKPIT_CHANNEL_SECRETS_DIR") or CHANNEL_SECRETS_DEFAULT


SCRIPT_CANDIDATES_DEFAULT = "/opt/data/z-cockpit/script-candidates.json"


def script_candidates_path() -> str:
    """Inventário de scripts dos projetos, gerado por tools/build-script-candidates.py. Nunca vai para o Git."""
    return env_path("COCKPIT_SCRIPT_CANDIDATES") or SCRIPT_CANDIDATES_DEFAULT


SCRIPT_CATALOG_DEFAULT = "/opt/data/z-cockpit/script-catalog.json"


def script_catalog_path() -> str:
    """Metadados mantidos à mão dos scripts de outros projetos. Nunca vai para o Git."""
    return env_path("COCKPIT_SCRIPT_CATALOG") or SCRIPT_CATALOG_DEFAULT
