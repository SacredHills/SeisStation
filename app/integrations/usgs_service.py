"""Background polling and on-demand queries; results are cached in SQLite."""
from __future__ import annotations

import logging
import queue
import threading
import time

from app.integrations.usgs_client import UsgsClient, UsgsError
from app.utilities.time_utils import iso

log = logging.getLogger(__name__)


def _clock() -> str:
    return iso(time.time())[11:19]


class UsgsService:
    def __init__(self, repository, settings, client: UsgsClient | None = None, on_update=None):
        """``on_update(new_events, updated_count, from_feed)`` runs on the service thread."""
        self.repository = repository
        self.settings = settings
        self.client = client or UsgsClient(settings.get("usgs", "timeout_seconds"))
        self.on_update = on_update or (lambda new, updated, from_feed: None)
        self.status = "Not yet updated"
        self.ok = False
        self.last_success: float | None = None
        self._jobs: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self._thread:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="usgs", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._jobs.put(None)
        if self._thread:
            self._thread.join(2)  # a request in flight must not delay shutdown
            self._thread = None

    def refresh(self) -> None:
        self._jobs.put(("feed", {}, None))

    def submit(self, function, callback=None) -> None:
        """Run ``function()`` off the UI thread; ``callback(result, error)``."""
        self._jobs.put(("call", function, callback))

    def query(self, callback=None, **filters) -> None:
        self._jobs.put(("query", filters, callback))

    def update_feed(self) -> bool:
        return self._ingest(lambda: self.client.fetch_feed(self.settings.get("usgs", "feed")), True)[1] is None

    def query_now(self, **filters):
        events, error = self._ingest(lambda: self.client.query(**filters), False)
        if error:
            raise UsgsError(error)
        return events

    def _ingest(self, fetch, from_feed):
        self.client.timeout = self.settings.get("usgs", "timeout_seconds")
        try:
            events, deleted, invalid = fetch()
            if self._stop.is_set():
                return [], "shutting down"
            new, updated = self.repository.upsert(events)
            self.repository.delete(deleted)
        except Exception as exc:                       # any failure must show, not leave old text
            if not isinstance(exc, UsgsError):
                log.exception("USGS update failed")
            self.ok = False
            self.status = f"USGS unavailable at {_clock()} UTC: {exc} (showing cached data)"
            log.warning(self.status)
            return [], str(exc)
        self.ok, self.last_success = True, time.time()
        self.status = (f"USGS checked {_clock()} UTC: {len(events)} events received"
                       + (f", {invalid} invalid skipped" if invalid else ""))
        self.on_update(new, updated, from_feed)
        return events, None

    def _run(self) -> None:
        polled = float("-inf")
        while not self._stop.is_set():
            # the interval is read each time round, so a new one applies straight away
            if (self.settings.get("usgs", "enabled")
                    and time.monotonic() >= polled + self.settings.get("usgs", "interval_seconds")):
                try:
                    self.update_feed()
                except Exception:
                    log.exception("USGS update failed")
                polled = time.monotonic()
            try:
                job = self._jobs.get(timeout=1.0)
            except queue.Empty:
                continue
            if job is None:
                continue
            kind, argument, callback = job
            result, error = None, None
            try:
                if kind == "feed":
                    polled = float("-inf")
                    if not self.settings.get("usgs", "enabled"):
                        self.update_feed()
                    continue
                result = self.query_now(**argument) if kind == "query" else argument()
            except Exception as exc:
                error = str(exc)
                if not isinstance(exc, UsgsError):
                    log.exception("USGS request failed")
            if callback and not self._stop.is_set():
                callback(result, error)
