"""Importador dos .todo/ para o cérebro de tarefas (tarefa 08).

Só dry-run por enquanto: lê os arquivos, normaliza e gera um relatório.
Não grava no banco nem altera nenhum repo. A gravação entra depois, com confirmação do Hil.

Uso:
    python -m server.todo_import --dry-run --report relatorio.json [--root /data/git/z-one]
"""

from __future__ import annotations

import argparse
import sqlite3
import hashlib
import json
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_ROOT = Path("/data/git/z-one")

# Ordem importa: a primeira regra que casar vence.
# "pendente" vem antes de "aceit" para não virar "feita" em "pendente de aceite".
# O status vem do INÍCIO da linha de status: vence a palavra que aparece primeiro.
# Assim "concluída ... diagnóstico pendente" continua feita, e não aberta.
STATUS_RULES = [
    ("descartada", r"obsolet|substitu|descart|cancel|supersed|superad"),
    ("aberta", r"pendente|rascunho|aberta|aberto|em discuss|proposta|decis|aguardando|backlog"),
    ("em_andamento", r"andamento|em execu|fazendo"),
    ("feita", r"feita|feito|conclu|done|pronta|pronto"),
]
STATUS_PREFIX_CHARS = 60

# Tabula rasa (decisão do Hil, 01/12/2026): só entra arquivo criado nos últimos WINDOW_DAYS dias.
# Tudo o que é mais antigo fica de fora, em qualquer projeto.
WINDOW_DAYS = 4

# Projeto fora da importação. devotio: o Hil ignora as pendências antigas dele.
EXCLUDED_PROJECTS = {"devotio": "pendências antigas ignoradas pelo Hil"}

# Status confirmados pelo Hil (01/12/2026) para arquivos da janela sem linha de status.
# Chave: "projeto/.todo/arquivo". Valor: status final.
CONFIRMED_STATUS = {
    "z-cockpit/.todo/01-fundacao.md": "em_andamento",
    "z-cockpit/.todo/02-coletores.md": "aberta",
    "z-cockpit/.todo/03-agentes-aprovacoes.md": "aberta",
    "z-cockpit/.todo/04-infra-conhecimento.md": "aberta",
    "z-cockpit/.todo/05-publicacao.md": "em_andamento",
    "z-cockpit/.todo/06-bancos-sqlite.md": "aberta",
    "z-cockpit/.todo/07-cofre.md": "aberta",
    "z-cockpit/.todo/08-cerebro-tarefas.md": "aberta",
}

NOT_TASK_NAMES = re.compile(r"^(readme|index)\b", re.I)
GUIDE_NAMES = re.compile(r"leia|leia-me|00-", re.I)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn").lower()


@dataclass
class TaskRecord:
    project: str
    file: str
    kind: str                      # tarefa | guia | indice | nao_tarefa
    code: str | None = None
    title: str | None = None
    raw_status: str | None = None
    status: str | None = None      # status mapeado
    open_items: int = 0
    done_items: int = 0
    source_hash: str | None = None
    flags: list[str] = field(default_factory=list)


def _classify_file(name: str) -> str:
    if NOT_TASK_NAMES.match(name):
        return "indice"
    if GUIDE_NAMES.search(name):
        return "guia"
    if not name.endswith(".md"):
        return "nao_tarefa"
    return "tarefa"


def _title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip()
            # remove prefixo de numeração: "01 — ", "01 - ", "34-"
            title = re.sub(r"^\d+\s*[-—–:.]\s*", "", title)
            return title.strip("* ").strip() or fallback
    return fallback


def _raw_status(text: str) -> str | None:
    m = re.search(r"(?im)^\W*status\W*:\W*(.+)$", text)
    if not m:
        return None
    return m.group(1).replace("*", "").strip()


def _map_status(raw: str) -> str | None:
    n = _norm(raw)[:STATUS_PREFIX_CHARS]
    best: tuple[int, str] | None = None
    for status, pattern in STATUS_RULES:
        m = re.search(pattern, n)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), status)
    return best[1] if best else None


def creation_timestamp(path: Path) -> tuple[float, str]:
    """Data de criação: primeiro commit do arquivo no git; sem git, a mtime do arquivo."""
    repo = path.parents[1]
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "log", "--diff-filter=A", "--follow", "--format=%ct",
             "--", str(path.relative_to(repo))],
            capture_output=True, text=True, timeout=20,
        ).stdout.split()
        if out:
            return float(out[-1]), "git"
    except (OSError, subprocess.SubprocessError):
        pass
    return path.stat().st_mtime, "mtime"


