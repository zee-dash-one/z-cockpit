"""Exercise the offline Graphify build when its optional environment is installed."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
GRAPHIFY_PYTHON = ROOT / ".venv-graphify/bin/python"


@pytest.mark.skipif(not GRAPHIFY_PYTHON.exists(), reason="optional Graphify environment")
def test_graphify_indexes_a_commit_with_hidden_docs_and_config(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "--quiet")
    corpus = {
        ".docs/start.md": "# Start\n\n[Entry](../src/entry.ts)\n",
        ".config/tsconfig.json": '{"compilerOptions": {"strict": true}}\n',
        "src/entry.ts": "export function start(): number { return 1; }\n",
        "db/schema.sql": "CREATE TABLE sample (id INT PRIMARY KEY);\n",
        "dist/generated.ts": "export function generated() {}\n",
        "vendor/dependency.py": "def vendored(): pass\n",
        "secrets/package.json": '{"name": "fixture-secret", "dependencies": {"example": "1"}}\n',
        ".env": "TEST_MARKER=local\n",
    }
    for name, content in corpus.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    git("add", ".")
    git("-c", "user.name=Graphify Test", "-c", "user.email=graphify@example.invalid",
        "commit", "-qm", "Add sample corpus")
    (tmp_path / "src/entry.ts").write_text("export function dirty() {}\n", encoding="utf-8")
    (tmp_path / "untracked.py").write_text("def untracked(): pass\n", encoding="utf-8")
    script = tmp_path / "tools/graphify/build.py"
    script.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "tools/graphify/build.py", script)
    shutil.copyfile(ROOT / ".graphifyignore", tmp_path / ".graphifyignore")

    subprocess.run([GRAPHIFY_PYTHON, script], cwd=tmp_path, check=True, timeout=60)

    graph = json.loads((tmp_path / "graphify-out/graph.json").read_text(encoding="utf-8"))
    sources = {node.get("source_file") for node in graph["nodes"]} - {None}
    assert sources == {".docs/start.md", ".config/tsconfig.json", "src/entry.ts", "db/schema.sql"}
    assert any(node["label"] == "start()" for node in graph["nodes"])
    assert any(
        link["relation"] == "references"
        and link["confidence"] == "EXTRACTED"
        and link["source_file"] == ".docs/start.md"
        for link in graph["links"]
    )
