"""Relatório final de uma execução de agente: o que ele diz que fez, o que não fez, o que precisa do Hil,
mais os fatos do git (commits novos e arquivos ainda sem commit). Puro: sem banco, sem rede."""

from __future__ import annotations

import re
import subprocess
from collections import Counter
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
               "linha ENCAMINHAMENTO: com itens e a linha FIM (use \"- nada\" onde não houver). Atenção: qualquer item em NAO FEITO ou PRECISA DE VOCE mantém a tarefa aberta. "
               "Trate a tarefa como uma entrega: se o aceite não estiver escrito, defina-o antes de começar e julgue só por ele. "
               "Use NAO FEITO só para aceite pendente desta tarefa. Em PRECISA DE VOCE, ponha só a decisão que impede esse aceite agora, pronta para aprovar. "
               "Vão em ENCAMINHAMENTO, nunca nas duas anteriores: decisões futuras ou que esperam dados, testes em aparelho físico fora do aceite, "
               "achados fora do escopo e assuntos de outras tarefas. "
               "Antes de fechar, confira o impacto na próxima etapa. Resolva o que couber nesta execução e atualize a próxima tarefa pelo cockpit se autorizado. Em ENCAMINHAMENTO, cite a tarefa seguinte, o que pode avançar e o que depende de decisão. Para bloqueios, informe responsável, ação concreta e condição de saída."
               " Se faltar apenas reiniciar a API já instalada do Cockpit, escreva um item isolado "
               "\"- Reiniciar Cockpit\" em PRECISA DE VOCE para oferecer o botão ao Hil. Se faltar instalar código, informe o deploy necessário."
               " Resolva aqui tudo o que couber neste repositório e commite. Só se precisar de mudança em OUTRO projeto, "
               "acrescente antes do FIM a linha DELEGAR: e, abaixo, \"- projeto: <slug> | modo: handoff, retomar ou paralelo | titulo: ... | "
               "detalhe: ...\" (handoff: o que falta lá é o fim da tarefa, então deixe NAO FEITO e PRECISA DE VOCE vazios; "
               "retomar: você precisa do resultado para continuar; paralelo: trabalho lateral que não segura esta tarefa). "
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
        def recent(*refs):
            return [l.strip() for l in git("log", *refs, f"--since={since_iso}", "--format=%h %s", "-n", "10").splitlines()
                    if l.strip()]
        raw, refs = recent(), ()
        if not raw:     # projects that work on another branch (e.g. `dev` in a worktree)
            refs = ("--branches",)
            raw = recent(*refs)
        commits = [redact(c)[:120] for c in raw]
        head, files = None, []
        if commits:
            if not refs:    # `head` feeds delivery actions: only a commit of the checkout may be deployed
                found = git("log", f"--since={since_iso}", "--format=%H", "-n", "1").strip().splitlines()
                candidate = found[0].strip() if found else ""
                if COMMIT_RE.match(candidate):
                    head = candidate
            touched = git("log", *refs, f"--since={since_iso}", "--name-only", "--format=", "-n", "10").splitlines()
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


SUMMARY_MARK = "[relatório anterior resumido para caber"
PREVIOUS_HEAD = "Relatório da execução anterior desta tarefa:"
_SUMMARIZED = re.compile(re.escape(PREVIOUS_HEAD) + r"\n(?:Job anterior falhou[^\n]*\n)?" + re.escape(SUMMARY_MARK))
TITLES = {"precisa": "PRECISA DE VOCÊ", "nao_feito": "NÃO FEITO", "encaminhamento": "ENCAMINHAMENTO", "feito": "FEITO"}
LINK = re.compile(r"\[([^\]\n]+)\]\(https?://[^)\s]+\)")     # no resumo fica só o rótulo do link
ITEM_WIDTHS = (MAX_ITEM, 200, 140, 90, 60)     # largura de cada item: do texto inteiro ao mais curto


def _clip(text: str, width: int) -> str:
    """Encurta no fim de uma palavra, com reticências."""
    if len(text) <= width:
        return text
    cut = text[:width - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[width // 2:] else cut).rstrip(" ,.;:") + "…"


def _git_lines(report: dict) -> list[str]:
    git = report.get("git")
    if not git:
        return []
    return ["GIT: " + c for c in (git.get("commits") or [])[:3]] + ["GIT: %d arquivo(s) sem commit" % git.get("dirty", 0)]


def _full(report: dict) -> str:
    if not report.get("structured"):
        text = str(report.get("text") or "").strip()
        return "(sem relatório no formato) " + text if text else ""
    lines: list[str] = []
    for key in ("feito", "nao_feito", "precisa", "encaminhamento"):
        items = report.get(key) or []
        if items:
            lines += [TITLES[key] + ":", *("- " + str(i) for i in items)]
    return "\n".join(lines + _git_lines(report))


def _sections(groups: dict, shown: dict, width: int) -> list[str]:
    lines: list[str] = []
    for key, items in groups.items():
        if not items:
            continue
        lines.append(TITLES[key] + ":")
        lines += ["- " + _clip(text, width) + (f" ({n} vezes)" if n > 1 else "") for text, n in items[:shown[key]]]
        left = sum(n for _, n in items[shown[key]:])
        if left:
            lines.append(f"(+{left} itens)")
    return lines


def brief(report: Optional[dict], limit: int = 900, job_id: Optional[int] = None) -> str:
    """Relatório para o prompt da próxima execução (já redigido pelo extract).

    Se cabe, vai inteiro. Se não, vira um resumo por regras (sem modelo) que começa avisando que é resumo: junta itens
    repetidos, troca links pelo rótulo, encurta os longos e, por último, deixa itens de fora, começando pelo que já foi feito. O que falta e o
    que depende do Hil saem por último. Se só o aviso cabe, vai só ele.
    """
    full = _full(report) if report else ""
    if len(full) <= limit:
        return full
    notice = SUMMARY_MARK + (f"; o completo está no job #{job_id} do cockpit]" if job_id else "]")
    room = limit - len(notice) - 1
    if room < 0:
        return ""
    if not report.get("structured"):
        gap = " […] "
        if room <= len(gap) + 20:
            return notice
        head = (room - len(gap)) // 3
        return notice + "\n" + full[:head].rstrip() + gap + full[-(room - len(gap) - head):].lstrip()
    groups = {key: list(Counter(LINK.sub(r"\1", str(i)) for i in report.get(key) or []).items()) for key in TITLES}
    git = _git_lines(report)
    shown = {key: len(items) for key, items in groups.items()}
    text = ""
    for width in ITEM_WIDTHS:
        text = "\n".join(_sections(groups, shown, width) + git)
        if len(text) <= room:
            return notice + "\n" + text
    for key in reversed(TITLES):                 # feito, encaminhamento, não feito, precisa
        while shown[key]:
            shown[key] -= 1
            text = "\n".join(_sections(groups, shown, ITEM_WIDTHS[-1]) + git)
            if len(text) <= room:
                return notice + "\n" + text
    return notice


def previous_summarized(prompt: str) -> bool:
    """O prompt levou o relatório anterior resumido? Só olha depois do texto da tarefa, que pode citar o aviso."""
    return bool(_SUMMARIZED.search(str(prompt or "").partition("\nTAREFA>>>")[2]))


def needs_attention(report: dict) -> bool:
    """Terminou, mas não está 100% pronto: sobrou algo, o relatório não veio no formato ou o git não bate."""
    if not report:
        return False
    if not report.get("structured") or report.get("nao_feito") or report.get("precisa"):
        return True
    git = report.get("git")
    return bool(git) and (not git.get("commits") or git.get("dirty", 0) > 0)
