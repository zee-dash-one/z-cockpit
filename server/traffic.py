"""Tráfego de rede por interface: leitura dos contadores, anel em memória e taxas.

Só números agregados de bytes (`/sys/class/net/<if>/statistics/{rx,tx}_bytes`): nenhum IP, nome de peer ou destino.
Ler arquivo de /sys não é executar comando. Nenhum handler HTTP lê /sys: quem lê é o amostrador (thread do processo da
API, 5 s) e o coletor `trafego` (60 s, processo do timer).

Convenção de unidade: `rx_bps`/`tx_bps` são **bytes por segundo** (o nome vem do contrato da rota); a faixa do
usuário (`traffic.out_*_mbps`) é em **megabits por segundo**: Mbps = bytes/s * 8 / 1e6.

Custo: por tick, 2 leituras de arquivo minúsculo por interface (2 interfaces = 4 `open`/`read`), sem alocação relevante;
anel de 720 pontos por interface (1 h a 5 s) = ~60 KB com 2 interfaces. Sem escrita em disco.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("z-cockpit.traffic")

SETTINGS_KEY = "traffic_interfaces"
NAME_RE = re.compile(r"^[a-z0-9_.-]{1,15}$")
DENY_RE = re.compile(r"^(lo|docker0|br-.*|veth.*)$")
TAILSCALE = "tailscale0"
MAX_IFACES = 8
INTERVAL_S = 5
RING_POINTS = 720              # 1 h a 5 s
GAP_FACTOR = 3                 # dt acima de 3x o intervalo vira lacuna
MAX_COUNTER = 2 ** 64
SYS_NET = "/sys/class/net"
WINDOWS_RING = {"15m": 900, "1h": 3600}
WINDOWS_DB = {"24h": 86400, "7d": 7 * 86400}
BUCKET_S = {"24h": 60, "7d": 600}   # 7 d: 10 min por ponto (1008 pontos) para o gráfico ficar leve
DB_INTERVAL_S = 60


def sys_root() -> Path:
    return Path(os.environ.get("COCKPIT_SYS_NET", SYS_NET))


def valid_name(name: object) -> bool:
    """Nome de interface aceito: regex fixa, sem `/`, `..` ou espaço, e fora da lista de recusa (lo, docker0, br-*, veth*)."""
    return isinstance(name, str) and NAME_RE.fullmatch(name) is not None and not DENY_RE.match(name) \
        and name not in (".", "..")


def _read_int(path: Path) -> Optional[int]:
    try:
        text = path.read_text(encoding="ascii")[:32].strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not text.isascii() or not text.isdigit():
        return None
    n = int(text)
    return n if n < MAX_COUNTER else None


def read_counters(name: str, root: Optional[Path] = None) -> Optional[tuple[int, int]]:
    """(rx_bytes, tx_bytes) ou None se o nome é inválido, a interface não existe ou a leitura falha."""
    if not valid_name(name):
        return None
    base = (root or sys_root()) / name / "statistics"
    rx, tx = _read_int(base / "rx_bytes"), _read_int(base / "tx_bytes")
    return None if rx is None or tx is None else (rx, tx)


def exists(name: str, root: Optional[Path] = None) -> bool:
    return valid_name(name) and (root or sys_root()).joinpath(name, "statistics").is_dir()


def kind_of(name: str, root: Optional[Path] = None) -> str:
    if name.startswith("tailscale"):
        return "tailscale"
    return "physical" if (root or sys_root()).joinpath(name, "device").exists() else "other"


def label_of(name: str, kind: str) -> str:
    return {"physical": f"Física ({name})", "tailscale": f"Tailscale ({name})"}.get(kind, name)


def default_names(root: Optional[Path] = None) -> list[str]:
    """Interfaces físicas (com `device`) e tailscale0, nessa ordem; ignora lo, docker0, br-* e veth*."""
    root = root or sys_root()
    try:
        entries = sorted(p.name for p in root.iterdir())
    except OSError:
        return []
    phys = [n for n in entries if valid_name(n) and (root / n / "device").exists() and exists(n, root)]
    ts = [TAILSCALE] if exists(TAILSCALE, root) else []
    return (phys + ts)[:MAX_IFACES]


def configured_names(conn: sqlite3.Connection, root: Optional[Path] = None) -> list[str]:
    """Lista salva em `ui_settings` (chave `traffic_interfaces`) ou o padrão; só nomes válidos que existem."""
    saved = saved_names(conn)
    if saved is None:
        return default_names(root)
    return [n for n in saved if exists(n, root)][:MAX_IFACES]


def saved_names(conn: sqlite3.Connection) -> Optional[list[str]]:
    row = conn.execute("SELECT value_json FROM ui_settings WHERE key = ?", (SETTINGS_KEY,)).fetchone()
    if row is None:
        return None
    try:
        names = json.loads(row["value_json"])["interfaces"]
        if isinstance(names, list) and all(valid_name(n) for n in names) and len(set(names)) == len(names):
            return names[:MAX_IFACES]
    except (ValueError, KeyError, TypeError):
        pass
    log.warning("lista de interfaces de tráfego salva está inválida; usando o padrão")
    return None


# ---------------------------------------------------------------- taxas (puras)

def rate(prev: tuple[float, int, int], cur: tuple[float, int, int], interval_s: float) -> Optional[tuple[float, float]]:
    """(rx_bps, tx_bps) entre duas leituras (ts, rx, tx); None se não vale ponto.

    Não vale: dt <= 0 (relógio voltou), dt > 3x o intervalo (lacuna) ou contador que diminuiu (reinício da interface
    ou do kernel): nunca gera um pico falso.
    """
    dt = cur[0] - prev[0]
    if dt <= 0 or dt > GAP_FACTOR * interval_s:
        return None
    if cur[1] < prev[1] or cur[2] < prev[2]:
        return None
    return (cur[1] - prev[1]) / dt, (cur[2] - prev[2]) / dt


class Ring:
    """Anel de pontos de uma interface. `ingest` recebe cada leitura; falha de leitura usa `fail`."""

    def __init__(self, interval_s: float = INTERVAL_S, size: int = RING_POINTS):
        self.interval_s = interval_s
        self.points: deque = deque(maxlen=size)   # (ts, rx_bps, tx_bps)
        self.last: Optional[tuple[float, int, int]] = None
        self.unavailable = False

    def ingest(self, ts: float, rx: int, tx: int) -> None:
        cur = (ts, rx, tx)
        prev, self.last, self.unavailable = self.last, cur, False
        if prev is None:
            return
        r = rate(prev, cur, self.interval_s)
        if r is not None:
            self.points.append((ts, r[0], r[1]))

    def fail(self) -> None:
        """Leitura falhou: ponto ausente e estado `unavailable`; nunca zero fingido. A próxima leitura recomeça."""
        self.last = None
        self.unavailable = True


class Sampler:
    """Thread do processo da API: lê os contadores a cada `interval_s` e mantém um anel por interface."""

    def __init__(self, names_fn: Callable[[], list[str]], *, interval_s: float = INTERVAL_S, root: Optional[Path] = None,
                 clock: Callable[[], float] = time.time, refresh_names_s: float = 60):
        self.names_fn, self.interval_s, self.root, self.clock = names_fn, interval_s, root, clock
        self.refresh_names_s = refresh_names_s
        self.rings: dict[str, Ring] = {}
        self.names: list[str] = []
        self._names_at = float("-inf")
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def tick(self) -> None:
        now = self.clock()
        if now - self._names_at >= self.refresh_names_s or now < self._names_at:
            try:
                names = [n for n in self.names_fn() if valid_name(n)][:MAX_IFACES]
            except Exception:  # noqa: BLE001 - lista indisponível: mantém a anterior
                log.warning("não consegui ler a lista de interfaces de tráfego")
                names = self.names
            self._names_at = now
            with self.lock:
                self.names = names
                for n in list(self.rings):
                    if n not in names:
                        del self.rings[n]
        for n in self.names:
            c = read_counters(n, self.root)
            with self.lock:
                ring = self.rings.setdefault(n, Ring(self.interval_s))
                if c is None:
                    ring.fail()
                else:
                    ring.ingest(now, c[0], c[1])

    def snapshot(self) -> dict[str, dict]:
        """Cópia segura para a rota: {nome: {points, unavailable}}."""
        with self.lock:
            return {n: {"points": list(r.points), "unavailable": r.unavailable} for n, r in self.rings.items()}

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - o amostrador nunca derruba a API
                log.exception("falha no amostrador de tráfego")
            self._stop.wait(self.interval_s)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="traffic-sampler")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None


SAMPLER: Optional[Sampler] = None


def sampler_enabled() -> bool:
    return os.environ.get("COCKPIT_TRAFFIC_SAMPLER", "1") != "0"


def start_sampler(names_fn: Callable[[], list[str]], **kw) -> Optional[Sampler]:
    global SAMPLER
    if not sampler_enabled():
        return None
    SAMPLER = Sampler(names_fn, **kw)
    SAMPLER.start()
    return SAMPLER


def stop_sampler() -> None:
    global SAMPLER
    if SAMPLER is not None:
        SAMPLER.stop()
        SAMPLER = None


# ---------------------------------------------------------------- histórico no banco

def series_from_rows(rows: list[tuple[float, int, int]], bucket_s: int, interval_s: float = DB_INTERVAL_S) -> list[tuple]:
    """Linhas (ts epoch, rx, tx) ordenadas -> pontos (ts, rx_bps, tx_bps) agregados por balde.

    Cada par vizinho válido (ver `rate`) contribui com bytes e dt; o balde é Δbytes totais / dt total.
    Par inválido (reinício, lacuna) não contribui: o balde some ou fica só com os pares bons.
    """
    acc: dict[int, list[float]] = {}
    for prev, cur in zip(rows, rows[1:]):
        if rate(prev, cur, interval_s) is None:
            continue
        b = int(cur[0] // bucket_s) * bucket_s
        a = acc.setdefault(b, [0.0, 0.0, 0.0])
        a[0] += cur[1] - prev[1]
        a[1] += cur[2] - prev[2]
        a[2] += cur[0] - prev[0]
    return [(b + bucket_s, a[0] / a[2], a[1] / a[2]) for b, a in sorted(acc.items()) if a[2] > 0]


def to_mbps(bytes_per_s: float) -> float:
    return bytes_per_s * 8 / 1e6
