"""Vermelhos do `zk find`: texto hostil, linhas gigantes, consulta enorme, symlink e nada de execução."""

from __future__ import annotations

import os
import time

import pytest

from tests.zkkit import node, put, small_repo
from zk import cli, core


def run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture
def repo(tmp_path):
    return small_repo(tmp_path / "demo")


def bad(out: str) -> bool:
    if "\x9b" in out or "\x85" in out:
        return True
    return any(c in out for c in "\x00\x01\x07\x08\x0b\x0c\x1b\x7f") or "\r" in out


def test_hostile_body_never_reaches_output_raw(repo, capsys):
    put(repo, ".docs/seguranca/h.md", node(
        "demo.seguranca.h", "Hostil", "h", parent="demo.seguranca", tags=["h"],
        body="## Sec\n\nlinha \x1b[31mvermelha\x1b[0m com \x00nul e \x07bell alvoraro \x1b]0;titulo\x07 fim\r\n"))
    rc, out, err = run(capsys, "--root", str(repo), "find", "--q", "alvoraro")
    assert rc == 0 and not bad(out + err) and "demo.seguranca.h#sec" in out
    rc, out, err = run(capsys, "--root", str(repo), "find", "--q", "alvoraro", "--json")
    assert rc == 0 and not bad(out + err)


def test_hostile_title_is_cleaned_in_text_output(repo, capsys):
    put(repo, ".docs/seguranca/t.md", node(
        "demo.seguranca.t", "Título \u009b[2Jlimpa", "s", parent="demo.seguranca", tags=["t"]))
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--tag", "t")
    assert rc == 0 and not bad(out)


def test_giant_line_is_fast_and_snippet_bounded(repo, capsys):
    put(repo, ".docs/seguranca/g.md", node(
        "demo.seguranca.g", "Gigante", "g", parent="demo.seguranca", tags=["g"],
        body="## Sec\n\n" + ("a" * 200_000) + " alvoraro " + ("b" * 20_000) + "\n"))
    t = time.monotonic()
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "alvoraro")
    assert time.monotonic() - t < 5
    assert rc == 0 and len(out) < 1500 and max(len(ln) for ln in out.splitlines()) < 300


def test_enormous_query_is_truncated_with_warning(repo, capsys):
    q = " ".join(f"termo{i}" for i in range(5000))
    t = time.monotonic()
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", q)
    assert time.monotonic() - t < 5
    assert rc == 1 and "truncada" in out and len(out) < 1500
    rc, out, err = run(capsys, "--root", str(repo), "find", "--q", "x" * 100_000)
    assert rc == 1 and "truncada" in out


def test_control_chars_in_query_are_stripped(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "ses\x00s\x1b[0mao")   # vira "ses", "s", "mao"? nunca quebra
    assert not bad(out)
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "cookie\x00 \x1b[31msessao")
    assert not bad(out)
    terms, _ = core.parse_query("a\x00b \x1b[31mcookie\n\tsessao")
    assert all(not core._CTRL.search(t) for t in terms) and any("cookie" in t for t in terms) and "sessao" in terms


def test_query_is_never_executed_or_expanded(repo, capsys, tmp_path):
    marker = tmp_path / "pwned"
    q = f"$(touch {marker}) `touch {marker}` ; touch {marker} {{a,b}} ~ * ../../etc/passwd"
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", q)
    assert rc == 1 and not marker.exists()


def test_body_search_never_follows_symlink(repo, capsys, tmp_path):
    secret = tmp_path / "segredo.md"
    secret.write_text(node("demo.seguranca.leak", "Leak", "l", parent="demo.seguranca", tags=["l"],
                           body="## S\n\nsegredoultra\n"), encoding="utf-8")
    os.symlink(secret, repo / ".docs/seguranca/leak.md")
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "segredoultra")
    assert rc == 1 and "leak" not in out


def test_search_does_not_open_files(repo, monkeypatch):
    corpus = core.scan(repo)
    import builtins

    def boom(*a, **k):
        raise AssertionError("search abriu arquivo")
    monkeypatch.setattr(builtins, "open", boom)
    monkeypatch.setattr(os, "open", boom)
    assert core.search(corpus, q="cookie sessao")


def test_show_unknown_id_hostile_ref_is_safe(repo, capsys):
    rc, out, err = run(capsys, "--root", str(repo), "show", "\x1b[31m" + "x" * 5000 + "\x00")
    assert rc == 1 and not bad(out + err) and len(out) < 1500


def test_many_terms_many_docs_stays_fast(tmp_path, capsys):
    r = small_repo(tmp_path / "big")
    for i in range(150):
        put(r, f".docs/seguranca/n{i}.md", node(f"demo.seguranca.n{i}", f"N{i}", "r", parent="demo.seguranca",
                                                tags=["lote"], body="## A\n\n" + ("texto comum " * 400) + "\n"))
    t = time.monotonic()
    rc, out, _ = run(capsys, "--root", str(r), "find", "--q", " ".join(f"t{i} comum" for i in range(6)))
    assert time.monotonic() - t < 10 and "comum" in out
