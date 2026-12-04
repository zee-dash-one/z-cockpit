"""Turbo Watcher: amostrador rápido (200 ms) sob demanda, com concessão ("lease").

A rota `GET /api/infra/turbo` liga ou renova uma concessão de `LEASE_S` segundos. Só enquanto ela está ativa a thread
lê `/sys/class/net/<if>/statistics`, `/proc/stat` e `/proc/meminfo` a cada 200 ms e guarda um anel em memória de
`RING_POINTS` pontos (1500 = 5 min), separado do anel de 5 s do amostrador normal.

CPU: a média de uma janela de 200 ms é ruidosa (o defeito 92% vs 14% do btop no zlab-dashboard). Por isso o ponto de CPU,
publicado a cada 200 ms, é a diferença de /proc/stat entre a leitura atual e a de ~1 s atrás (janela deslizante de 1 s).
Janela ainda não cheia (< 0,75 s, logo depois de acordar), delta zero ou contador que diminuiu = `None` (lacuna).
Tráfego: taxa entre duas leituras vizinhas de 200 ms (contador de bytes, descarte de reset e de dt anormal). Memória lida
a cada tick (MemAvailable é barato). Sem concessão a thread dorme bloqueada num
`Event` (custo zero: nenhuma leitura, nenhum timer). Várias abas compartilham a mesma concessão e o mesmo anel.

Reusa as leituras e validações de `server.traffic` (regex de nome, `rate`, `cpu_rate`, `parse_*`). Só arquivo, nenhum
comando; nenhum handler HTTP lê /sys ou /proc: quem lê é esta thread. Sem escrita em disco, sem banco.
Falha de leitura vira `None` no ponto (lacuna) e `unavailable` no estado: nunca zero inventado.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

from server import traffic

log = logging.getLogger("z-cockpit.turbo")

INTERVAL_S = 0.2
LEASE_S = 15.0
RING_POINTS = 1500         # 5 min a 200 ms
CPU_WINDOW_S = 1.0         # janela deslizante da CPU
CPU_MIN_WINDOW_S = 0.75    # abaixo disso a janela não está cheia: sem ponto
MAX_POINTS_PER_REPLY = 1500


class TurboSampler:
    def __init__(self, names_fn: Callable[[], list[str]], *, root: Optional[Path] = None,
                 clock: Callable[[], float] = time.time, interval_s: float = INTERVAL_S, lease_s: float = LEASE_S,
                 size: int = RING_POINTS, refresh_names_s: float = 60):
        self.names_fn, self.root, self.clock = names_fn, root, clock
        self.interval_s, self.lease_s, self.refresh_names_s = interval_s, lease_s, refresh_names_s
        self.frames: deque = deque(maxlen=size)   # (ts, {nome: (rx_bps, tx_bps) | None}, cpu | None, mem | None)
        self.names: list[str] = []
        self.kinds: dict[str, str] = {}
        self._names_at = float("-inf")
        self.deadline = float("-inf")
        self.ticks = 0
        self.state = {"ifaces": {}, "cpu": "ok", "mem": "ok"}
        self._last: dict[str, tuple[float, int, int]] = {}
        self._cpu_hist: deque = deque(maxlen=int(CPU_WINDOW_S / interval_s) + 6)   # (ts, total, idle)
        self.lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ---- concessão
    def renew(self) -> None:
        with self.lock:
            self.deadline = self.clock() + self.lease_s
        self._wake.set()

    def leased(self) -> bool:
        return self.clock() < self.deadline

    # ---- amostragem
    def _refresh_names(self, now: float) -> None:
        if now - self._names_at < self.refresh_names_s and now >= self._names_at:
            return
        try:
            names = [n for n in self.names_fn() if traffic.valid_name(n)][:traffic.MAX_IFACES]
        except Exception:  # noqa: BLE001 - lista indisponível: mantém a anterior
            log.warning("turbo: não consegui ler a lista de interfaces")
            names = self.names
        self._names_at = now
        kinds = {n: traffic.kind_of(n, self.root) for n in names}
        with self.lock:
            self.names, self.kinds = names, kinds
            for n in list(self._last):
                if n not in names:
                    del self._last[n]

    def tick(self) -> None:
        """Uma leitura. Só roda com concessão ativa (quem chama garante); `_run` e os testes chamam direto."""
        now = self.clock()
        self._refresh_names(now)
        ifaces: dict[str, Optional[tuple[float, float]]] = {}
        states: dict[str, str] = {}
        for n in self.names:
            c = traffic.read_counters(n, self.root)
            if c is None:
                self._last.pop(n, None)
                ifaces[n], states[n] = None, "unavailable"
                continue
            cur, prev = (now, c[0], c[1]), self._last.get(n)
            self._last[n] = cur
            ifaces[n], states[n] = (traffic.rate(prev, cur, self.interval_s) if prev else None), "ok"
        pr = traffic.proc_root()
        text = traffic._read_text(pr / "stat")
        cs = traffic.parse_cpu_stat(text) if text is not None else None
        cpu: Optional[float] = None
        cpu_state = "ok"
        if cs is None:
            self._cpu_hist.clear()
            cpu_state = "unavailable"
        else:
            cur = (now, cs[0], cs[1])
            cpu = self._cpu_window(cur)
            self._cpu_hist.append(cur)
        mtext = traffic._read_text(pr / "meminfo")
        m = traffic.parse_meminfo(mtext) if mtext is not None else None
        mem = 100.0 * (1 - m[1] / m[0]) if m else None
        mem_state = "ok" if m else "unavailable"
        failed = "unavailable" in states.values() or cpu_state == "unavailable" or mem_state == "unavailable"
        with self.lock:
            self.ticks += 1
            self.state = {"ifaces": states, "cpu": cpu_state, "mem": mem_state}
            # primeira leitura depois de acordar só prepara os contadores: sem ponto, a menos que algo tenha falhado
            if failed or cpu is not None or mem is not None or any(v is not None for v in ifaces.values()):
                self.frames.append((now, ifaces, cpu, mem))

    def _cpu_window(self, cur: tuple[float, int, int]) -> Optional[float]:
        """CPU % entre `cur` e a leitura mais próxima de 1 s atrás (só leituras com pelo menos 0,75 s de idade)."""
        best = None
        for h in self._cpu_hist:
            age = cur[0] - h[0]
            if age >= CPU_MIN_WINDOW_S and (best is None or abs(age - CPU_WINDOW_S) < abs(cur[0] - best[0] - CPU_WINDOW_S)):
                best = h
        r = traffic.cpu_rate(best, cur, CPU_WINDOW_S) if best else None
        return r[0] if r else None

    def reset_baseline(self) -> None:
        """Depois de dormir, a diferença entre a última leitura antiga e a nova não vale: recomeça."""
        self._last.clear()
        self._cpu_hist.clear()

    def snapshot(self, since_ms: Optional[float] = None) -> dict:
        """Pontos com ts em ms (arredondado, como na resposta) > `since_ms`, mais o estado atual. `warming`: nenhum ponto fresco ainda."""
        now = self.clock()
        with self.lock:
            frames = [f for f in self.frames if since_ms is None or round(f[0] * 1000) > since_ms][-MAX_POINTS_PER_REPLY:]
            fresh = bool(self.frames) and now - self.frames[-1][0] <= traffic.GAP_FACTOR * self.interval_s
            return {"frames": frames, "names": list(self.names), "kinds": dict(self.kinds), "state": self.state,
                    "now": now, "warming": not fresh, "leased": now < self.deadline}

    # ---- thread
    def _run(self) -> None:
        next_at = 0.0
        while not self._stop.is_set():
            if not self.leased():
                self._wake.clear()
                if self.leased():          # renovada entre o teste e o clear
                    continue
                self._wake.wait()          # dorme sem timer até a próxima concessão (ou stop)
                self.reset_baseline()
                next_at = 0.0
                continue
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - o amostrador nunca derruba a API
                log.exception("falha no amostrador turbo")
            next_at = max(next_at + self.interval_s, time.monotonic()) if next_at else time.monotonic() + self.interval_s
            self._stop.wait(max(0.0, next_at - time.monotonic()))

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="traffic-turbo")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None


SAMPLER: Optional[TurboSampler] = None


def start_sampler(names_fn: Callable[[], list[str]], **kw) -> Optional[TurboSampler]:
    global SAMPLER
    if os.environ.get("COCKPIT_TRAFFIC_SAMPLER", "1") == "0":
        return None
    SAMPLER = TurboSampler(names_fn, **kw)
    SAMPLER.start()
    return SAMPLER


def stop_sampler() -> None:
    global SAMPLER
    if SAMPLER is not None:
        SAMPLER.stop()
        SAMPLER = None


class RateGate:
    """Limite simples por chave (IP): balde de fichas. Impede que um cliente force o servidor com chamadas em excesso.

    O amostrador é um só para todos (a concessão é compartilhada); isto limita só o custo das respostas.
    """

    def __init__(self, rate_per_s: float = 20.0, burst: float = 40.0, max_keys: int = 256, clock: Callable[[], float] = time.monotonic):
        self.rate, self.burst, self.max_keys, self.clock = rate_per_s, burst, max_keys, clock
        self.buckets: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self.lock:
            tokens, at = self.buckets.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - at) * self.rate)
            ok = tokens >= 1.0
            if len(self.buckets) >= self.max_keys and key not in self.buckets:
                for k in [k for k, (t, a) in self.buckets.items() if now - a > 60][:self.max_keys // 2] or [next(iter(self.buckets))]:
                    del self.buckets[k]
            self.buckets[key] = (tokens - 1.0 if ok else tokens, now)
            return ok


GATE = RateGate()
