"""Build a local Graphify index of the committed project snapshot."""

import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from graphify.build import build_from_json
from graphify.detect import detect
from graphify.export import to_json
from graphify.extract import extract


MARKDOWN = {".md", ".mdx", ".qmd"}


def main():
    project = Path(__file__).resolve().parents[2]
    output = project / "graphify-out"
    output.mkdir(exist_ok=True)
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=project, text=True
    ).strip()

    with TemporaryDirectory(dir=output) as work_dir:
        workspace = Path(work_dir)
        archive = workspace / "source.tar"
        snapshot = workspace / "source"
        subprocess.run(["git", "archive", "-o", archive, commit], cwd=project, check=True)
        with tarfile.open(archive) as source:
            entries = (entry for entry in source if entry.isfile() or entry.isdir())
            source.extractall(snapshot, members=entries, filter="data")
        # Apply project scan rules immediately, including before committing a rule change.
        shutil.copyfile(project / ".graphifyignore", snapshot / ".graphifyignore")

        inventory = detect(snapshot, cache_root=workspace, follow_symlinks=False)["files"]
        paths = [Path(path) for path in inventory["code"]]
        paths.extend(
            Path(path) for path in inventory["document"] if Path(path).suffix in MARKDOWN
        )
        extraction = extract(sorted(paths), root=snapshot, cache_root=workspace, max_workers=2)
        graph = build_from_json(extraction, directed=True, root=snapshot)
        if not graph.number_of_nodes():
            raise RuntimeError("Graphify returned an empty graph")

        graph_path = workspace / "graph.json"
        if not to_json(graph, {}, str(graph_path), built_at_commit=commit):
            raise RuntimeError("Graphify did not write the graph")
        os.replace(graph_path, output / graph_path.name)
        print(f"{len(paths)} inputs; {graph.number_of_nodes()} nodes; "
              f"{graph.number_of_edges()} edges. Graph: {output / graph_path.name}")


if __name__ == "__main__":
    main()
