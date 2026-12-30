"""Relatório final de uma execução de agente: o que ele diz que fez, o que não fez, o que precisa do Hil,
mais os fatos do git (commits novos e arquivos ainda sem commit). Puro: sem banco, sem rede."""

from __future__ import annotations

import re
import subprocess
from typing import Callable, Optional

from server.collectors._util import redact

MAX_ITEMS = 30
MAX_ITEM = 300
MAX_TAIL = 1500
EMPTY = re.compile(r"^(nada|nenhum|nenhuma|n/a|-|—)\.?$", re.I)
HEADINGS = (("feito", re.compile(r"^FEITO\s*:?\s*$", re.I)),
            ("nao_feito", re.compile(r"^N[AÃ]O FEITO\s*:?\s*$", re.I)),
            ("precisa", re.compile(r"^PRECISA DE VOC[EÊ]\s*:?\s*$", re.I)),
            ("encaminhamento", re.compile(r"^ENCAMINHAMENTO\s*:?\s*$", re.I)))
DELEGATE_HEAD = re.compile(r"^DELEGAR\s*:?\s*$", re.I)
START = re.compile(r"^RELAT[OÓ]RIO\s*:?\s*$", re.I)
END = re.compile(r"^FIM\s*$", re.I)
MAX_DELEGATIONS = 5
EPHEMERAL = ("__pycache__/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", "node_modules/.cache/")
_KEYS = {"projeto": "target", "destino": "target", "escopo": "target", "modo": "mode", "titulo": "title", "título": "title",
         "detalhe": "detail", "descricao": "detail", "descrição": "detail", "agente": "agent"}

# Texto que os prompts de despacho acrescentam; o parser acima lê exatamente esse formato.
PROMPT_TAIL = (" Ao terminar, escreva no fim da resposta um relatório em linhas separadas: a linha RELATORIO, a linha FEITO: "
               "seguida de itens começando por \"- \", a linha NAO FEITO: com itens, a linha PRECISA DE VOCE: com itens e a "
               "linha ENCAMINHAMENTO: com itens e a linha FIM (use \"- nada\" onde não houver). Use NAO FEITO só para aceite pendente desta tarefa. Antes de fechar, confira o impacto na próxima etapa. Resolva o que couber nesta execução e atualize a próxima tarefa pelo cockpit se autorizado. Em ENCAMINHAMENTO, cite a tarefa seguinte, o que pode avançar e o que depende de decisão. Para bloqueios, informe responsável, ação concreta e condição de saída. Em PRECISA DE VOCE, deixe a decisão pronta para aprovar."
               " Se faltar apenas reiniciar a API já instalada do Cockpit, escreva um item isolado "
               "\"- Reiniciar Cockpit\" em PRECISA DE VOCE para oferecer o botão ao Hil. Se faltar instalar código, informe o deploy necessário."
               " Resolva aqui tudo o que couber neste repositório e commite. Só se o objetivo exigir mudança em OUTRO projeto, "
               "acrescente antes do FIM a linha DELEGAR: e, abaixo, \"- projeto: <slug> | modo: handoff ou retomar | titulo: ... | "
               "detalhe: ...\" (handoff: o que falta lá é o fim da tarefa; retomar: você precisa do resultado para continuar). "
               "O cockpit cria e segue a tarefa; não peça ao Hil para criá-la nem delegue dentro do mesmo projeto.")


def _item(line: str) -> str:
    return redact(line.lstrip("-*• ").strip())[:MAX_ITEM]


def parse_delegation(line: str) -> Optional[dict]:
    """`- projeto: x | modo: handoff | titulo: y | detalhe: z` -> {target, mode, title, detail[, agent]}; None se faltar campo."""
    parts = [p.strip() for p in line.lstrip("-*• ").split("|")]
    out: dict = {}
    for part in parts:
        key, sep, value = part.partition(":")
        field = _KEYS.get(key.strip().lower())
        if sep and field:
            out[field] = redact(value.strip())[:1500 if field == "detail" else 200]
    return out if out.get("target") and out.get("title") else None


