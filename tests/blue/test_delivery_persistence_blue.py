"""Mensagem que nem saiu daqui (rede fora, cofre fechado) insiste por horas; as outras falhas mantêm o limite curto."""

import pytest

from server import alerts, notify
from tests.alertkit import FakeTransport, FakeVault, add_channel, deliveries, raise_alert, set_settings
from tests.routinekit import evs

pytest_plugins = ["tests.routinekit"]
DOWN = "telegram: falha de rede"


def external(conn):
    return [d for d in deliveries(conn) if d["channel_id"] != 1][0]


def run_until_quits(conn, clock, tr, limit=200):
    start = clock()
    for _ in range(limit):
        notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
        d = external(conn)
        if d["next_attempt_at"] is None:
            return d, clock() - start
        clock.set(notify.parse_iso(d["next_attempt_at"]))
    raise AssertionError("não desistiu")


@pytest.mark.parametrize("error", notify.NOT_SENT)
def test_unsent_message_insists_for_a_day_then_quits(conn, clock, error):
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    d, spent = run_until_quits(conn, clock, FakeTransport(notify.DeliveryError(error)))
    assert d["state"] == "falhou" and 23 <= spent.total_seconds() / 3600 <= 24
    assert len(evs(conn, "delivery.failed")) == 4                                        # três primeiras e a desistência, não uma por tentativa


def test_message_goes_out_once_when_network_returns(conn, clock):
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    down = FakeTransport(notify.DeliveryError(DOWN))
    for _ in range(12):
        notify.deliver(transports={"telegram": down}, secret_getter=FakeVault())
        clock.advance(minutes=31)
    up = FakeTransport()
    assert notify.deliver(transports={"telegram": up}, secret_getter=FakeVault())["sent"] == 1
    clock.advance(hours=1)
    assert notify.deliver(transports={"telegram": up}, secret_getter=FakeVault())["sent"] == 0
    assert len(up.sent) == 1 and external(conn)["state"] == "enviada"


@pytest.mark.parametrize("error", ["telegram: timeout", "telegram: HTTP 401", "email: autenticação recusada"])
def test_message_that_may_have_arrived_or_was_refused_keeps_the_short_limit(conn, clock, error):
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    d, spent = run_until_quits(conn, clock, FakeTransport(notify.DeliveryError(error)))
    assert d["attempts"] == 3 and spent.total_seconds() < 600


def test_zero_hours_turns_insistence_off(conn, clock):
    add_channel(conn)
    set_settings(conn, entrega={"insistir_h": 0})
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    d, _ = run_until_quits(conn, clock, FakeTransport(notify.DeliveryError(DOWN)))
    assert d["attempts"] == 3


def test_default_is_one_day(conn, clock):
    assert alerts.get_settings(conn, clock())["entrega"]["insistir_h"] == 24
