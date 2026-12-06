"""Montagem de repositórios de teste para o zk (conhecimento em níveis)."""

from __future__ import annotations

from pathlib import Path


def fm(**fields) -> str:
    """Front matter no formato do zk. Lista vira `[a, b]`; None some."""
    lines = ["---"]
    for k, v in fields.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            v = "[" + ", ".join(v) + "]"
        lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def node(id_, title, summary, *, kind="guide", parent=None, tags=("teste",), status="stable", updated="2026-12-06",
         body=None, context="Para que serve este nó, em poucas linhas.") -> str:
    head = fm(id=id_, title=f'"{title}"', summary=f'"{summary}"', kind=kind, tags=list(tags), parent=parent, status=status,
              updated=updated)
    if body is None:
        body = "## Detalhe\n\nTexto do detalhe.\n"
    return f"{head}\n# {title}\n\n## Contexto\n\n{context}\n\n{body}"


def put(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def small_repo(root: Path) -> Path:
    """Raiz (L1) → área (L2, índice) → duas folhas (L3) + um doc legado sem front matter."""
    put(root, ".docs/INDEX.md", node(
        "demo", "Documentação do demo", "Mapa das áreas do demo: comece aqui.", kind="index", tags=["mapa"],
        body="## Áreas\n\n- [Segurança](seguranca/INDEX.md): quem pode o quê.\n\n## Legado\n\n- [velho.md](velho.md)\n"))
    put(root, ".docs/seguranca/INDEX.md", node(
        "demo.seguranca", "Segurança", "Índice de segurança: autenticação e segredos.", kind="index",
        parent="demo", tags=["seguranca", "mapa"],
        body="## Filhos\n\n- [Autenticação](auth.md)\n- [Segredos](segredos.md#rotação)\n"))
    put(root, ".docs/seguranca/auth.md", node(
        "demo.seguranca.auth", "Autenticação", "Como o login funciona e quando ler: ao mexer em sessão.",
        kind="reference", parent="demo.seguranca", tags=["seguranca", "auth"],
        body="## Sessão\n\nCookie HttpOnly com validade de 12 h.\n\n### Renovação\n\nDeslizante.\n\n"
             "## Token de agente\n\nBearer `zc_...` comparado por hash.\n\n```\n## não é título\n```\n"))
    put(root, ".docs/seguranca/segredos.md", node(
        "demo.seguranca.segredos", "Segredos", "Onde ficam os segredos e como rotacionar.", kind="runbook",
        parent="demo.seguranca", tags=["seguranca", "cofre"],
        body="## Rotação\n\nRotacione a cada 90 dias. Ver [sessão](auth.md#sessão).\n"))
    put(root, ".docs/velho.md", "# Documento velho\n\n## Uma seção\n\ntexto\n")
    return root
