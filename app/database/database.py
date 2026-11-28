"""SQLite access: thread safe connection, numbered migrations, backup and recovery."""
from __future__ import annotations

import logging
import re
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)
MIGRATIONS = Path(__file__).parent / "migrations"


class Database:
    def __init__(self, path: Path, backups_to_keep: int = 5):
        self.path = Path(path)
        self.backup_dir = self.path.parent / "backups"
        self.backups_to_keep = backups_to_keep
        self.recovered_from: str | None = None
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and not self.check_integrity(self.path):
            self._recover()
        self._conn = self._open(self.path)
        self.migrate()

    @staticmethod
    def _open(path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    @staticmethod
    def check_integrity(path: Path) -> bool:
        try:
            conn = sqlite3.connect(path)
            try:
                return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            finally:
                conn.close()
        except sqlite3.DatabaseError:
            return False

    def _recover(self) -> None:
        stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
        broken = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        log.error("Database %s is corrupt; moving it to %s", self.path, broken)
        shutil.move(self.path, broken)
        for suffix in ("-wal", "-shm"):
            side = Path(str(self.path) + suffix)
            if side.exists():
                side.unlink()
        for backup in sorted(self.backup_dir.glob("*.db"), reverse=True):
            if self.check_integrity(backup):
                shutil.copy2(backup, self.path)
                self.recovered_from = str(backup)
                log.warning("Restored database from %s", backup)
                return
        self.recovered_from = "empty"

    def migrate(self) -> None:
        with self._lock:
            version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            for script in sorted(MIGRATIONS.glob("*.sql")):
                number = int(re.match(r"(\d+)", script.name).group(1))
                if number <= version:
                    continue
                sql = script.read_text(encoding="utf-8")
                # executescript commits implicitly, so wrap it to stay atomic
                try:
                    self._conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version={number};\nCOMMIT;")
                except sqlite3.Error:
                    if self._conn.in_transaction:
                        self._conn.rollback()
                    raise
                log.info("Applied database migration %s", script.name)

    @property
    def schema_version(self) -> int:
        return self.query("PRAGMA user_version")[0][0]

    @contextmanager
    def transaction(self):
        with self._lock:
            with self._conn:
                yield self._conn

    def execute(self, sql: str, params=()) -> sqlite3.Cursor:
        with self.transaction() as conn:
            return conn.execute(sql, params)

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def backup(self) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
        target = self.backup_dir / f"seismograph_{stamp}_{time.time_ns() % 1_000_000:06d}.db"
        with self._lock:
            dest = sqlite3.connect(target)
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
        for old in sorted(self.backup_dir.glob("*.db"))[:-self.backups_to_keep]:
            old.unlink()
        return target

    def close(self) -> None:
        with self._lock:
            self._conn.close()