def extract(text: str) -> dict:
    lines = [l.strip() for l in str(text or "").replace("\r", "").split("\n")]
    start = next((i for i in range(len(lines) - 1, -1, -1) if START.match(lines[i])), None)
    if start is None:
        tail = redact("\n".join(l for l in lines if l))[-MAX_TAIL:].strip()
        return {"structured": False, "text": tail, "feito": [], "nao_feito": [], "precisa": []}
    out = {"structured": True, "feito": [], "nao_feito": [], "precisa": [], "encaminhamento": [], "delegar": []}
    current = None
    for line in lines[start + 1:]:
        if END.match(line):
            break
        head = next((key for key, rx in HEADINGS if rx.match(line)), None)
        if head:
            current = head
        elif DELEGATE_HEAD.match(line):
            current = "delegar"
        elif current == "delegar" and line:
            item = parse_delegation(line)
            if item and len(out["delegar"]) < MAX_DELEGATIONS and not EMPTY.match(line.lstrip("-*• ").strip()):
                out["delegar"].append(item)
        elif current and line:
            item = _item(line)
            if item and not EMPTY.match(item) and len(out[current]) < MAX_ITEMS:
                out[current].append(item)
    return out


COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
MAX_FILES = 500


def git_facts(cwd: str, since_iso: str, run: Callable = subprocess.run) -> Optional[dict]:
    """Commits feitos desde `since_iso`, arquivos tocados por eles e quantos arquivos seguem sem commit; None se não deu para ler."""
    def git(*args):
        r = run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            raise OSError("git falhou")
        return r.stdout
    try:
        raw = [l.strip() for l in git("log", f"--since={since_iso}", "--format=%h %s", "-n", "10").splitlines() if l.strip()]
        commits = [redact(c)[:120] for c in raw]
        head, files = None, []
        if commits:
            found = git("log", f"--since={since_iso}", "--format=%H", "-n", "1").strip().splitlines()
            candidate = found[0].strip() if found else ""
            if COMMIT_RE.match(candidate):
                head = candidate
            touched = git("log", f"--since={since_iso}", "--name-only", "--format=", "-n", "10").splitlines()
            files = sorted({redact(l.strip())[:300] for l in touched if l.strip()})[:MAX_FILES]
        dirty = len([l for l in git("status", "--porcelain", "--untracked-files=all").splitlines()
                     if l.strip() and not any(e in l[3:] for e in EPHEMERAL)])
    except (OSError, subprocess.SubprocessError):
        return None
    return {"commits": commits, "dirty": dirty, "head": head, "files": files}


def unfinished(report: Optional[dict]) -> bool:
    """O agente disse que sobrou algo (NAO FEITO) ou que precisa do Hil: a tarefa não vira `feita`.

    Relatório fora do formato não conta aqui (o processo terminou bem e não há o que ler); a tela já avisa
    por `needs_attention`."""
    if report and report.get("delegations") and not (report.get("nao_feito") or report.get("precisa")):
        return False        # delegou o resto: a tarefa fica `aguardando`, não volta para `aberta` como pendência
    return bool(report) and report.get("structured") is True and bool(report.get("nao_feito") or report.get("precisa"))


def brief(report: Optional[dict], limit: int = 900) -> str:
    """Resumo do relatório para o prompt da próxima execução (já redigido pelo extract)."""
    if not report:
        return ""
    if not report.get("structured"):
        text = str(report.get("text") or "").strip()
        if not text:
            return ""
        out = "(sem relatório no formato) " + text
        return out if len(out) <= limit else out[:max(0, limit - 20)] + "\n[texto cortado]"
    lines: list[str] = []
    for key, title in (("feito", "FEITO"), ("nao_feito", "NÃO FEITO"), ("precisa", "PRECISA DE VOCÊ"),
                       ("encaminhamento", "ENCAMINHAMENTO")):
        items = report.get(key) or []
        if items:
            lines.append(title + ":")
            lines += ["- " + str(i) for i in items]
    git = report.get("git")
    if git:
        commits = git.get("commits") or []
        lines.extend("GIT: " + commit for commit in commits[:3])
        lines.append("GIT: %d arquivo(s) sem commit" % git.get("dirty", 0))
    out = "\n".join(lines)
    return out if len(out) <= limit else out[:max(0, limit - 20)] + "\n[texto cortado]"


def needs_attention(report: dict) -> bool:
    """Terminou, mas não está 100% pronto: sobrou algo, o relatório não veio no formato ou o git não bate."""
    if not report:
        return False
    if not report.get("structured") or report.get("nao_feito") or report.get("precisa"):
        return True
    git = report.get("git")
    return bool(git) and (not git.get("commits") or git.get("dirty", 0) > 0)
