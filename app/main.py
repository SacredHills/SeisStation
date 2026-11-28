"""Entry point: ``python -m app.main``."""
from __future__ import annotations

import multiprocessing
import os
import sys


def main() -> int:
    multiprocessing.freeze_support()
    # windowed (console-less) builds have no standard streams; libraries expect them
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    from app.application import run
    return run()


if __name__ == "__main__":
    sys.exit(main())
