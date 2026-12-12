"""Identificador legível de uma tarefa: `projeto#código` (ou `servidor#código`) e o link que abre a tarefa na tela.

O `id` numérico do banco é interno: só serve nos caminhos da API. Quem fala com uma pessoa (agente, relatório,
mensagem) cita sempre o `ref` completo, com o `url`, porque o código sozinho (`05`) existe em todo projeto."""
import os
from typing import Optional
from urllib.parse import quote

APP_URL = os.environ.get("COCKPIT_PUBLIC_URL", "https://z-server-01.mandrill-court.ts.net/cockpit/app/").rstrip("/") + "/"


def task_ref(scope: str, slug: Optional[str], code: str) -> str:
    return f"{slug}#{code}" if scope == "projeto" and slug else f"servidor#{code}"


def task_url(ref: str) -> str:
    return f"{APP_URL}#/tarefas?q={quote(ref, safe='')}"


def doc_url(doc_id: str) -> str:
    return f"{APP_URL}#/conhecimento/{quote(doc_id, safe='.-_')}"
