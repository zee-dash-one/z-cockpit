"""OpenCode com modelo reserva: o próprio OpenCode não tem fallback, então o executor tenta o segundo modelo."""

from __future__ import annotations

import pytest

from server import agent_wrapper as aw

MAIN, SPARE = "opencode/deepseek-v4.1-flash-free", "opencode/hy4-flash-free"


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """`opencode` falso: anota o modelo de cada chamada; o corpo decide por modelo ($6 = valor de -m)."""
    calls = tmp_path / "calls.txt"

    def make(body: str):
        path = tmp_path / "opencode"
        path.write_text(f'#!/bin/sh\necho "$6" >> {calls}\n{body}')
        path.chmod(0o755)
        monkeypatch.setenv("COCKPIT_OPENCODE", str(path))
        return lambda: calls.read_text().split()

    return make


def run():
    return aw.run_opencode("faça", cwd=None, timeout=20)


def test_main_model_is_used_and_nothing_else_when_it_works(fake):
    calls = fake("echo feito\n")
    assert run().rc == 0
    assert calls() == [MAIN]


def test_provider_error_moves_to_the_spare_model_and_the_log_says_so(fake):
    calls = fake(f'[ "$6" = "{MAIN}" ] && {{ printf "\\033[91mError: \\033[0mProvider request failed with HTTP 429\\n\\n"; exit 1; }}\necho feito\n')
    result = run()
    assert result.rc == 0
    assert calls() == [MAIN, SPARE]
    log = result.output.decode()
    assert "HTTP 429" in log and "feito" in log and f"tentando {SPARE}" in log


def test_both_failing_reports_the_last_error(fake):
    calls = fake('echo "Error: Model unavailable: $6"\nexit 1\n')
    result = run()
    assert result.rc == 1
    assert calls() == [MAIN, SPARE]
    assert result.output.decode().rstrip().endswith(f"Error: Model unavailable: {SPARE}")


def test_failure_that_is_not_an_opencode_error_is_not_repeated(fake):
    calls = fake("echo 'testes falharam'\nexit 3\n")
    assert run().rc == 3
    assert calls() == [MAIN]


def test_models_come_from_the_environment(fake, monkeypatch):
    monkeypatch.setenv("COCKPIT_OPENCODE_MODELS", "a/um, b/dois")
    calls = fake('echo "Error: x"\nexit 1\n')
    run()
    assert calls() == ["a/um", "b/dois"]


def test_effort_goes_only_to_the_first_model_so_the_spare_still_works(fake):
    calls = fake(f'[ "$6" = "{MAIN}#medium" ] && {{ echo "Error: Variant unavailable for x: medium"; exit 1; }}\necho feito\n')
    result = aw.run_opencode("faça", cwd=None, timeout=20, effort="medium")
    assert result.rc == 0
    assert calls() == [f"{MAIN}#medium", SPARE]
