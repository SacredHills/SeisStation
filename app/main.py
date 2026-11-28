"""Entry point: ``python -m app.main``."""
from __future__ import annotations

import multiprocessing
import os
import sys


def main() -> int:
    multiprocessing.freeze_support()
    # windowed (console-less) builds have no standard streams; libraries expect them
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        elif hasattr(stream, "reconfigure"):
            # legacy Windows code pages cannot print every character; never crash over it
            stream.reconfigure(errors="replace")
    from app.application import run
    return run()


if __name__ == "__main__":
    sys.exit(main())
