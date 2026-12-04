"""Coletor `rede`: Tailscale (retrato do host) e sondas de saída definidas pelo usuário (`net_targets`).

Só mede e lê. Nenhum handler HTTP executa sondagem; quem sonda é este coletor, em processo separado.

- Tailscale: lê `tailscale.json` do retrato do host (gravado pelo root, só campos seguros e reduzidos). O coletor
  confere de novo cada campo (enum, regex, inteiros de verdade) e descarta o resto: nunca IP, chave nem nome de peer.
  Retrato ausente ou velho não gera linha (o dado envelhece e vira "desatualizado" na API); retrato inválido gera
  linha `ok=0`.
- tcp: resolve o nome uma vez, recusa se QUALQUER endereço for loopback/link-local/reservado (DNS rebinding),
  conecta no IP já validado (sem nova resolução), mede só o tempo do connect e fecha. Não envia nada.
- dns: resolve o nome e mede o tempo. Resposta que não é lista de IPs vira erro ("DNS que devolve lixo").
- Cada sonda roda em thread daemon com limite de tempo; o coletor inteiro para em `DEADLINE_S`. `getaddrinfo` não
  tem timeout próprio, por isso a resolução também roda numa thread limitada.
- Erro gravado é sempre uma categoria fixa ("conexão recusada", "tempo esgotado"...), nunca o texto da exceção
  (que poderia trazer endereço IP).

`sources`: `tailscale_snapshot` (callable -> texto), `net_resolve(host) -> lista`, `net_connect(ip, port, timeout)`,
`net_allow_local` (só testes: permite loopback, para usar servidor falso local), `net_target_id` (mede só esse alvo).
"""

from __future__ import annotations

import errno
import ipaddress
import json
import os
import re
import socket
import sqlite3
import threading
import time
from datetime import datetime
from typing import Callable, Optional

from server import netreg
from server.collectors import CollectResult, iso
from server.collectors._util import read_snapshot
from server.config import host_snapshot_dir

TCP_TIMEOUT = 3.0
DNS_TIMEOUT = 3.0
TARGET_HARD_S = 8.0          # teto por alvo (resolução + connect + folga)
DEADLINE_S = 30.0            # o executor corta o coletor em 60 s
MAX_ANSWERS = 64
SNAPSHOT_FILE = "tailscale.json"
BACKEND_STATES = frozenset({"Running", "Stopped", "Starting", "NeedsLogin", "NeedsMachineAuth", "NoState"})
_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
MAX_PEERS = 100_000


def _int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def parse_tailscale(text: str) -> dict:
    """Só os campos permitidos, validados. Levanta ValueError se o retrato não serve."""
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("retrato não é JSON") from None
    if not isinstance(raw, dict):
        raise ValueError("retrato não é um objeto")
    state, online, host, total, up = (raw.get("backend_state"), raw.get("self_online"), raw.get("hostname"),
                                      raw.get("peers_total"), raw.get("peers_online"))
    if not isinstance(state, str) or state not in BACKEND_STATES:
        raise ValueError("backend_state fora da lista")
    if not isinstance(online, bool):
        raise ValueError("self_online inválido")
    if not isinstance(host, str) or not _HOSTNAME_RE.match(host):
        raise ValueError("hostname inválido")
    if not (_int(total) and _int(up) and 0 <= up <= total <= MAX_PEERS):
        raise ValueError("contagem de peers inválida")
    return {"backend_state": state, "self_online": online, "hostname": host, "peers_total": total,
            "peers_online": up}


def _read_tailscale(sources: dict) -> str:
    reader: Optional[Callable[[], str]] = sources.get("tailscale_snapshot")
    if reader is not None:
        return reader()
    snap = host_snapshot_dir()
    if not snap:
        raise FileNotFoundError("sem pasta de retrato")
    return read_snapshot(os.path.join(snap, SNAPSHOT_FILE))


# ---------------------------------------------------------------- sondas

def _bounded(fn: Callable[[], object], timeout: float):
    """Roda `fn` numa thread daemon; levanta TimeoutError se passar do tempo. Repassa a exceção de `fn`."""
    box: list = []

    def run() -> None:
        try:
            box.append((True, fn()))
        except BaseException as exc:  # noqa: BLE001 - repassada ao chamador
            box.append((False, exc))

    th = threading.Thread(target=run, daemon=True, name="net-probe-io")
    th.start()
    th.join(timeout)
    if not box:
        raise TimeoutError("tempo esgotado")
    ok, val = box[0]
    if ok:
        return val
    raise val


def _real_resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(i[4][0] for i in infos))


def _real_connect(ip: str, port: int, timeout: float) -> None:
    sock = socket.create_connection((ip, port), timeout)      # sem enviar nada: só mede o aperto de mão
    sock.close()


def _category(exc: BaseException) -> str:
    """Categoria fixa do erro; nunca o texto da exceção (pode trazer IP)."""
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "tempo esgotado"
    if isinstance(exc, ConnectionRefusedError):
        return "conexão recusada"
    if isinstance(exc, socket.gaierror):
        return "nome não resolve"
    if isinstance(exc, OSError) and exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return "sem rota"
    if isinstance(exc, OSError) and exc.errno in (errno.ECONNRESET, errno.ECONNABORTED):
        return "conexão encerrada"
    if isinstance(exc, _Refused):
        return str(exc)
    return f"falha de rede ({type(exc).__name__})"


class _Refused(Exception):
    """Recusa por política (mensagem fixa, sem dado de rede)."""


