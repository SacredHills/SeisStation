import gc
import logging
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import qInstallMessageHandler, qWarning

from app.utilities.diagnostics import Housekeeping, log_qt_messages

ROOT = Path(__file__).resolve().parents[1]


def test_a_crash_below_python_leaves_a_report(tmp_path):
    code = ("import faulthandler, sys; from app.utilities.diagnostics import enable_crash_log; "
            "enable_crash_log(sys.argv[1]); faulthandler._sigsegv()")
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, timeout=60,
                            capture_output=True)
    assert result.returncode != 0
    report = (tmp_path / "crash.log").read_text()
    assert "--- started" in report and "most recent call first" in report


def test_qt_warnings_reach_the_log_without_flooding_it(qapp, caplog):
    log_qt_messages()
    try:
        with caplog.at_level(logging.WARNING, logger="qt"):
            for _ in range(20):
                qWarning("something odd")
    finally:
        qInstallMessageHandler(None)
    assert [r.message for r in caplog.records if r.name == "qt"] == ["something odd"] * 5


def test_garbage_is_collected_by_the_timer_only(qapp, caplog):
    keeper = Housekeeping(report_seconds=0.0)
    try:
        assert not gc.isenabled()
        for _ in range(5000):
            cycle = []
            cycle.append(cycle)
        assert gc.get_count()[0] > gc.get_threshold()[0]
        with caplog.at_level(logging.INFO, logger="app.utilities.diagnostics"):
            keeper.run()
        assert gc.get_count()[0] < gc.get_threshold()[0]
        assert "memory" in caplog.text
    finally:
        keeper.stop()
    assert gc.isenabled()
