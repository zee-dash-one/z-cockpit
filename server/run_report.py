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
            ("precisa", re.compile(r"^PRECISA DE VOC[EÊ]\s*:?\s*$", re.I)))
START = re.compile(r"^RELAT[OÓ]RIO\s*:?\s*$", re.I)
END = re.compile(r"^FIM\s*$", re.I)

# Texto que os prompts de despacho acrescentam; o parser acima lê exatamente esse formato.
PROMPT_TAIL = (" Ao terminar, escreva no fim da resposta um relatório em linhas separadas: a linha RELATORIO, a linha FEITO: "
               "seguida de itens começando por \"- \", a linha NAO FEITO: com itens, a linha PRECISA DE VOCE: com itens e a "
               "linha FIM (use \"- nada\" onde não houver). Seja honesto: o que falhou ou ficou pela metade vai em NAO FEITO.")


def _item(line: str) -> str:
    return redact(line.lstrip("-*• ").strip())[:MAX_ITEM]


def extract(text: str) -> dict:
    lines = [l.strip() for l in str(text or "").replace("\r", "").split("\n")]
    start = next((i for i in range(len(lines) - 1, -1, -1) if START.match(lines[i])), None)
    if start is None:
        tail = redact("\n".join(l for l in lines if l))[-MAX_TAIL:].strip()
        return {"structured": False, "text": tail, "feito": [], "nao_feito": [], "precisa": []}
    out = {"structured": True, "feito": [], "nao_feito": [], "precisa": []}
    current = None
    for line in lines[start + 1:]:
        if END.match(line):
            break
        head = next((key for key, rx in HEADINGS if rx.match(line)), None)
        if head:
            current = head
        elif current and line:
            item = _item(line)
            if item and not EMPTY.match(item) and len(out[current]) < MAX_ITEMS:
                out[current].append(item)
    return out


def git_facts(cwd: str, since_iso: str, run: Callable = subprocess.run) -> Optional[dict]:
    """Commits feitos desde `since_iso` e quantos arquivos seguem sem commit; None se não deu para ler."""
    def git(*args):
        r = run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            raise OSError("git falhou")
        return r.stdout
    try:
        commits = [l.strip() for l in git("log", f"--since={since_iso}", "--format=%h %s", "-n", "10").splitlines() if l.strip()]
        dirty = len([l for l in git("status", "--porcelain").splitlines() if l.strip()])
    except (OSError, subprocess.SubprocessError):
        return None
    return {"commits": [redact(c)[:120] for c in commits], "dirty": dirty}


def needs_attention(report: dict) -> bool:
    """Terminou, mas não está 100% pronto: sobrou algo, o relatório não veio no formato ou o git não bate."""
    if not report:
        return False
    if not report.get("structured") or report.get("nao_feito") or report.get("precisa"):
        return True
    git = report.get("git")
    return bool(git) and (not git.get("commits") or git.get("dirty", 0) > 0)
