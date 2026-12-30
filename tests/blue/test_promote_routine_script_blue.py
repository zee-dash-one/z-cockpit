"""Host script of the `promover-reserva` routine. Always runs a stub: the real target publishes to production."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy/bin/promover-reserva.sh"


def run(target_file: Path, **env: str) -> subprocess.CompletedProcess:
    # Same conditions as the script runner: no HOME and a minimal PATH.
    return subprocess.run(
        ["/bin/sh", str(SCRIPT)], capture_output=True, text=True, timeout=20,
        env={"PATH": "/usr/bin:/bin", "PROMOTE_TARGET_FILE": str(target_file), **env},
    )


@pytest.fixture
def stub(tmp_path: Path):
    def make(body: str) -> Path:
        target = tmp_path / "app dir" / "promote.sh"
        target.parent.mkdir()
        target.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        target.chmod(0o644)  # git may store the target without the execute bit
        config = tmp_path / "promote.target"
        config.write_text(f"{target}\n", encoding="utf-8")
        return config

    return make


def test_script_is_executable():
    assert os.access(SCRIPT, os.X_OK)


def test_runs_the_configured_target_without_the_execute_bit(stub):
    result = run(stub('[[ -n "$BASH_VERSION" ]] && echo "ran $0"\n'))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("app dir/promote.sh")


def test_fills_home_and_the_promotion_library(stub):
    result = run(stub('echo "$HOME"; readlink -f "$PROMOTE_OR_VERIFY_LIB"\n'))
    home, lib = result.stdout.splitlines()
    assert Path(home).is_dir()
    assert lib == str(ROOT / "deploy/lib/promote-or-verify.sh")


def test_returns_the_exit_code_of_the_target(stub):
    assert run(stub("exit 7\n")).returncode == 7


@pytest.mark.parametrize("content", [None, "", "relative/promote.sh\n", "/nonexistent/promote.sh\n"])
def test_refuses_a_missing_or_invalid_target(tmp_path, content):
    config = tmp_path / "promote.target"
    if content is not None:
        config.write_text(content, encoding="utf-8")
    result = run(config)
    assert result.returncode == 2
    assert str(config) in result.stderr
