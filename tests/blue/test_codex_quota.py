import json
import os
import runpy
from pathlib import Path

from server.codex_quota import account_is_paid, account_windows

ROOT = Path(__file__).resolve().parents[2]


def test_only_codex_account_percentages_and_reset_times(tmp_path):
    collector = runpy.run_path(str(Path(__file__).resolve().parents[2] / "deploy/bin/codex-quota.py"))
    snapshot = collector["reduce_limits"]({"rateLimits": {"limitId": "codex", "credits": {"balance": "private"},
        "primary": {"windowDurationMins": 300, "usedPercent": 70, "resetsAt": 2000000000},
        "secondary": {"windowDurationMins": 10080, "usedPercent": 11, "resetsAt": 2000500000}}}, 1999999900)
    path = tmp_path / "codex-quota.json"
    path.write_text(json.dumps(snapshot))
    os.utime(path, (1999999900, 1999999900))
    windows = account_windows(tmp_path, 1999999901)
    assert [(w["minutes"], w["used_pct"]) for w in windows] == [(300, 70), (10080, 11)]
    assert "private" not in path.read_text()
    assert account_windows(tmp_path, 2000000500) == []
    assert collector["reduce_limits"]({"rateLimits": {"limitId": "premium"}}, 1999999900)["windows"] == []


def _write(tmp_path, windows, mtime):
    path = tmp_path / "codex-quota.json"
    path.write_text(json.dumps({"sampled_at": mtime, "windows": windows}))
    os.utime(path, (mtime, mtime))


def test_paid_plan_is_known_by_an_account_window_that_has_not_renewed_even_if_the_sample_is_old(tmp_path):
    five_h = {"minutes": 300, "used_pct": 27, "resets_at": 2000001000}
    _write(tmp_path, [five_h], 1999990000)
    assert account_windows(tmp_path, 1999999999) == []           # medição velha: não vale como uso atual
    assert account_is_paid(tmp_path, 1999999999) is True          # mas prova o plano enquanto a janela não renova


def test_no_window_or_expired_windows_or_no_file_is_not_paid(tmp_path):
    assert account_is_paid(tmp_path, 2000000000) is False         # sem arquivo
    _write(tmp_path, [], 1999999999)
    assert account_is_paid(tmp_path, 2000000000) is False         # sem janelas (plano gratuito)
    _write(tmp_path, [{"minutes": 300, "used_pct": 1, "resets_at": 1999999000}], 1999999999)
    assert account_is_paid(tmp_path, 2000000000) is False         # janela já renovada: dado velho
    _write(tmp_path, [{"minutes": 43200, "used_pct": 1, "resets_at": 2000999999}], 1999999999)
    assert account_is_paid(tmp_path, 2000000000) is False         # só janela mensal: não é plano pago
    assert account_is_paid(None, 2000000000) is False


def test_host_snapshot_keeps_home_read_only_and_allows_codex_state():
    unit = (ROOT / "deploy" / "systemd" / "z-cockpit-host-snapshot.service").read_text(encoding="utf-8")
    assert "ProtectHome=read-only" in unit
    assert "/home/melchior/.codex" in unit
    assert "ReadWritePaths=/home/melchior\n" not in unit
    assert "ProtectHome=no" not in unit
