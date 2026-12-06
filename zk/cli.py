"""CLI do zk: build, validate, tree, find, show. Offline, só biblioteca padrão.

Uso (de qualquer repositório com .docs/):
    python3 /data/git/z-one/z-cockpit/zk [--root DIR] <comando> ...
    PYTHONPATH=/data/git/z-one/z-cockpit python3 -m zk <comando> ...

Saída: 0 ok; 1 erro de validação, nada encontrado ou índice desatualizado; 2 uso errado (sem .docs/).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from zk import core


def _fmt_tk(n: int) -> str:
    return f"~{n / 1000:.1f}k tk" if n >= 1000 else f"~{n} tk"


def _root(arg: Optional[str]) -> Optional[Path]:
    if arg:
        p = Path(arg)
        return p if (p / core.DOCS_DIR).is_dir() else None
    return core.find_root(Path.cwd())


def _out(s: str = "") -> None:
    sys.stdout.write(s + "\n")


def cmd_build(corpus: core.Corpus, a) -> int:
    issues = corpus.validate(check_index=False)
    errors = [i for i in issues if i.level == "error"]
    if a.check:
        p = corpus.root / core.DOCS_DIR / core.INDEX_FILE
        stale = corpus._check_index()
        if stale:
            _out(f"{p.relative_to(corpus.root)}: {stale[0].msg}")
            return 1
        _out("índice em dia")
        return 0
    try:
        p = core.write_index(corpus)
    except (PermissionError, OSError) as exc:
        sys.stderr.write(f"zk build: não gravei o índice: {exc}\n")
        return 1
    _out(f"{p.relative_to(corpus.root)}: {len(corpus.nodes())} nós, {len(corpus.legacy())} legados fora do índice")
    for i in errors:
        sys.stderr.write(f"erro {i.path}: {i.code} {i.msg}\n")
    return 1 if errors else 0


def cmd_validate(corpus: core.Corpus, a) -> int:
    issues = corpus.validate(check_index=not a.no_index)
    nerr = sum(1 for i in issues if i.level == "error")
    nwarn = len(issues) - nerr
    if a.json:
        _out(json.dumps({"errors": nerr, "warnings": nwarn, "issues": [i.as_dict() for i in issues]}, ensure_ascii=False))
    else:
        for i in sorted(issues, key=lambda x: (x.level != "error", x.path, x.line or 0)):
            where = f"{i.path}:{i.line}" if i.line else i.path
            _out(f"{'ERRO' if i.level == 'error' else 'aviso'} {where}: {i.code} {i.msg}")
        _out(f"{nerr} erro(s), {nwarn} aviso(s); {len(corpus.nodes())} nós, {len(corpus.legacy())} legados")
    return 1 if nerr or (a.strict and nwarn) else 0


def cmd_tree(corpus: core.Corpus, a) -> int:
    start = a.from_id or corpus.root_id
    if not start or start not in corpus.by_id:
        _out("sem raiz: crie .docs/INDEX.md com front matter (ver o guia de escrita)" if not a.from_id
             else f"id não encontrado: {a.from_id}")
        if a.legacy:
            _legacy(corpus)
        return 1
    seen: set[str] = set()

    def line(doc_id: str, prefix: str, branch: str, depth: int) -> None:
        d = corpus.by_id[doc_id]
        m = d.meta
        status = "" if m.get("status") == "stable" else f" ({m.get('status')})"
        _out(f"{prefix}{branch}{doc_id}  [{m.get('kind')}] {d.title}{status}  {_fmt_tk(d.tokens)}")
        if a.summary and m.get("summary"):
            pad = prefix + ("   " if branch.startswith("└") or not branch else "│  ")
            _out(f"{pad}  {m['summary']}")
        if doc_id in seen:
            return
        seen.add(doc_id)
        if a.depth is not None and depth >= a.depth:
            return
        kids = [k for k in corpus.children(doc_id) if k not in seen]
        sub = prefix + ("" if not branch else ("   " if branch.startswith("└") else "│  "))
        for n, k in enumerate(kids):
            line(k, sub, "└─ " if n == len(kids) - 1 else "├─ ", depth + 1)

    line(start, "", "", 0)
    if a.legacy:
        _legacy(corpus)
    return 0


def _legacy(corpus: core.Corpus) -> None:
    leg = corpus.legacy()
    if leg:
        _out(f"\nlegado sem front matter ({len(leg)}):")
        for d in leg:
            _out(f"  {d.path}  {d.title}  {_fmt_tk(d.tokens)}")


FIND_LIMIT_DEFAULT = 8
FIND_LIMIT_MAX = 50
NOT_FOUND_HINT = ("dica: 'zk tree --depth 2' mostra o mapa dos assuntos; tente termos alternativos "
                  "(sinônimo, singular, só o radical da palavra).")


FIND_BUDGET = 1100      # caracteres da lista de nós (sem --limit); o primeiro nó sai inteiro; nós seguintes perdem seções se estourar


def _find_block(r: dict, with_q: bool) -> list[str]:
    d = r["doc"]
    m = d.meta or {}
    ref = core.clean_line(d.id or d.path)
    line = f"{ref}  {_fmt_tk(d.tokens)}  [{m.get('kind') or 'legado'}] {core.clean_line(d.title, 70)}"
    if m.get("summary") and not with_q:
        line += f" — {core.clean_line(m['summary'], 120)}"
    out = [line]
    for h in r["hits"]:
        out.append(f"  {ref}#{h['section'].anchor}  {_fmt_tk(h['tokens'])}  {h['snippet']}")
    return out


def cmd_find(corpus: core.Corpus, a) -> int:
    res = core.search(corpus, q=a.q or "", tags=a.tag or [], kind=a.kind, status=a.status, sections=a.sections,
                      legacy=a.legacy)
    warns = core.parse_query(a.q)[1] if a.q else []
    limit = None if a.limit is None else max(1, min(a.limit, FIND_LIMIT_MAX))
    if a.json:
        for w in warns:
            sys.stderr.write(f"({w})\n")
        rows = []
        for r in (res if limit is None else res[:limit]):
            d = r["doc"]
            m = d.meta or {}
            rows.append({"id": d.id, "path": d.path, "title": d.title, "summary": m.get("summary"), "kind": m.get("kind"),
                         "status": m.get("status"), "tags": list(m.get("tags") or []), "bytes": d.nbytes,
                         "tokens": d.tokens, "score": r["score"], "partial": r["partial"],
                         "sections": [{"anchor": h["section"].anchor, "title": h["section"].title,
                                       "tokens": h["tokens"], "score": h["score"], "snippet": h["snippet"]}
                                      for h in r["hits"]]})
        _out(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0 if rows else 1
    for w in warns:
        _out(f"({w})")
    if res and res[0]["partial"]:
        _out("(correspondência parcial: nenhum nó tem todos os termos)")
    shown, used = [], 0
    for n, r in enumerate(res[:limit or FIND_LIMIT_DEFAULT]):
        block = _find_block(r, bool(a.q))
        if limit is None and n > 0:                        # sem --limit: nós seguintes, 2 seções e só enquanto couber
            block = block[:3]
            while len(block) > 1 and used + sum(len(x) + 1 for x in block) > FIND_BUDGET:
                block.pop()
        used += sum(len(x) + 1 for x in block)
        shown.append(r)
        for ln in block:
            _out(ln)
    if len(res) > len(shown):
        _out(f"+{len(res) - len(shown)} outros (use --limit ou termos mais específicos)")
    if not res:
        _out("nada encontrado")
        _out(NOT_FOUND_HINT)
    return 0 if res else 1


def cmd_show(corpus: core.Corpus, a) -> int:
    doc, anchor = corpus.resolve(a.ref)
    anchor = a.section or anchor
    if doc is None:
        import difflib
        ref = core.clean_line(a.ref, 200)
        close = difflib.get_close_matches(ref.split("#", 1)[0], [d.id for d in corpus.nodes()], n=3, cutoff=0.0)
        _out(f"não encontrado: {ref} (use um id de 'zk find' ou um caminho de .docs/)")
        if close:
            _out("ids mais parecidos: " + ", ".join(close))
        return 1
    m = doc.meta or {}
    if a.meta:
        _out(json.dumps({"id": doc.id, "path": doc.path, "title": doc.title, "summary": m.get("summary"),
                         "kind": m.get("kind"), "status": m.get("status"), "tags": list(m.get("tags") or []),
                         "parent": m.get("parent"), "children": corpus.children(doc.id) if doc.id else [],
                         "updated": m.get("updated"), "bytes": doc.nbytes, "tokens": doc.tokens,
                         "sha256": doc.sha256}, ensure_ascii=False, indent=1))
        return 0
    if a.toc:
        _out(f"{doc.id or doc.path}  {doc.path}  {_fmt_tk(doc.tokens)}")
        for s in doc.toc():
            ind = "  " * (s.level - 1)
            _out(f"{ind}#{s.anchor}  {_fmt_tk(core.estimate_tokens(s.bytes_in(doc.body)))}  {s.title}" +
                 (f" — {s.summary}" if s.summary else ""))
        kids = corpus.children(doc.id) if doc.id else []
        if kids:
            _out("filhos: " + ", ".join(kids))
        return 0
    if anchor:
        if len(anchor) > core.ANCHOR_MAX:
            _out("âncora longa demais")
            return 1
        text = doc.section_text(anchor)
        if text is None:
            _out(f"seção não encontrada: {core._safe(anchor)[:120]}. Seções: " +
                 ", ".join(s.anchor for s in doc.toc()))
            return 1
        sys.stdout.write(text.rstrip("\n") + "\n")
        return 0
    sys.stdout.write(doc.body.lstrip("\n").rstrip("\n") + "\n")
    return 0


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=argparse.SUPPRESS, help="raiz do repositório (padrão: sobe a partir da pasta atual até achar .docs/)")
    p = argparse.ArgumentParser(prog="zk", description="Conhecimento em níveis sobre .docs/ (offline).", parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", parents=[common], help="gera .docs/_index.json")
    b.add_argument("--check", action="store_true", help="não grava; sai 1 se o índice estiver desatualizado")
    v = sub.add_parser("validate", parents=[common], help="front matter, ids, pais, links, orçamentos e índice")
    v.add_argument("--strict", action="store_true", help="aviso também reprova")
    v.add_argument("--json", action="store_true")
    v.add_argument("--no-index", action="store_true", help="não confere se _index.json está em dia")
    t = sub.add_parser("tree", parents=[common], help="árvore dos nós a partir da raiz (ou de --from)")
    t.add_argument("--from", dest="from_id")
    t.add_argument("--depth", type=int)
    t.add_argument("--summary", action="store_true", help="mostra o summary de cada nó")
    t.add_argument("--legacy", action="store_true", help="lista também os docs sem front matter")
    f = sub.add_parser("find", parents=[common], help="busca por termos (título, tags, summary, seções e corpo), tag, kind e status")
    f.add_argument("--tag", action="append")
    f.add_argument("--q")
    f.add_argument("--kind", choices=core.KINDS)
    f.add_argument("--status", choices=core.STATUSES)
    f.add_argument("--sections", action="store_true", help="(compatibilidade) as seções que casam já vêm sempre")
    f.add_argument("--limit", type=int, help=f"máximo de nós (padrão {FIND_LIMIT_DEFAULT} no texto, todos no --json; teto {FIND_LIMIT_MAX})")
    f.add_argument("--legacy", action="store_true", help="inclui docs sem front matter")
    f.add_argument("--json", action="store_true")
    s = sub.add_parser("show", parents=[common], help="mostra um nó inteiro, uma seção, o sumário ou os metadados")
    s.add_argument("ref", help="id, id#âncora ou caminho (.docs/x.md ou x.md)")
    s.add_argument("--section")
    s.add_argument("--toc", action="store_true", help="só o mapa de seções com tokens")
    s.add_argument("--meta", action="store_true", help="só os metadados em JSON")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    a = parser().parse_args(argv)
    root = _root(getattr(a, "root", None))
    if root is None:
        sys.stderr.write(f"zk: sem pasta {core.DOCS_DIR}/ (use --root com a raiz do repositório)\n")
        return 2
    corpus = core.scan(root)
    return {"build": cmd_build, "validate": cmd_validate, "tree": cmd_tree, "find": cmd_find,
            "show": cmd_show}[a.cmd](corpus, a)


if __name__ == "__main__":
    raise SystemExit(main())