def _answers(raw: object) -> list[str]:
    """Valida a resposta do resolvedor: lista de 1..64 IPs válidos. Qualquer outra coisa é lixo."""
    if not isinstance(raw, (list, tuple)) or not raw:
        raise _Refused("resposta de DNS vazia ou inválida")
    if len(raw) > MAX_ANSWERS:
        raise _Refused("resposta de DNS grande demais")
    out = []
    for item in raw:
        if not isinstance(item, str) or len(item) > 64:
            raise _Refused("resposta de DNS inválida")
        try:
            ipaddress.ip_address(item.split("%")[0])
        except ValueError:
            raise _Refused("resposta de DNS inválida") from None
        out.append(item)
    return out


def probe(target: sqlite3.Row, sources: dict) -> tuple[int, Optional[int], Optional[str]]:
    """Mede um alvo. Devolve (ok, latency_ms, error). Nunca levanta."""
    resolve = sources.get("net_resolve") or _real_resolve
    connect = sources.get("net_connect") or _real_connect
    allow_local = bool(sources.get("net_allow_local"))
    host, kind = target["host"], target["kind"]
    try:
        if kind == "dns":
            t0 = time.monotonic()
            _answers(_bounded(lambda: resolve(host), DNS_TIMEOUT))
            return 1, int((time.monotonic() - t0) * 1000), None
        try:
            ipaddress.ip_address(host)
            ips = [host]
        except ValueError:
            ips = _answers(_bounded(lambda: resolve(host), DNS_TIMEOUT))
        if not allow_local and any(netreg.forbidden_ip(ip) for ip in ips):
            return 0, None, "resolve para endereço local (recusado)"
        port = int(target["port"])
        deadline = time.monotonic() + TCP_TIMEOUT
        last: Optional[BaseException] = None
        for ip in ips[:4]:
            left = deadline - time.monotonic()
            if left <= 0:
                last = TimeoutError()
                break
            t0 = time.monotonic()
            try:
                _bounded(lambda ip=ip, left=left: connect(ip, port, left), left + 0.5)
                return 1, int((time.monotonic() - t0) * 1000), None
            except (OSError, TimeoutError) as exc:
                last = exc
        return 0, None, _category(last or TimeoutError())
    except _Refused as exc:
        return 0, None, str(exc)
    except Exception as exc:  # noqa: BLE001 - uma sonda nunca derruba o coletor
        return 0, None, _category(exc)


def probe_all(targets: list[sqlite3.Row], sources: dict) -> dict[int, tuple[int, Optional[int], Optional[str]]]:
    """Todas as sondas em paralelo (threads daemon), com teto por alvo e teto geral."""
    results: dict[int, tuple] = {}
    threads = []
    for t in targets:
        def work(t=t) -> None:
            results[t["id"]] = probe(t, sources)

        th = threading.Thread(target=work, daemon=True, name=f"net-probe-{t['id']}")
        th.start()
        threads.append((t, th))
    start = time.monotonic()
    for t, th in threads:
        left = min(TARGET_HARD_S, DEADLINE_S - (time.monotonic() - start))
        th.join(max(0.0, left))
    return {t["id"]: results.get(t["id"], (0, None, "tempo esgotado")) for t, _ in threads}


# ---------------------------------------------------------------- gravação

def _store(conn: sqlite3.Connection, target_id: Optional[int], ts: str, ok: int, latency: Optional[int],
           error: Optional[str], detail: Optional[dict]) -> None:
    """Uma linha por (alvo, ts): o pedido de check e o ciclo no mesmo segundo não duplicam."""
    det = json.dumps(detail, sort_keys=True) if detail is not None else None
    row = conn.execute("SELECT id FROM net_samples WHERE target_id IS ? AND ts = ? ORDER BY id DESC LIMIT 1",
                       (target_id, ts)).fetchone()
    if row is not None:
        conn.execute("UPDATE net_samples SET ok = ?, latency_ms = ?, error = ?, detail = ? WHERE id = ?",
                     (ok, latency, error, det, row["id"]))
    else:
        conn.execute("INSERT INTO net_samples (target_id, ts, ok, latency_ms, error, detail) VALUES (?,?,?,?,?,?)",
                     (target_id, ts, ok, latency, error, det))


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    only = sources.get("net_target_id")
    ts = iso(now)
    res = CollectResult()
    if only is not None:
        row = conn.execute("SELECT * FROM net_targets WHERE id = ?", (only,)).fetchone()
        if row is None:
            return CollectResult(status="failed", error="alvo não registrado")
        if not row["enabled"]:
            return CollectResult(status="failed", error="alvo desligado")
        targets = [row]
    else:
        targets = conn.execute("SELECT * FROM net_targets WHERE enabled = 1 ORDER BY id").fetchall()
    results = probe_all(targets, sources) if targets else {}
    bad = 0
    for t in targets:
        ok, latency, error = results[t["id"]]
        _store(conn, t["id"], ts, ok, latency, error, None)
        res.items += 1
        bad += 0 if ok else 1
    ts_state: Optional[str] = None
    if only is None:
        try:
            info = parse_tailscale(_read_tailscale(sources))
        except (OSError, TimeoutError):
            res.warnings.append("tailscale: retrato ausente ou velho")
        except ValueError as exc:
            _store(conn, None, ts, 0, None, f"retrato do tailscale inválido ({exc})"[:200], None)
            res.items += 1
            res.warnings.append("tailscale: retrato inválido")
        else:
            up = info["backend_state"] == "Running" and info["self_online"]
            _store(conn, None, ts, 1 if up else 0, None, None, info)
            res.items += 1
            ts_state = info["backend_state"]
    conn.commit()
    if bad:
        res.warnings.append(f"{bad} sonda(s) sem resposta")
    if res.items == 0:
        return CollectResult(status="unavailable", error="sem alvos e sem retrato do Tailscale",
                             warnings=res.warnings, detail={"targets": 0})
    res.detail = {"targets": len(targets), "failed": bad, "tailscale": ts_state}
    return res
