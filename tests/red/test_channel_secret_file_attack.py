"""Segredo de canal em arquivo (z-file://): só lê arquivo fechado do próprio serviço e nunca mostra o valor."""

import os

import pytest

from server import alerts, notify
from tests.alertkit import SECRET, FakeTransport, add_channel, deliveries, raise_alert

pytest_plugins = ["tests.routinekit"]
REF = "z-file://z-cockpit/prod/TELEGRAM_BOT_TOKEN"
NAME = "z-cockpit.prod.TELEGRAM_BOT_TOKEN"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    d = tmp_path / "channel-secrets"
    d.mkdir()
    monkeypatch.setenv("COCKPIT_CHANNEL_SECRETS_DIR", str(d))
    return d


def put(folder, value=SECRET, mode=0o400, name=NAME):
    f = folder / name
    f.write_text(value)
    f.chmod(mode)
    return f


def refused(ref=REF):
    with pytest.raises(notify.DeliveryError) as e:
        notify.file_secret(ref)
    assert SECRET not in str(e.value)
    return e.value.category


def test_reads_closed_file_without_touching_the_vault(folder, monkeypatch):
    put(folder, SECRET + "\n")
    monkeypatch.setattr(notify, "vault_secret", lambda ref: pytest.fail("não devia ir ao cofre"))
    assert notify.channel_secret(REF) == SECRET


def test_vault_reference_still_goes_to_the_vault(folder, monkeypatch):
    monkeypatch.setattr(notify, "vault_secret", lambda ref: "do-cofre")
    assert notify.channel_secret("z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN") == "do-cofre"


@pytest.mark.parametrize("mode", [0o440, 0o404, 0o644, 0o660])
def test_open_file_refused(folder, mode):
    put(folder, mode=mode)
    assert "inseguro" in refused()


def test_symlink_directory_fifo_and_missing_refused(folder, tmp_path):
    assert "não encontrado" in refused()
    real = tmp_path / "real"
    real.write_text(SECRET)
    real.chmod(0o400)
    (folder / NAME).symlink_to(real)
    assert "ilegível" in refused()
    (folder / NAME).unlink()
    (folder / NAME).mkdir(mode=0o700)
    assert "inseguro" in refused()
    (folder / NAME).rmdir()
    os.mkfifo(folder / NAME, 0o600)
    assert "inseguro" in refused()


def test_other_owner_refused(folder, monkeypatch):
    put(folder)
    monkeypatch.setattr(notify.os, "geteuid", lambda: os.getuid() + 1)
    assert "inseguro" in refused()


@pytest.mark.parametrize("value", ["", "  \n", "a\nb", "x" * 5000])
def test_bad_content_refused(folder, value):
    put(folder, value)
    assert refused() == "arquivo do segredo inválido"


@pytest.mark.parametrize("ref", ["", "z-file://../prod/K", "z-file://ns/prod/../K", "z-file:///etc/passwd",
                                 "z-file://ns/prod/K\n", "z-file://ns/staging/K", "file://ns/prod/K",
                                 "z-vault://ns/prod/K"])
def test_bad_reference_refused(folder, ref):
    assert refused(ref) == "referência do arquivo inválida"
    if not ref.startswith("z-vault"):
        with pytest.raises(alerts.AlertError):
            alerts._check_ref(ref)


def test_value_never_reaches_the_database(conn, clock, folder):
    put(folder)
    add_channel(conn, ref=REF)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport(notify.DeliveryError(f"telegram: HTTP 502 {SECRET}"))
    assert notify.deliver(transports={"telegram": tr})["failed"] == 1
    tr = FakeTransport()
    clock.advance(minutes=2)
    assert notify.deliver(transports={"telegram": tr})["sent"] == 1 and tr.sent[0]["secret"] == SECRET
    assert SECRET not in "\n".join(conn.iterdump()) and deliveries(conn)
