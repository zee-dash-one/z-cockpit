#!/usr/bin/env python3
"""Distribute zk: one source (zk/ in this repository), identical copies everywhere.

    python3 deploy/zk-sync.py            # check every copy (exit 1 if any is stale)
    python3 deploy/zk-sync.py --apply    # update the single-file copies in the other repositories
    sudo python3 deploy/zk-sync.py --host  # also /usr/local/bin/zk and the deployed app copy

The single file is a zipapp, so `python3 zk ...` works in any clone, in a container, with no install.
"""
import argparse
import io
import os
import shutil
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASE = REPO.parent
REPOS = [BASE / "z-vault" / "zk", BASE / "cubu_bot" / "zk"]
HOST_BIN = Path("/usr/local/bin/zk")
APP = Path("/opt/z-cockpit/app/zk")
MODULES = ("__init__.py", "cli.py", "core.py")
MAIN = "from zk.cli import main\n\nraise SystemExit(main())\n"


def _entries():
    yield "__main__.py", MAIN.encode()
    for name in MODULES:
        yield f"zk/{name}", (REPO / "zk" / name).read_bytes()


def bundle_sources() -> set:
    return {name for name, _ in _entries()}


def bundle() -> bytes:
    """Deterministic zipapp: fixed dates and order, so equal sources give equal bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in _entries():
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return b"#!/usr/bin/env python3\n" + buf.getvalue()


def stale(targets) -> list:
    want = bundle()
    return [t for t in targets if not t.is_file() or t.read_bytes() != want]


def apply(targets) -> None:
    want = bundle()
    for t in stale(targets):
        tmp = t.with_name(t.name + ".tmp")
        tmp.write_bytes(want)
        os.chmod(tmp, 0o755)
        os.replace(tmp, t)
        print(f"atualizado: {t}")


def app_stale() -> bool:
    return APP.is_dir() and any(not (APP / n).is_file() or (APP / n).read_bytes() != (REPO / "zk" / n).read_bytes()
                                for n in MODULES)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="atualiza as cópias nos outros repositórios")
    ap.add_argument("--host", action="store_true", help="também /usr/local/bin/zk e a cópia implantada (root)")
    a = ap.parse_args()
    repos = [t for t in REPOS if t.parent.is_dir()]
    if a.apply or a.host:
        apply(repos)
    if a.host:
        apply([HOST_BIN])
        if app_stale():
            for n in MODULES:
                shutil.copyfile(REPO / "zk" / n, APP / n)  # keeps owner and mode of the existing file
            print(f"atualizado: {APP}")
    left = [str(t) for t in stale(repos + [HOST_BIN])] + ([str(APP)] if app_stale() else [])
    print("tudo igual à fonte" if not left else "DESATUALIZADO: " + ", ".join(left))
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
