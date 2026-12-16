"""Azuis: prompts. Fonte única = doc do `.docs/` com a tag `prompt`; a lista é por projeto e quem roda lê o doc na hora."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from server import api_tasks, prompt_store
from server.collectors import knowledge
from server.prompt_store import PromptRef
from tests.conftest import add_access
from tests.zkkit import node, put

REF = PromptRef("alpha", "alpha.prompts-x", "projeto")
DEFAULT = "PADRAO {ref} {body}"


def prompt_doc(body, tags=("prompt",), id_="alpha.prompts-x"):
    return node(id_, "Prompts X", "Prompts de teste do projeto alpha, para a esteira.", kind="reference", tags=list(tags), body=body)


@pytest.fixture
def repo(conn, pid, tmp_path):
    root = tmp_path / "alpha"
    put(root, ".docs/INDEX.md", node("alpha", "Alpha", "Mapa do projeto alpha: comece aqui.", kind="index", tags=["mapa"],
                                      body="## Filhos\n\n- [Prompts](prompts-x.md)\n"))
    add_access(conn, pid["alpha"], root)
    return root


def collect(conn):
    res = knowledge.run(conn, now=datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc), sources={})
    assert res.ok, res.error


def test_the_list_groups_prompts_by_project(client, conn, repo):
    put(repo, ".docs/prompts-x.md", prompt_doc("## Projeto\n\nTexto.\n"))
    collect(conn)
    got = client.get("/api/prompts").json()
    assert got["count"] == 1 and [g["project"] for g in got["groups"]] == ["alpha"]
    p = got["groups"][0]["prompts"][0]
    assert p["id"] == "alpha.prompts-x" and p["title"] == "Prompts X" and p["url"].endswith("#/conhecimento/alpha.prompts-x?projeto=alpha")


def test_a_doc_without_the_tag_is_not_a_prompt(client, conn, repo):
    put(repo, ".docs/prompts-x.md", prompt_doc("## Projeto\n\nTexto.\n", tags=("guia",)))
    collect(conn)
    assert client.get("/api/prompts").json() == {**client.get("/api/prompts").json(), "groups": [], "count": 0}


def test_the_text_comes_from_the_doc_and_the_code_block_wins_over_the_explanation(conn, repo):
    put(repo, ".docs/prompts-x.md", prompt_doc("## Projeto\n\nCampos: `{ref}`. Isto é explicação e não vai para o agente.\n\n"
                                                "```text\nDOC {ref} / {body}\n```\n"))
    collect(conn)
    text = prompt_store.template(conn, REF, DEFAULT, required=("body",))
    assert text == "DOC {ref} / {body}"
    assert prompt_store.render(text, DEFAULT, ref="alpha#01", body="B") == "DOC alpha#01 / B"


def test_without_a_block_the_whole_section_is_the_prompt(conn, repo):
    put(repo, ".docs/prompts-x.md", prompt_doc("## Projeto\n\nLinha um {ref}\nLinha dois {body}\n"))
    collect(conn)
    assert prompt_store.template(conn, REF, DEFAULT, required=("body",)) == "Linha um {ref}\nLinha dois {body}"


@pytest.mark.parametrize("body", [
    "## Projeto\n\n```text\nsem o campo obrigatório {ref}\n```\n",       # falta {body}
    "## Outra\n\n```text\nseção errada {body}\n```\n",                     # seção ausente
])
def test_a_broken_doc_falls_back_to_the_default(conn, repo, body):
    put(repo, ".docs/prompts-x.md", prompt_doc(body))
    collect(conn)
    assert prompt_store.template(conn, REF, DEFAULT, required=("body",)) == DEFAULT


def test_an_unknown_field_or_loose_brace_falls_back_when_rendering():
    assert prompt_store.render("tem {desconhecido} {body}", DEFAULT, ref="r", body="b") == "PADRAO r b"
    assert prompt_store.render("chave solta { {body}", DEFAULT, ref="r", body="b") == "PADRAO r b"
    assert prompt_store.render("chave {{literal}} {body}", DEFAULT, ref="r", body="b") == "chave {literal} b"


def test_a_missing_doc_uses_the_default(conn, repo):
    assert prompt_store.template(conn, PromptRef("alpha", "alpha.nao-existe", "projeto"), DEFAULT) == DEFAULT
    assert prompt_store.template(conn, PromptRef("beta", "x.y", "projeto"), DEFAULT) == DEFAULT


def test_dispatch_uses_the_edited_doc(client, conn, repo, monkeypatch):
    """O despacho lê o texto do doc na hora: editar o doc muda o prompt do agente, sem reiniciar nada."""
    put(repo, ".docs/prompts-x.md", prompt_doc("## Projeto\n\n```text\nEDITADO {ref} :: {title}\n---\n{body}\n```\n"))
    collect(conn)
    monkeypatch.setattr(api_tasks, "PROMPT_DISPATCH", REF)
    t = client.post("/api/tasks", json={"scope": "projeto", "project": "alpha", "title": "Tarefa de teste", "body": "Corpo do pedido"}).json()
    row = api_tasks._task_row(conn, t["id"])
    text = api_tasks._prompt_for(conn, row, t["ref"], "Tarefa de teste", "alpha", "/r", False, None)
    assert text.startswith(f"EDITADO {t['ref']} :: Tarefa de teste") and "Corpo do pedido" in text
    assert text.endswith(api_tasks.run_report.PROMPT_TAIL)


def test_job_template_prompt_comes_from_the_doc_with_the_code_text_as_fallback(conn, repo, monkeypatch):
    from server import job_templates as jt
    put(repo, ".docs/prompts-x.md", prompt_doc("## Modelo\n\n```text\nTEXTO DO DOC\n```\n"))
    collect(conn)
    t = jt.BY_ID["agent-triage-light"]
    default = dict(t.payload)["prompt"]
    assert t.payload_dict()["prompt"] == default and t.payload_dict(conn)["prompt"] == default   # doc de produção ausente no teste: padrão
    monkeypatch.setattr(jt, "PROMPT_DOCS", {"agent-triage-light": PromptRef("alpha", "alpha.prompts-x", "modelo")})
    assert t.payload_dict(conn)["prompt"] == "TEXTO DO DOC"


def test_every_prompt_ref_in_the_code_exists_in_the_real_doc():
    """As âncoras do código (acento incluso) existem no doc do repositório: erro de grafia faria o cockpit usar o plano B sem avisar."""
    import pathlib
    from server import job_templates as jt
    from server.api_tasks import PROMPT_CITE, PROMPT_DISPATCH, PROMPT_MALICE
    doc = (pathlib.Path(__file__).resolve().parents[2] / ".docs" / "prompts-despacho.md").read_text(encoding="utf-8")
    import re
    anchors = {re.sub(r"[^\wÀ-ÿ]+", "-", h.strip().lower()).strip("-") for h in re.findall(r"^## (.+)$", doc, re.M)}
    for ref in (PROMPT_CITE, PROMPT_DISPATCH, PROMPT_MALICE, *jt.PROMPT_DOCS.values()):
        assert ref.doc_id == "cockpit.prompts-despacho" and ref.section in anchors, ref
