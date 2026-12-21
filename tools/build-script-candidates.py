"""Regenerate the read-only, cross-project candidate inventory.

The result lists paths of private projects, so it is written to the server data folder, never to this repository.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.config import repos_base, script_candidates_path
from server.db import connect
from server.script_catalog import discover_candidates, enrich_candidates


def main():
    projects = connect().execute("SELECT slug, name FROM projects ORDER BY slug").fetchall()
    entries = discover_candidates(((row["slug"], row["name"]) for row in projects), repos_base())
    entries = enrich_candidates(entries, repos_base())
    output = Path(script_candidates_path())
    temporary = output.with_name(f".{output.name}.tmp")
    temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.chmod(0o640)
    temporary.replace(output)
    print(f"Wrote {len(entries)} script candidates to {output}")


if __name__ == "__main__":
    main()
