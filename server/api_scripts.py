"""Curated script inventory. Editing prepares a review task and never runs code."""
import difflib
import hashlib
from pathlib import Path
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from server.api_run_grants import local_owner_dependency
from server.api_tasks import TaskCreate, create_task
from server.auth import Principal, require_principal
from server.collectors._util import redact
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/scripts", tags=["scripts"])
require_owner = local_owner_dependency("edição de scripts")
ROOT = Path("/data/git/z-one/custo-zero")
FOLDER = "automacao/pipeline-noticias/esteira"
SCRIPTS = {
    "rotina_semanal.sh": ("Coleta semanal", ("Rotina coleta-noticias",), ("rodar_coleta.sh",), ("podar_brutas.py (após sucesso)",)),
    "rodar_coleta.sh": ("Coleta principal", ("rotina_semanal.sh", "Execução manual"), ("coletor.py", "carregar_portal.py", "triagem_malice.py"), ("Retorna à rotina semanal",)),
    "coletor.py": ("Leitura e filtros dos feeds", ("rodar_coleta.sh", "busca_setores.py (importação Python)"), ("RSS/Atom", "pautas.py", "aderencia.py", "portao.py"), ("carregar_portal.py (CSV consumido pelo orquestrador)",)),
    "carregar_portal.py": ("Importação no painel", ("rodar_coleta.sh",), ("API do Reserva em Dia", "portao.py"), ("triagem_malice.py (IDs entregues ao orquestrador)",)),
    "gancho_busca.py": ("Gancho de busca complementar", ("Botão de busca do portal",), ("busca_setores.py",), ()),
    "busca_setores.py": ("Busca complementar", ("gancho_busca.py", "busca_setores.sh"), ("Google Notícias", "coletor.py", "carregar_d1.py"), ("Atualiza o pedido de busca",)),
    "carregar_d1.py": ("Importação no D1", ("busca_setores.py", "Execução manual"), ("Wrangler D1", "portao.py"), ("triagem_malice.py (espelho, quando habilitada)",)),
    "triagem_malice.py": ("Pré-triagem editorial", ("rodar_coleta.sh", "carregar_d1.py", "Execução manual"), ("MALICE via Hermes (LLM)", "estudo_triagem.py", "hermes_triagem.py"), ("Grava notas e motivos no espelho",)),
    "podar_brutas.py": ("Poda e restauração de notícias brutas", ("rotina_semanal.sh", "Execução manual"), ("SQLite do espelho", "Backup local"), ()),
}


@router.get("", dependencies=[Depends(require_principal)])
def catalog() -> dict:
    return {"scripts": [
        {"name": name, "path": f"{FOLDER}/{name}", "project": "custo-zero",
         "project_label": "Reserva em Dia", "language": "Shell" if name.endswith(".sh") else "Python",
         "description": description, "called_by": list(callers), "calls": list(calls), "after": list(after)}
        for name, (description, callers, calls, after) in SCRIPTS.items()
    ]}


@router.get("/{name}", dependencies=[Depends(require_owner)])
def source(name: str) -> dict:
    if name not in SCRIPTS:
        raise HTTPException(404, "Script fora do catálogo")
    path = ROOT / FOLDER / name
    if path.resolve() != path or not path.is_file():
        raise HTTPException(404, "Arquivo indisponível")
    with path.open("rb") as file:
        data = file.read(65537)
    if len(data) > 65536:
        raise HTTPException(413, "Script excede 64 KB")
    content = data.decode("utf-8")
    return {"content": content, "revision": hashlib.sha256(data).hexdigest()}


class Proposal(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    content: str = Field(max_length=65536)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/{name}/propose", status_code=201, dependencies=[Depends(require_write)])
def propose(name: str, body: Proposal, principal: Principal = Depends(require_owner),
            conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    current = source(name)
    if current["revision"] != body.revision:
        raise HTTPException(409, "O script mudou. Reabra o editor antes de propor a edição.")
    if current["content"] == body.content:
        raise HTTPException(422, "Nenhuma alteração")
    path = f"{FOLDER}/{name}"
    patch = "\n".join(difflib.unified_diff(current["content"].splitlines(), body.content.splitlines(),
                                          f"a/{path}", f"b/{path}", lineterm=""))
    return create_task(TaskCreate(scope="projeto", project="custo-zero", status="proposta",
                                  title=f"Revisar alteração em {name}",
                                  body=f"{redact(body.reason)}\n\nRevisão de base: `{body.revision}`\n\n"
                                       f"````diff\n{redact(patch)}\n````"),
                       principal, conn)
