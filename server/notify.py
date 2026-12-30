"""Entrega dos alertas por canais externos (plano 09, fase 2). Passo SEPARADO do tick: `python -m server.notify
--deliver` (timer próprio, versionado e não instalado), o único que fala com a rede e com o cofre.

Uma volta:
1. checa o relógio (`relogio.parado`) a partir do último tick gravado: não depende do próprio tick;
2. reserva (BEGIN IMMEDIATE curto, compare-and-set em `claim_id`) um lote de entregas `pendente` ou `falhou` com
   nova tentativa vencida; antes, pula as de alerta reconhecido, dispensado ou resolvido (exceto evento único), de
   canal desligado ou silenciado, e adia (sem gastar tentativa) as que caem no silêncio noturno e não são críticas;
3. para cada uma: busca o segredo no cofre PELA REFERÊNCIA, na hora (nunca gravado nem logado), envia pelo
   transporte com timeout e grava `enviada` ou `falhou` com erro de categoria fixa (nunca o texto da exceção, que
   pode trazer a URL com o token). Nova tentativa limitada (`entrega.max_tentativas`, esperas `esperas_min`);
   se a mensagem nem saiu (`NOT_SENT`), insiste na última espera por até `entrega.insistir_h` horas.

Transportes e busca de segredo são INJETÁVEIS (`deliver(transports=..., secret_getter=...)`): os testes usam
falsos e nenhuma rede real. Falha de um envio nunca derruba a volta.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets as _secrets
import sqlite3
import stat
import sys
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional, Protocol

from server import alerts as al
from server import cronexpr
from server import jobs_core as jc
from server.collectors import iso, parse_iso
from server.collectors._util import redact

CLAIM_LEASE = timedelta(minutes=5)
BUDGET_S = 40.0
MAX_SECRET_FILE = 4096
# Falhas em que a mensagem não saiu daqui: insistir não duplica. Timeout de resposta fica fora (pode ter chegado).
NOT_SENT = ("telegram: falha de rede", "email: falha de rede", "cofre trancado", "cofre indisponível")


class DeliveryError(Exception):
    """Falha de envio com categoria FIXA e segura (vai para `deliveries.error`)."""

    def __init__(self, category: str):
        super().__init__(category)
        self.category = category


class Transport(Protocol):
    def send(self, *, config: dict, secret: str, subject: str, text: str, timeout: float) -> None: ...


# ---------------------------------------------------------------- transportes reais (não usados nos testes)

class TelegramTransport:
    """Bot API, texto puro (sem parse_mode: nada de HTML/markdown interpretado)."""

    url = "https://api.telegram.org/bot{token}/sendMessage"

    def send(self, *, config: dict, secret: str, subject: str, text: str, timeout: float) -> None:
        import socket
        import urllib.error
        import urllib.parse
        import urllib.request

        data = urllib.parse.urlencode({"chat_id": config["chat_id"], "text": text[:4000],
                                       "disable_web_page_preview": "true"}).encode("utf-8")
        req = urllib.request.Request(self.url.format(token=secret), data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:      # noqa: S310 - URL fixa https
                if resp.status != 200:
                    raise DeliveryError(f"telegram: HTTP {int(resp.status)}")
        except urllib.error.HTTPError as exc:
            raise DeliveryError(f"telegram: HTTP {int(exc.code)}") from None
        except (socket.timeout, TimeoutError):
            raise DeliveryError("telegram: timeout") from None
        except (urllib.error.URLError, OSError):
            raise DeliveryError("telegram: falha de rede") from None


class EmailTransport:
    """SMTP com TLS (ssl ou starttls), corpo text/plain; assunto e cabeçalhos sem quebra de linha."""

    def send(self, *, config: dict, secret: str, subject: str, text: str, timeout: float) -> None:
        import smtplib
        import socket
        import ssl
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = " ".join(subject.split())[:120]
        msg["From"] = config["de"]
        msg["To"] = config["para"]
        msg.set_content(text, subtype="plain", charset="utf-8")
        ctx = ssl.create_default_context()
        try:
            if config["tls"] == "ssl":
                server = smtplib.SMTP_SSL(config["smtp_host"], config["smtp_porta"], timeout=timeout, context=ctx)
            else:
                server = smtplib.SMTP(config["smtp_host"], config["smtp_porta"], timeout=timeout)
            with server:
                if config["tls"] == "starttls":
                    server.starttls(context=ctx)
                server.login(config["smtp_usuario"], secret)
                server.send_message(msg)
        except smtplib.SMTPAuthenticationError:
            raise DeliveryError("email: autenticação recusada") from None
        except smtplib.SMTPException:
            raise DeliveryError("email: erro SMTP") from None
        except (socket.timeout, TimeoutError):
            raise DeliveryError("email: timeout") from None
        except (OSError, ssl.SSLError):
            raise DeliveryError("email: falha de rede") from None


DEFAULT_TRANSPORTS: dict[str, Any] = {"telegram": TelegramTransport(), "email": EmailTransport()}


def vault_secret(ref: str) -> str:
    """Segredo do canal pela referência z-vault://ns/env/KEY, lido na hora pelo broker. Erro = mensagem fixa."""
    from server import vault_client
    from server.config import zvault_socket, zvault_token_file

    if not al._SECRET_REF.match(ref or ""):
        raise DeliveryError("referência do cofre inválida")
    ns, env, key = ref[len("z-vault://"):].split("/")
    try:
        token = vault_client.read_token(zvault_token_file())
        return vault_client.get(zvault_socket(), token, ns, env, key)
    except vault_client.VaultLocked:
        raise DeliveryError("cofre trancado") from None
    except vault_client.VaultNotFound:
        raise DeliveryError("segredo não encontrado no cofre") from None
    except vault_client.VaultClientError:
        raise DeliveryError("cofre indisponível") from None


