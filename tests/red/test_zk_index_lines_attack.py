"""Vermelhos do índice de linhas curtas: texto hostil não quebra a linha, o JSON nem o determinismo."""

from __future__ import annotations

import json

from tests.zkkit import node, put, small_repo
from zk import core

LIMIT = 240


def test_hostile_values_cannot_break_lines_or_json():
    for s in ['"' * 300, "\\" * 300, "\n" * 50, "\x00\x01\x1b[31m" * 80, "日本語✓" * 200, "  " * 100, "a" * 5000]:
        text = core.dump_index({"docs": [{"id": "x", "title": s, "summary": s, "tags": [s],
                                          "sections": [{"anchor": "a", "title": s, "level": 2, "tokens": 1, "summary": s}]}],
                                "tags": {"t": [s] * 5}})
        assert max(len(ln) for ln in text.split("\n")) <= LIMIT
        got = json.loads(text)
        assert all(len(json.dumps(v, ensure_ascii=False)) <= 214 for v in [got["docs"][0]["title"], got["docs"][0]["summary"]])
        assert core.dump_index(got) == core.dump_index(got)


def test_truncation_is_deterministic_and_idempotent():
    idx = {"docs": [{"id": "x", "sections": [{"anchor": "a", "title": "ç" * 500, "level": 2, "tokens": 1, "summary": ""}]}]}
    a = core.dump_index(idx)
    assert a == core.dump_index(idx)
    again = core.dump_index(json.loads(a))                  # reler e gerar de novo não muda nada
    assert again == a
    assert json.loads(a)["docs"][0]["sections"][0]["title"] == "ç" * 79 + "…"


def test_hostile_headings_in_real_corpus(tmp_path):
    root = small_repo(tmp_path / "demo")
    body = "".join(f'## "{i}" \\ \x01 ' + "é" * 300 + "\n\ntexto\n\n" for i in range(40))
    put(root, ".docs/h.md", node("demo.h", "Hostil", 'Resumo simples', parent="demo", body=body))
    text = core.dump_index(core.build_index(core.scan(root)))
    assert max(len(ln) for ln in text.split("\n")) <= LIMIT
    h = next(d for d in json.loads(text)["docs"] if d["id"] == "demo.h")
    assert len(h["sections"]) == 41 and h["summary"] == 'Resumo simples'
