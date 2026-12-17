"""Coletor do limite do plano do Grok: o retrato grok-usage.json vira a linha grok:plan."""

import json
from pathlib import Path

from server.collectors import quotas

ROOT = Path(__file__).resolve().parents[2]


def plan_doc():
    return {
        "v": 1,
        "generated_at": "2026-12-17T20:00:00Z",
        "kind": "plan",
        "plan": "Pro",
        "partial": False,
        "payg_mode": "disabled",
        "windows": [
            {"period": "weekly", "used_pct": 1.2, "resets_at": "2026-12-22T22:27:54Z", "partial": False},
            {"period": "monthly", "used_pct": 52.863, "resets_at": "2026-12-26T22:27:54Z", "partial": False},
        ],
        "rows": [
            {"provider": "grok:plan", "window": "weekly", "used": 120, "lim": 10000},
            {"provider": "grok:plan", "window": "monthly", "used": 5286, "lim": 10000},
        ],
    }


def test_plan_rows_are_hundredths_of_the_percent():
    rows, warns = quotas.parse_grok_usage(json.dumps(plan_doc()))
    assert warns == []
    assert rows == [
        ("grok:plan", "weekly", 120, 10000, "2026-12-22T22:27:54Z"),
        ("grok:plan", "monthly", 5286, 10000, "2026-12-26T22:27:54Z"),
    ]


def test_team_sentence_inserts_nothing(conn, now):
    doc = plan_doc()
    doc.update(kind="team", plan=None, partial=False, payg_mode=None, windows=[], rows=[])
    control = ("  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
               "  grok     | monthly | tokens   |         10 |        100 | 10%\n")
    res = quotas.run(conn, now=now, sources={
        "quotas_agent_control": lambda: control,
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_grok": lambda: json.dumps(doc),
    })
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert ("grok:plan", "monthly") not in rows
    assert rows[("grok:tokens", "monthly")] == (10, 100)
    assert res.status != "unavailable"


def test_fresh_snapshot_replaces_any_grok_plan_from_agent_control(conn, now):
    res = quotas.run(conn, now=now, sources={
        "quotas_agent_control": lambda: "",
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_grok": lambda: json.dumps(plan_doc()),
    })
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("grok:plan", "monthly")] == (5286, 10000)
    assert rows[("grok:plan", "weekly")] == (120, 10000)
    stored = {r["window"]: r["reset_at"] for r in conn.execute("SELECT window, reset_at FROM quotas WHERE provider='grok:plan'")}
    assert stored == {"weekly": "2026-12-22T22:27:54Z", "monthly": "2026-12-26T22:27:54Z"}
    assert res.status != "unavailable"


def test_overview_returns_the_monthly_restart(client, conn, now):
    quotas.run(conn, now=now, sources={
        "quotas_agent_control": lambda: "",
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_grok": lambda: json.dumps(plan_doc()),
    })
    quota = client.get("/api/agents/overview").json()["quota"]
    monthly = next(q for q in quota if q["provider"] == "grok:plan" and q["window"] == "monthly")
    assert monthly["reset_at"] == "2026-12-26T22:27:54Z"


def test_host_snapshot_runs_the_report_as_melchior_and_allows_grok_state():
    script = (ROOT / "deploy" / "bin" / "host-snapshot.sh").read_text(encoding="utf-8")
    unit = (ROOT / "deploy" / "systemd" / "z-cockpit-host-snapshot.service").read_text(encoding="utf-8")
    assert "write grok-usage.json runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/grok-usage-report.py --json" in script
    assert "grok usage" not in script
    assert "ProtectHome=read-only" in unit
    assert "ReadWritePaths=/home/melchior/.grok /home/melchior/.cursor" in unit