def file_secret(ref: str) -> str:
    """Segredo pela referência z-file://ns/env/KEY: arquivo regular `ns.env.KEY`, sem symlink, do usuário do serviço e
    fechado para os outros. Erro = mensagem fixa."""
    from server.config import channel_secrets_dir

    if not al._SECRET_REF.match(ref or "") or not ref.startswith("z-file://"):
        raise DeliveryError("referência do arquivo inválida")
    path = os.path.join(channel_secrets_dir(), ref[len("z-file://"):].replace("/", "."))
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        raise DeliveryError("arquivo do segredo não encontrado") from None
    except OSError:
        raise DeliveryError("arquivo do segredo ilegível") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise DeliveryError("arquivo do segredo inseguro: precisa ser só do serviço (0400)")
        raw = os.read(fd, MAX_SECRET_FILE + 1)
    finally:
        os.close(fd)
    try:
        value = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        value = ""
    if not value or len(raw) > MAX_SECRET_FILE or any(ord(c) < 32 for c in value):
        raise DeliveryError("arquivo do segredo inválido")
    return value


def channel_secret(ref: str) -> str:
    return file_secret(ref) if (ref or "").startswith("z-file://") else vault_secret(ref)


# ---------------------------------------------------------------- silêncio noturno

def quiet_until(now: datetime, settings: dict) -> Optional[datetime]:
    """Fim do silêncio noturno (UTC) se `now` cai dentro dele; None fora (ou desligado)."""
    q = settings["silencio_noturno"]
    if not q["ligado"]:
        return None
    try:
        z = cronexpr.zone(q["fuso"])
    except cronexpr.CronError:
        return None
    loc = now.astimezone(z)
    hhmm = loc.strftime("%H:%M")
    ini, fim = q["inicio"], q["fim"]
    inside = (ini <= hhmm < fim) if ini < fim else (hhmm >= ini or hhmm < fim)
    if not inside:
        return None
    h, m = (int(x) for x in fim.split(":"))
    end = loc.replace(hour=h, minute=m, second=0, microsecond=0)
    if end <= loc:
        end += timedelta(days=1)
    return end.astimezone(now.tzinfo)


def _safe_error(category: str, secret: Optional[str]) -> str:
    text = redact(str(category))
    if secret:
        text = text.replace(secret, "***")
    return al.one_line(text, 200)


# ---------------------------------------------------------------- uma volta

