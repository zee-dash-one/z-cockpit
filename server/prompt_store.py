"""Texto vigente de um prompt, lido do próprio doc (`.docs/`, tag `prompt`): a fonte única é o doc.

O Hil edita o doc na tela Conhecimento; quem roda (despacho, esteira) lê aqui/pela API de conhecimento no momento de usar.
O padrão embutido no código é só o plano B: doc ausente, seção vazia, faltando um campo obrigatório ou com chave solta
(`{x}` que o código não conhece) cai nele, e o cockpit nunca deixa de despachar por causa de uma edição errada."""

from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException

log = logging.getLogger("z-cockpit.prompts")
FENCE = re.compile(r"^```[^\n]*\n(.*?)\n```[ \t]*$", re.S | re.M)


@dataclass(frozen=True)
class PromptRef:
    project: str
    doc_id: str
    section: str


def section_text(conn: sqlite3.Connection, ref: PromptRef) -> Optional[str]:
    """O prompt da seção: o primeiro bloco de código, se houver (o texto em volta é só explicação); senão a seção inteira,
    sem o título. None se o doc ou a seção não puderem ser lidos."""
    from server import api_knowledge   # só aqui: evita ciclo de importação na subida
    try:
        d = api_knowledge.doc_by_id(doc_id=ref.doc_id, project=ref.project, section=ref.section, toc=False, conn=conn)
    except HTTPException as e:
        log.warning("prompt %s#%s indisponível (%s): usando o padrão", ref.doc_id, ref.section, e.detail)
        return None
    content = str(d.get("content") or "")
    head, _, rest = content.partition("\n")
    text = rest if head.lstrip().startswith("#") else content
    fenced = FENCE.search(text)
    return (fenced.group(1) if fenced else text).strip() or None


def template(conn: sqlite3.Connection, ref: PromptRef, default: str, required: tuple = ()) -> str:
    """O modelo do doc, ou o padrão se faltar algum campo obrigatório (`{body}` etc.)."""
    text = section_text(conn, ref)
    if text is None:
        return default
    missing = [r for r in required if "{" + r + "}" not in text]
    if missing:
        log.warning("prompt %s#%s sem o campo %s: usando o padrão", ref.doc_id, ref.section, ", ".join("{" + m + "}" for m in missing))
        return default
    return text


def render(text: str, default: str, **fields: str) -> str:
    """Preenche os campos; chave desconhecida ou mal formada no doc cai no padrão (que o código garante preencher)."""
    try:
        return text.format(**fields)
    except (KeyError, IndexError, ValueError):
        log.warning("prompt com chave desconhecida ou mal formada: usando o padrão")
        return default.format(**fields)
