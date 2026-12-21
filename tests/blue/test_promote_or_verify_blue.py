"""Biblioteca promote-or-verify (shell) usada pelos scripts de promoção."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "deploy/lib/promote-or-verify.sh"


def test_promote_lib_exists_and_parses():
    assert LIB.is_file()
    text = LIB.read_text(encoding="utf-8")
    for name in (
        "promote_git_prepare",
        "git_cockpit_repair_empty_objects",
        "git_cockpit_empty_object_error",
        "promote_or_verify_lib_path",
    ):
        assert name in text