def _claim(conn: sqlite3.Connection, now: datetime, settings: dict) -> list[tuple[str, int]]:
    ent = settings["entrega"]
    t = iso(now)
    lease = iso(now - CLAIM_LEASE)
    claimed: list[tuple[str, int]] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            "SELECT d.*, c.kind ckind, c.enabled cen, a.state astate, a.dismissed_at adis, a.oneshot aone, "
            "a.kind akind, a.severity asev, a.routine_id arid FROM deliveries d JOIN channels c ON c.id = d.channel_id "
            "JOIN alerts a ON a.id = d.alert_id WHERE c.kind != 'sininho' AND "
            "(d.state = 'pendente' OR (d.state = 'falhou' AND d.next_attempt_at IS NOT NULL AND (d.attempts < ? "
            f"OR d.error IN ({', '.join('?' * len(NOT_SENT))})))) "
            "AND (d.next_attempt_at IS NULL OR julianday(d.next_attempt_at) <= julianday(?)) "
            "AND (d.claimed_at IS NULL OR julianday(d.claimed_at) < julianday(?)) ORDER BY d.id LIMIT ?",
            (ent["max_tentativas"], *NOT_SENT, t, lease, ent["lote"])).fetchall()
        quiet = quiet_until(now, settings)
        for d in rows:
            test = d["akind"] == "canal.teste"
            skip = None
            if d["adis"] is not None:
                skip = "alerta dispensado"
            elif d["astate"] == "reconhecido" and not test:
                skip = "reconhecido pelo hil (Ciente)"
            elif d["astate"] == "resolvido" and not d["aone"]:
                skip = "resolvido antes do envio"
            elif not d["cen"] and not test:
                skip = "canal desligado"
            elif not test and al._silenced(settings, {"kind": d["akind"], "routine_id": d["arid"]}):
                skip = "silenciado (silêncio temporário)"
            if skip:
                conn.execute("UPDATE deliveries SET state = 'pulada', reason = ?, next_attempt_at = NULL, "
                             "claimed_at = NULL, claim_id = NULL, updated_at = ? WHERE id = ?", (skip, t, d["id"]))
                continue
            if quiet is not None and d["asev"] != "critico" and not test and \
                    d["ckind"] in settings["silencio_noturno"]["canais"]:
                conn.execute("UPDATE deliveries SET next_attempt_at = ?, reason = ?, updated_at = ? WHERE id = ?",
                             (iso(quiet), "silêncio noturno: adiada (só crítico passa)", t, d["id"]))
                continue
            cid = _secrets.token_hex(8)
            n = conn.execute("UPDATE deliveries SET claimed_at = ?, claim_id = ?, updated_at = ? WHERE id = ? AND "
                             "state = ? AND round = ? AND (claimed_at IS NULL OR julianday(claimed_at) < "
                             "julianday(?))", (t, cid, t, d["id"], d["state"], d["round"], lease)).rowcount
            if n == 1:
                claimed.append((cid, d["id"]))
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return claimed


def _retry_wait(attempts: int, error: str, ent: dict) -> Optional[int]:
    """Minutos até a próxima tentativa; None = desiste."""
    waits = ent["esperas_min"]
    wait = waits[min(attempts - 1, len(waits) - 1)]
    if attempts < ent["max_tentativas"]:
        return wait
    waited = sum(waits[:attempts - 1]) + waits[-1] * max(0, attempts - 1 - len(waits))
    return wait if error in NOT_SENT and waited + wait <= ent["insistir_h"] * 60 else None


def _finish(conn: sqlite3.Connection, did: int, cid: str, now: datetime, settings: dict,
            error: Optional[str]) -> None:
    t = iso(now)
    conn.execute("BEGIN IMMEDIATE")
    try:
        d = conn.execute("SELECT * FROM deliveries WHERE id = ? AND claim_id = ?", (did, cid)).fetchone()
        if d is None:
            conn.rollback()
            return                       # outro enviador assumiu (reserva vencida): não grava por cima
        if error is None:
            conn.execute("UPDATE deliveries SET state = 'enviada', sent_at = ?, attempts = attempts + 1, error = NULL, "
                         "reason = NULL, next_attempt_at = NULL, claimed_at = NULL, claim_id = NULL, updated_at = ? "
                         "WHERE id = ?", (t, t, did))
        else:
            ent = settings["entrega"]
            attempts = d["attempts"] + 1
            wait = _retry_wait(attempts, error, ent)
            nxt = None if wait is None else iso(now + timedelta(minutes=wait))
            conn.execute("UPDATE deliveries SET state = 'falhou', attempts = ?, error = ?, next_attempt_at = ?, "
                         "claimed_at = NULL, claim_id = NULL, updated_at = ? WHERE id = ?",
                         (attempts, error, nxt, t, did))
            if nxt is None or attempts <= ent["max_tentativas"]:         # insistindo: não repete o evento por horas
                a = conn.execute("SELECT routine_id FROM alerts WHERE id = ?", (d["alert_id"],)).fetchone()
                al._emit(conn, "delivery.failed", f"entrega #{did} falhou (tentativa {attempts}): {error}",
                         severity="aviso", routine_id=a["routine_id"] if a else None,
                         detail={"delivery_id": did, "alert_id": d["alert_id"], "channel_id": d["channel_id"],
                                 "erro": error, "nova_tentativa": nxt})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def _release(conn: sqlite3.Connection, pairs: list[tuple[str, int]]) -> None:
    if not pairs:
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
        for cid, did in pairs:
            conn.execute("UPDATE deliveries SET claimed_at = NULL, claim_id = NULL WHERE id = ? AND claim_id = ?",
                         (did, cid))
        conn.commit()
    except sqlite3.OperationalError:
        if conn.in_transaction:
            conn.rollback()


