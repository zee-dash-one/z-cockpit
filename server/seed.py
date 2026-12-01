"""Seed manual: um projeto por pasta em /data/git/z-one.

Regras da primeira carga (decididas com o Hil em 01/12/2026):
- só z-cockpit entra como ativo;
- os demais entram no parking lot;
- categoria e estágio ficam com o padrão do schema ('outro', 'ideia'), para ajustar na tela.

INSERT OR IGNORE: rodar de novo não sobrescreve edições feitas pela UI.

Uso: python -m server.seed [caminho_repos]
"""

from __future__ import annotations

import sys
from pathlib import Path

from server.db import connect, migrate

DEFAULT_REPOS = Path("/data/git/z-one")
ACTIVE = {"z-cockpit"}


def seed(repos: Path = DEFAULT_REPOS) -> int:
    migrate()
    conn = connect()
    inserted = 0
    try:
        for entry in sorted(repos.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            is_active = 1 if entry.name in ACTIVE else 0
            parking = 0 if is_active else 1
            cur = conn.execute(
                "INSERT OR IGNORE INTO projects (slug, name, is_active, parking_lot) "
                "VALUES (?, ?, ?, ?)",
                (entry.name, entry.name, is_active, parking),
            )
            inserted += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return inserted


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_REPOS
    print(f"{seed(target)} projeto(s) inserido(s)")
