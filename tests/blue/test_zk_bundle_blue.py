"""The single-file zk distributed to the other repositories (deploy/zk-sync.py)."""
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _sync():
    spec = importlib.util.spec_from_file_location("zk_sync", REPO / "deploy" / "zk-sync.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _corpus(root: Path) -> None:
    (root / ".docs").mkdir()
    (root / ".docs" / "INDEX.md").write_text(
        "---\nid: demo\ntitle: \"Demo\"\nsummary: \"mapa de teste\"\nkind: index\ntags: [demo]\nstatus: stable\n"
        "updated: 2026-12-07\n---\n\n# Demo\n\n## Contexto\n\npalavra-chave-unica aqui\n", encoding="utf-8")


def test_bundle_runs_alone_in_any_copy(tmp_path):
    (tmp_path / "zk").write_bytes(_sync().bundle())
    _corpus(tmp_path)
    r = subprocess.run([sys.executable, "-I", "zk", "find", "--q", "palavra-chave-unica"], cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "demo" in r.stdout


def test_bundle_is_deterministic_and_matches_the_source():
    sync = _sync()
    assert sync.bundle() == sync.bundle()
    assert sync.bundle().startswith(b"#!/usr/bin/env python3\n")
    assert sync.bundle_sources() == {"__main__.py", "zk/__init__.py", "zk/cli.py", "zk/core.py"}


def test_check_reports_a_stale_copy_and_apply_fixes_it(tmp_path):
    sync = _sync()
    target = tmp_path / "zk"
    target.write_bytes(b"old")
    assert sync.stale([target]) == [target]
    sync.apply([target])
    assert sync.stale([target]) == []
