"""Coletor do consumo real da conta AGY: o retrato agy-usage.json vira linhas agy:gemini e agy:3p."""

import json
from datetime import timedelta
from pathlib import Path

from server.collectors import quotas

ROOT = Path(__file__).resolve().parents[2]


def agy_doc():
    return {
        "v": 1,
        "generated_at": "2026-12-17T20:00:00Z",
        "buckets": [
            {
                "id": "3p-5h",
                "group": "3p",
                "group_name": "Claude and GPT models",
                "window": "5h",
                "used_pct": 100.0,
                "remaining_pct": 0.0,
                "resets_at": "2026-12-18T00:48:23Z",
            },
            {
                "id": "3p-weekly",
                "group": "3p",
                "group_name": "Claude and GPT models",
                "window": "weekly",
                "used_pct": 50.0,
                "remaining_pct": 50.0,
                "resets_at": "2026-12-24T19:48:23Z",
            },
            {
                "id": "gemini-5h",
                "group": "gemini",
                "group_name": "Gemini Models",
                "window": "5h",
                "used_pct": 42.964,
                "remaining_pct": 57.036,
                "resets_at": "2026-12-18T00:13:13Z",
            },
            {
                "id": "gemini-weekly",
                "group": "gemini",
                "group_name": "Gemini Models",
                "window": "weekly",
                "used_pct": 45.493,
                "remaining_pct": 54.507,
                "resets_at": "2026-12-22T20:00:34Z",
            },
        ],
        "rows": [
            {"provider": "agy:3p", "window": "5h", "used": 10000, "lim": 10000},
            {"provider": "agy:3p", "window": "weekly", "used": 5000, "lim": 10000},
            {"provider": "agy:gemini", "window": "5h", "used": 4296, "lim": 10000},
            {"provider": "agy:gemini", "window": "weekly", "used": 4549, "lim": 10000},
        ],
    }


def test_agy_rows_are_hundredths_of_the_percent_with_resets():
    rows, warns = quotas.parse_agy_usage(json.dumps(agy_doc()))
    assert warns == []
    assert rows == [
        ("agy:3p", "5h", 10000, 10000, "2026-12-18T00:48:23Z"),
        ("agy:3p", "weekly", 5000, 10000, "2026-12-24T19:48:23Z"),
        ("agy:gemini", "5h", 4296, 10000, "2026-12-18T00:13:13Z"),
        ("agy:gemini", "weekly", 4549, 10000, "2026-12-22T20:00:34Z"),
    ]


def test_agy_accepts_null_resets_at():
    doc = agy_doc()
    doc["buckets"][0]["resets_at"] = None
    rows, warns = quotas.parse_agy_usage(json.dumps(doc))
    assert warns == []
    assert rows[0] == ("agy:3p", "5h", 10000, 10000, None)


def test_fresh_agy_snapshot_suppresses_local_agy_control_and_keeps_rate_limits(conn, now):
    control = (
        "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
        "  agy      | weekly  | tokens   |      42000 |    2000000 |   2%\n"
        "  agy      | weekly  | requests |         10 |       1000 |   1%\n"
        "  gemini   | daily   | tokens   |     100000 |    1500000 |   6%\n"
    )
    rates = "  agy      | requests | 1m:    1/  10 | 30m:    5/ 200\n"
    res = quotas.run(conn, now=now, sources={
        "quotas_agent_control": lambda: control,
        "quotas_rate_limiter": lambda: rates,
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_claude": lambda: (_ for _ in ()).throw(OSError("sem claude")),
        "quotas_grok": lambda: (_ for _ in ()).throw(OSError("sem grok")),
        "quotas_agy": lambda: json.dumps(agy_doc()),
    })
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"], r["reset_at"]) for r in conn.execute("SELECT * FROM quotas")}
    assert ("agy:tokens", "weekly") not in rows
    assert ("agy:requests", "weekly") not in rows
    assert rows[("agy:requests", "1m")] == (1, 10, None)
    assert rows[("agy:requests", "30m")] == (5, 200, None)
    assert rows[("agy:3p", "5h")] == (10000, 10000, "2026-12-18T00:48:23Z")
    assert rows[("agy:3p", "weekly")] == (5000, 10000, "2026-12-24T19:48:23Z")
    assert rows[("agy:gemini", "5h")] == (4296, 10000, "2026-12-18T00:13:13Z")
    assert rows[("agy:gemini", "weekly")] == (4549, 10000, "2026-12-22T20:00:34Z")
    assert rows[("gemini:tokens", "daily")] == (100000, 1500000, None)
    assert res.status != "unavailable"


def test_missing_agy_snapshot_keeps_agent_control_fallback(conn, now):
    control = (
        "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
        "  agy      | weekly  | tokens   |      42000 |    2000000 |   2%\n"
        "  agy      | weekly  | requests |         10 |       1000 |   1%\n"
    )
    res = quotas.run(conn, now=now, sources={
        "quotas_agent_control": lambda: control,
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_claude": lambda: (_ for _ in ()).throw(OSError("sem claude")),
        "quotas_grok": lambda: (_ for _ in ()).throw(OSError("sem grok")),
        "quotas_agy": lambda: (_ for _ in ()).throw(OSError("sem agy")),
    })
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("agy:tokens", "weekly")] == (42000, 2000000)
    assert rows[("agy:requests", "weekly")] == (10, 1000)
    assert res.status != "unavailable"


def test_host_snapshot_runs_agy_report_as_melchior_and_allows_agy_dir():
    script = (ROOT / "deploy" / "bin" / "host-snapshot.sh").read_text(encoding="utf-8")
    unit = (ROOT / "deploy" / "systemd" / "z-cockpit-host-snapshot.service").read_text(encoding="utf-8")
    assert "write agy-usage.json runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/agy-usage-report.py --json" in script
    assert "agy usage" not in script
    assert "ProtectHome=read-only" in unit
    assert "/home/melchior/.gemini/antigravity-cli" in unit


def test_first_agy_reading_closes_local_rows_already_stored(conn, now):
    """Depois da implantação, o teto local antigo não pode continuar na tela como última leitura."""
    for provider, window in (("agy:tokens", "weekly"), ("agy:requests", "weekly"), ("agy:requests", "1m"),
                             ("gemini:tokens", "daily")):
        conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?,?,?,?,?)",
                     (provider, window, "2026-01-01T00:00:00Z", 42, 1000))
    sources = {
        "quotas_agent_control": lambda: "",
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem opencode")),
        "quotas_claude": lambda: (_ for _ in ()).throw(OSError("sem claude")),
        "quotas_grok": lambda: (_ for _ in ()).throw(OSError("sem grok")),
        "quotas_agy": lambda: json.dumps(agy_doc()),
    }
    quotas.run(conn, now=now, sources=sources)
    quotas.run(conn, now=now + timedelta(minutes=5), sources=sources)

    def history(provider, window):
        return [r["used"] for r in conn.execute(
            "SELECT used FROM quotas WHERE provider=? AND window=? ORDER BY id", (provider, window))]

    assert history("agy:tokens", "weekly") == [42, None]        # encerrada uma única vez
    assert history("agy:requests", "weekly") == [42, None]
    assert history("agy:requests", "1m") == [42]                # limite de taxa continua
    assert history("gemini:tokens", "daily") == [42]
