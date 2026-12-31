"""OpenCode no serviço de fundo: modelo fixo, chamadas serializadas e espaçadas, backoff só no 429."""

from __future__ import annotations

import pytest

from server import agent_wrapper as aw

MAIN = "opencode/hy4-flash-free"
FREE_LIMIT = 'printf "\\033[91mError: provider.free-limit HTTP 429 free usage limit reached\\033[0m\\n"; exit 1'


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """`opencode` falso: anota modelo ($5), argumentos e horários; o corpo decide a resposta."""
    calls = tmp_path / "calls.txt"
    args = tmp_path / "args.txt"
    tempos = tmp_path / "tempos.txt"

    def make(body: str):
        path = tmp_path / "opencode"
        path.write_text(
            f'#!/bin/sh\nprintf "%s\\n" "$@" > {args}\n'
            f'printf "%s\\n" "$5" >> {calls}\n'
            f'{body}\n'
            f'date +%s.%N >> {tempos}\n'
        )
        path.chmod(0o755)
        monkeypatch.setenv("COCKPIT_OPENCODE", str(path))
        monkeypatch.setenv("COCKPIT_OPENCODE_PACE_FILE", str(tmp_path / "pace.lock"))
        monkeypatch.setenv("COCKPIT_OPENCODE_INTERVAL", "0.05")
        monkeypatch.setenv("COCKPIT_OPENCODE_BACKOFF", "0.05,0.05,0.05")
        return {
            "calls": lambda: calls.read_text().split() if calls.exists() else [],
            "args": lambda: args.read_text().splitlines(),
            "tempos": lambda: [float(x) for x in tempos.read_text().splitlines()],
        }

    return make


def run(**kw):
    return aw.run_opencode("faça", cwd=None, timeout=20, **kw)


def test_fixed_model_is_used_in_the_shared_service_without_standalone(fake):
    oc = fake("echo feito\n")
    assert run().rc == 0
    assert oc["calls"]() == [MAIN]
    assert oc["args"]() == ["run", "--auto", "--archived", "-m", MAIN, "faça"]


def test_429_retries_the_same_model_with_backoff(fake, tmp_path):
    estado = tmp_path / "primeira"
    oc = fake(f'if [ ! -f {estado} ]; then touch {estado}; {FREE_LIMIT}; fi\necho feito\n')
    result = run()
    assert result.rc == 0
    assert oc["calls"]() == [MAIN, MAIN]
    log = result.output.decode()
    assert "HTTP 429" in log and "retentando" in log and "feito" in log


def test_429_exhausts_the_backoff_and_reports_the_last_error(fake):
    oc = fake(FREE_LIMIT)
    result = run()
    assert result.rc == 1
    assert oc["calls"]() == [MAIN] * 4
    assert "free usage limit" in result.output.decode().lower()


def test_failure_that_is_not_free_limit_is_not_repeated(fake):
    oc = fake("echo 'Error: Model unavailable'\nexit 1\n")
    assert run().rc == 1
    assert oc["calls"]() == [MAIN]


def test_only_the_first_configured_model_is_used_without_fallback(fake, monkeypatch):
    monkeypatch.setenv("COCKPIT_OPENCODE_MODELS", "a/um, b/dois")
    oc = fake("echo 'Error: x'\nexit 1\n")
    run()
    assert oc["calls"]() == ["a/um"]


def test_effort_goes_to_the_fixed_model_and_stays_on_retry(fake):
    oc = fake(FREE_LIMIT)
    result = run(effort="medium")
    assert oc["calls"]() == [f"{MAIN}#medium"] * 4
    assert result.rc == 1


def test_calls_respect_the_minimum_interval(fake, monkeypatch):
    oc = fake("echo feito\n")
    monkeypatch.setenv("COCKPIT_OPENCODE_INTERVAL", "0.3")
    assert run().rc == 0
    assert run().rc == 0
    tempos = oc["tempos"]()
    assert len(tempos) == 2
    assert tempos[1] - tempos[0] >= 0.25
