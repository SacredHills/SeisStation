"""Console output must survive legacy Windows code pages."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_entry_point_prints_unencodable_text_on_cp1252():
    code = ("import sys, app.application\n"
            "app.application.run = lambda: print('arrow \\u2192 done') or 0\n"
            "from app.main import main\n"
            "sys.exit(main())\n")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                            env={**os.environ, "PYTHONIOENCODING": "cp1252"}, timeout=60)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert b"arrow ? done" in result.stdout