def in_window(path: Path, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    ts, _ = creation_timestamp(path)
    return ts >= now - WINDOW_DAYS * 86400


def _parse_task(project: str, path: Path) -> TaskRecord:
    text = path.read_text(encoding="utf-8", errors="replace")
    name = path.name
    kind = _classify_file(name)
    rec = TaskRecord(project=project, file=str(path.relative_to(path.parents[1])), kind=kind)
    rec.source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    key = f"{project}/{rec.file}"
    if kind == "nao_tarefa" and re.search(r"anterior|antig|obsolet", name, re.I):
        rec.flags.append("obsoleta_candidata")
    if kind != "tarefa":
        return rec

    if re.search(r"anterior|antig|obsolet", name, re.I):
        rec.flags.append("obsoleta_candidata")
    m = re.match(r"^(\d+)", name)
    rec.code = m.group(1).zfill(2) if m else None
    if rec.code is None:
        rec.flags.append("sem_codigo")
    rec.title = _title(text, fallback=path.stem)
    rec.open_items = len(re.findall(r"(?m)^\s*[-*]\s*\[ \]", text))
    rec.done_items = len(re.findall(r"(?mi)^\s*[-*]\s*\[x\]", text))

    raw = _raw_status(text)
    rec.raw_status = raw
    if raw:
        rec.status = _map_status(raw)
        if rec.status is None:
            rec.flags.append("status_indefinido")
            rec.status = "aberta"
    else:
        rec.flags.append("sem_status")
        if rec.done_items and not rec.open_items:
            rec.status = "feita"
            rec.flags.append("feita_inferida_do_checklist")
        else:
            rec.status = "aberta"

    if key in CONFIRMED_STATUS:
        rec.status = CONFIRMED_STATUS[key]
        rec.flags = [f for f in rec.flags if f not in ("sem_status", "status_indefinido")]
        rec.flags.append("status_confirmado")
    if rec.status == "descartada":
        rec.flags.append("obsoleta_candidata")
    if rec.status == "feita":
        rec.flags.append("historico")
    return rec


def scan(root: Path) -> list[TaskRecord]:
    records: list[TaskRecord] = []
    for proj in sorted(root.iterdir()):
        todo = proj / ".todo"
        if not proj.is_dir() or proj.name.startswith(".") or not todo.is_dir():
            continue
        if proj.name in EXCLUDED_PROJECTS:
            continue
        for path in sorted(todo.iterdir()):
            if not path.is_file():
                continue
            if not in_window(path):
                records.append(TaskRecord(project=proj.name, file=str(path.relative_to(proj)),
                                          kind="fora_da_janela"))
                continue
            records.append(_parse_task(proj.name, path))
    return records


def summarize(records: list[TaskRecord]) -> dict:
    by_project: dict[str, Counter] = defaultdict(Counter)
    flags: Counter = Counter()
    for r in records:
        if r.kind == "fora_da_janela":
            by_project[r.project]["[fora_da_janela]"] += 1
        elif r.kind == "tarefa":
            by_project[r.project][r.status or "?"] += 1
        else:
            by_project[r.project][f"[{r.kind}]"] += 1
        flags.update(r.flags)
    return {
        "total_files": len(records),
        "por_projeto": {p: dict(c) for p, c in sorted(by_project.items())},
        "flags": dict(flags),
        "obsoletas_candidatas": [
            f"{r.project}/{r.file}" for r in records if "obsoleta_candidata" in r.flags
        ],
        "para_revisar": [
            f"{r.project}/{r.file}: {','.join(r.flags)}"
            for r in records
            if set(r.flags) & {"status_indefinido", "sem_codigo", "sem_status", "obsoleta_candidata", "nao_tarefa"}
        ],
    }


def apply_records(records: list[TaskRecord], root: Path, db_path: str) -> dict:
    """Grava as tarefas da janela. Idempotente: tarefa existente (projeto + código) é pulada."""
    conn = sqlite3.connect(db_path, timeout=5)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    counts = Counter()
    try:
        for r in records:
            if r.kind != "tarefa":
                continue
            if r.code is None or r.status is None:
                counts["pulada_sem_codigo_ou_status"] += 1
                continue
            project = conn.execute("SELECT id FROM projects WHERE slug = ?", (r.project,)).fetchone()
            if project is None:
                counts["pulada_projeto_inexistente"] += 1
                continue
            exists = conn.execute(
                "SELECT 1 FROM tasks WHERE scope = 'projeto' AND project_id = ? AND code = ?",
                (project[0], r.code),
            ).fetchone()
            if exists:
                counts["ja_existia"] += 1
                continue
            body = (root / r.project / r.file).read_text(encoding="utf-8", errors="replace")
            conn.execute(
                "INSERT INTO tasks (scope, project_id, code, title, status, body, origin, source_hash, completed_at) "
                "VALUES ('projeto', ?, ?, ?, ?, ?, ?, ?, ?)",
                (project[0], r.code, r.title or r.code, r.status, body,
                 f"import:{r.file}", r.source_hash,
                 "now" if r.status == "feita" else None),
            )
            conn.execute(
                "INSERT INTO task_events (task_id, task_ref, actor, action, detail_json) "
                "VALUES (last_insert_rowid(), ?, 'import', 'import', ?)",
                (f"{r.project}#{r.code}", json.dumps({"file": r.file, "source_hash": r.source_hash})),
            )
            counts["criada"] += 1
        conn.commit()
    finally:
        conn.close()
    return dict(counts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="só lê e relata (obrigatório nesta versão)")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--report", type=Path, help="grava o relatório completo em JSON")
    ap.add_argument("--apply", action="store_true", help="grava as tarefas da janela no banco indicado por --db")
    ap.add_argument("--db", help="caminho do banco (obrigatório com --apply)")
    args = ap.parse_args(argv)

    if args.apply:
        if not args.db:
            print("--apply exige --db", file=sys.stderr)
            return 2
        records = scan(args.root)
        result = apply_records(records, args.root, args.db)
        print("Gravação:", result)
        return 0

    if not args.dry_run:
        print("Use --dry-run (relatório) ou --apply --db <caminho> (gravação).", file=sys.stderr)
        return 2

    records = scan(args.root)
    summary = summarize(records)
    if args.report:
        payload = {"summary": summary, "files": [asdict(r) for r in records]}
        args.report.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Arquivos lidos: {summary['total_files']}")
    for proj, motivo in EXCLUDED_PROJECTS.items():
        print(f"  fora da importação: {proj} ({motivo})")
    for proj, counts in summary["por_projeto"].items():
        print(f"  {proj}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print("Flags:", summary["flags"])
    print("Obsoletas candidatas:", len(summary["obsoletas_candidatas"]))
    for item in summary["obsoletas_candidatas"]:
        print("   -", item)
    print("Para revisar:", len(summary["para_revisar"]))
    for item in summary["para_revisar"]:
        print("   -", item)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
