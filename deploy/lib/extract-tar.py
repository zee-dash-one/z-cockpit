#!/usr/bin/env python3
"""Extrai um tar de `git archive` sem o GNU tar.

No runner, RestrictSUIDSGID=yes faz o systemd responder ENOSYS a openat2().
O GNU tar 1.35 com glibc >= 2.43 não cai para openat e falha em todo
mkdir/open com "Function not implemented". O tarfile do Python usa open/mkdir
e extrai o mesmo arquivo nesse sandbox.
"""
from __future__ import annotations

import sys
import tarfile
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("uso: extract-tar.py <arquivo.tar> <destino>", file=sys.stderr)
        return 2
    archive, dest = argv[1], argv[2]
    Path(dest).mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:") as tar:
        tar.extractall(dest, filter="data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