def deliver(conn: Optional[sqlite3.Connection] = None, now: Optional[datetime] = None, *,
            transports: Optional[dict[str, Any]] = None,
            secret_getter: Optional[Callable[[str], str]] = None,
            budget_s: float = BUDGET_S, clock: Callable[[], float] = time.monotonic) -> dict:
    """Uma volta do enviador. Devolve contagens; nunca levanta por falha de envio."""
    from server.db import connect

    own = conn is None
    conn = conn or connect()
    now = now or jc.utcnow()
    transports = DEFAULT_TRANSPORTS if transports is None else transports
    secret_getter = secret_getter or channel_secret
    out: dict = {"sent": 0, "failed": 0, "claimed": 0, "clock": None, "busy": False}
    t0 = clock()
    try:
        try:
            out["clock"] = al.run_detectors(conn, now, where="entrega")
            settings = al.get_settings(conn, now)
            claimed = _claim(conn, now, settings)
        except sqlite3.OperationalError as exc:
            if conn.in_transaction:
                conn.rollback()
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            out["busy"] = True
            return out
        out["claimed"] = len(claimed)
        timeout = float(settings["entrega"]["timeout_s"])
        for i, (cid, did) in enumerate(claimed):
            if clock() - t0 > budget_s:
                _release(conn, claimed[i:])
                out["budget_exhausted"] = True
                break
            row = conn.execute("SELECT d.*, c.kind ckind, c.config_json, c.secret_ref FROM deliveries d JOIN channels c "
                               "ON c.id = d.channel_id WHERE d.id = ? AND d.claim_id = ?", (did, cid)).fetchone()
            if row is None:
                continue
            alert = conn.execute("SELECT * FROM alerts WHERE id = ?", (row["alert_id"],)).fetchone()
            secret: Optional[str] = None
            error: Optional[str] = None
            try:
                transport = transports.get(row["ckind"])
                if transport is None:
                    raise DeliveryError(f"{row['ckind']}: sem transporte")
                cfg = json.loads(row["config_json"])
                al.CONFIG_MODELS[row["ckind"]].model_validate(cfg)       # adulterado no banco: não envia
                secret = secret_getter(row["secret_ref"])
                if not isinstance(secret, str) or not secret:
                    raise DeliveryError("segredo vazio no cofre")
                subject, text = al.message_text(alert, settings)
                transport.send(config=cfg, secret=secret, subject=subject, text=text, timeout=timeout)
            except DeliveryError as exc:
                error = _safe_error(exc.category, secret)
            except Exception as exc:  # noqa: BLE001 - nunca str(exc): pode trazer URL com token
                error = _safe_error(f"{row['ckind']}: erro inesperado ({type(exc).__name__})", secret)
            finally:
                secret = None if error is None else secret
            try:
                _finish(conn, did, cid, jc.utcnow() if now is None else now, settings,
                        None if error is None else _safe_error(error, secret))
            except sqlite3.OperationalError:
                if conn.in_transaction:
                    conn.rollback()
                continue
            secret = None
            if error is None:
                out["sent"] += 1
            else:
                out["failed"] += 1
    finally:
        if own:
            conn.close()
    return out


def main(argv: Optional[list[str]] = None) -> int:
    from server.db import migrate

    ap = argparse.ArgumentParser(prog="server.notify", description="Entrega dos alertas por canais externos")
    ap.add_argument("--deliver", action="store_true", required=True, help="checa o relógio e envia um lote")
    ap.parse_args(argv)
    migrate()
    print(json.dumps(deliver(), ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
