"""O painel "Hoje" em uma função: fonte única de `/api/today` e do `snapshot.json` estático.

O snapshot é gravado pelo `z-cockpit-collect.timer` e servido pelo nginx quando a API está fora;
por isso os dois caminhos não podem divergir. Nada aqui é gravado no banco.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

from server import derive
from server.collectors import iso

ACTIVE_LIMIT = 3


def now_iso(now: Optional[datetime] = None) -> str:
    return iso(now or datetime.now(timezone.utc))


def project_dict(row: sqlite3.Row, detail: dict) -> dict:
    d = dict(row)
    d["is_active"] = bool(d["is_active"])
    d["parking_lot"] = bool(d["parking_lot"])
    d["rag"] = detail["level"]
    d["rag_detail"] = detail
    return d


def projects_with_rag(conn: sqlite3.Connection, rows) -> list[dict]:
    details = derive.derive_projects(conn, rows)
    return [project_dict(r, d) for r, d in zip(rows, details)]


def build_today(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    rows = conn.execute(
        "SELECT * FROM projects WHERE is_active = 1 AND stage != 'arquivado' "
        "ORDER BY name COLLATE NOCASE"
    ).fetchall()
    active = projects_with_rag(conn, rows)
    parked = conn.execute(
        "SELECT COUNT(*) FROM projects WHERE parking_lot = 1 AND stage != 'arquivado'"
    ).fetchone()[0]

    warnings = []
    if len(active) > ACTIVE_LIMIT:
        warnings.append(
            f"{len(active)} projetos ativos (limite recomendado: {ACTIVE_LIMIT}). Aviso, não bloqueio."
        )
    no_next = [p["slug"] for p in active if not (p["next_action"] or "").strip()]
    if no_next:
        warnings.append("Ativos sem próxima ação: " + ", ".join(no_next))

    db_alerts = derive.database_alerts(conn)
    warnings.extend(f"Banco crítico em vermelho: {a['label']} ({a['reason']})" for a in db_alerts)
    net_alerts = derive.network_alerts(conn)
    warnings.extend(f"Rede em vermelho: {a['label']} ({a['reason']})" for a in net_alerts)
    secret_alerts = derive.secret_alerts(conn)

    return {
        "sampled_at": now_iso(now),
        "active": active,
        "parking_lot_count": parked,
        "warnings": warnings,
        "database_alerts": db_alerts,
        "network_alerts": net_alerts,
        "secret_alerts": secret_alerts,
        "load": derive.load(conn),
    }
