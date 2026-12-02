"""Modelos fixos de job, definidos no servidor. A UI escolhe o id; kind, payload e projeto vêm daqui.

Nenhum campo vem do cliente. `deploy`, `backup` e `restart_service` só ficam disponíveis se o alvo
existir na allowlist do servidor (server/jobs_core.load_targets).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from server import jobs_core as jc
from server import prompt_store
from server.prompt_store import PromptRef


@dataclass(frozen=True)
class Template:
    id: str
    title: str
    kind: str
    payload: tuple          # pares (chave, valor): imutável
    project: Optional[str] = None

    def payload_dict(self, conn=None) -> dict:
        d = dict(self.payload)
        if self.project:
            d["project"] = self.project
        ref = PROMPT_DOCS.get(self.id)
        if conn is not None and ref is not None and "prompt" in d:
            d["prompt"] = prompt_store.template(conn, ref, d["prompt"])   # o doc é a fonte; o texto do código é o plano B
        return d


# O prompt de cada modelo de agente vive no doc de prompts (tag `prompt`), editável na tela Conhecimento.
PROMPT_DOCS = {
    "agent-triage-light": PromptRef("z-cockpit", "cockpit.prompts-despacho", "modelo-triagem-leve"),
    "agent-review-heavy": PromptRef("z-cockpit", "cockpit.prompts-despacho", "modelo-revisão-pesada"),
}

TEMPLATES: tuple[Template, ...] = (
    Template("agent-triage-light", "Triagem leve das tarefas abertas (codex, somente leitura)", "run_agent",
             (("agent", "codex"), ("tier", "light"),
              ("prompt", "Liste as tarefas abertas dos projetos ativos do z-cockpit por prioridade e aponte riscos. "
                         "Somente leitura: não edite nenhum arquivo."))),
    Template("agent-review-heavy", "Revisão pesada do z-cockpit (claude, somente leitura)", "run_agent",
             (("agent", "claude"), ("tier", "heavy"),
              ("prompt", "Revise o repositório z-cockpit em busca de bugs e riscos de segurança. "
                         "Somente leitura: apenas relate os achados.")),
             project="z-cockpit"),
    Template("backup-cockpit", "Backup do banco do z-cockpit", "backup", (("target", "z-cockpit"),)),
    Template("deploy-cockpit", "Deploy do z-cockpit", "deploy", (("target", "z-cockpit"),)),
    Template("restart-cockpit", "Reiniciar o serviço z-cockpit", "restart_service", (("target", "z-cockpit"),)),
)
BY_ID = {t.id: t for t in TEMPLATES}


def availability(t: Template, targets: dict[str, dict[str, str]]) -> tuple[bool, Optional[str]]:
    if t.kind == "run_agent":
        return True, None
    if dict(t.payload)["target"] in targets[t.kind]:
        return True, None
    return False, "alvo fora da allowlist do servidor"


def describe(t: Template, targets: dict[str, dict[str, str]]) -> dict:
    ok, why = availability(t, targets)
    return {"id": t.id, "title": t.title, "kind": t.kind, "project": t.project,
            "needs_double_confirm": t.kind in jc.DOUBLE_CONFIRM_KINDS, "available": ok, "unavailable_reason": why}
