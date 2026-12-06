"""`python3 -m zk ...` ou `python3 /caminho/do/z-cockpit/zk ...` (por caminho, sem instalar)."""

import os
import sys

if __package__ in (None, ""):
    _here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
    sys.path.insert(0, os.path.dirname(_here))

from zk.cli import main  # noqa: E402

raise SystemExit(main())
