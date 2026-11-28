"""Recording subsystem: its own thread and queue, independent of any view."""
from __future__ import annotations

import logging
import queue
import shutil
import threading
from pathlib import Path

from app.models.recording import Recording
from app.models.seismic_event import SeismicEvent
from app.recording import event_recorder as er
from app.recording.recording_metadata import read_json, write_json
from app.recording.rolling_recorder import RollingRecorder
from app.utilities.time_utils import iso

log = logging.getLogger(__name__)
MANUAL = "manual"


class RecordingManager:
    def __init__(self, root: Path, repositories=None, config: dict | None = None, on_finished=None,
                 queue_size: int = 20000):
        self.root = Path(root)
        self.repos = repositories
        self.config = {"continuous": True, "event_recording": True, "pre_trigger_seconds": 30.0,
                       "post_trigger_seconds": 60.0, "flush_seconds": 5.0, "min_free_mb": 0,
                       "retention_days": 0, **(config or {})}
        self.on_finished = on_finished or (lambda key, info, folder: None)
        self.error = ""
        self.rolling = self._new_rolling()
        self.active: dict[object, er.ActiveRecording] = {}
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()

    def _new_rolling(self) -> RollingRecorder:
        return RollingRecorder(self.root, self.repos.recordings if self.repos else None,
                               self.config["flush_seconds"], self.config["min_free_mb"])

    # ---- public (any thread); every call is executed in order on the recorder thread
    def submit(self, segments) -> None:
        self._queue.put(("data", segments))

    def start_event(self, event: SeismicEvent, snapshot: list, metadata: dict) -> Path | None:
        if not self.config["event_recording"]:
            return None
        start = event.start - self.config["pre_trigger_seconds"]
        folder = er.event_folder(self.root, event.start, event.simulated)
        self._queue.put(("start", (event.id, folder, snapshot, {
            "kind": "event", "event_id": event.id, "simulated": event.simulated,
            "trigger_time": iso(event.start), "trigger_epoch": event.start, "window_start": start,
            "pre_trigger_seconds": self.config["pre_trigger_seconds"],
            "post_trigger_seconds": self.config["post_trigger_seconds"], **metadata})))
        return folder

    def end_event(self, event: SeismicEvent, details: dict) -> None:
        self._queue.put(("end", (event.id, event.end + self.config["post_trigger_seconds"], details)))

    def start_manual(self, snapshot: list, start: float, metadata: dict, simulated: bool = False) -> Path:
        folder = er.event_folder(self.root, start, simulated, "manual")
        self._queue.put(("start", (MANUAL, folder, snapshot, {
            "kind": "manual", "event_id": None, "simulated": simulated, "window_start": start, **metadata})))
        return folder

    def stop_manual(self, end: float) -> None:
        self._queue.put(("end", (MANUAL, end, {})))

    def configure(self, root: Path, config: dict) -> None:
        self._queue.put(("configure", (Path(root), dict(config))))

    def recover(self) -> None:
        self._queue.put(("recover", None))

    def flush(self, timeout: float = 30.0) -> bool:
        done = threading.Event()
        self._queue.put(("sync", done))
        return done.wait(timeout)

    def close(self) -> None:
        if self._thread.is_alive():
            self._queue.put(("stop", None))
            self._thread.join(60)

    def status(self) -> dict:
        return {"continuous": self.config["continuous"], "manual": MANUAL in self.active,
                "events": sum(1 for k in self.active if k != MANUAL), "queue": self._queue.qsize(),
                "error": self.error or self.rolling.error}

    # ---- recorder thread -------------------------------------------------
    def _run(self) -> None:
        while True:
            try:
                command, argument = self._queue.get(timeout=0.5)
            except queue.Empty:
                self._guard(self._housekeeping)
                continue
            if command == "stop":
                break
            if command == "sync":
                self._guard(self._housekeeping)
                self._guard(self.rolling.flush)
                for recording in list(self.active.values()):
                    self._guard(recording.flush)
                argument.set()
                continue
            self._guard(getattr(self, f"_do_{command}"), argument)
            if self._queue.empty():
                self._guard(self._housekeeping)
        # graceful shutdown: keep everything captured so far
        self._guard(self.rolling.close)
        for key in list(self.active):
            recording = self.active[key]
            complete = recording.deadline is not None and recording.due
            self._guard(self._finalize, key, "complete" if complete or key == MANUAL else "interrupted")

    def _guard(self, function, *args) -> None:
        try:
            function(*args)
        except Exception as exc:
            self.error = f"Recording error: {exc}"
            log.exception("Recording operation failed")

    def _do_data(self, segments) -> None:
        if self.config["continuous"]:
            self.rolling.add(segments)
        for recording in self.active.values():
            self._guard(recording.add, segments)

    def _do_start(self, argument) -> None:
        key, folder, snapshot, meta = argument
        if key in self.active:
            return
        recording = er.ActiveRecording(folder, meta)
        self.active[key] = recording
        recording.add(snapshot)
        recording.flush()
        if self.repos:
            self.repos.recordings.save(Recording(None, meta["kind"], str(folder), meta["window_start"],
                                                 channels=sorted({s.nslc for s in snapshot}),
                                                 event_id=meta["event_id"], simulated=meta["simulated"]))

    def _do_end(self, argument) -> None:
        key, end, details = argument
        recording = self.active.get(key)
        if recording:
            recording.meta.update(details)
            recording.meta["window_end"] = end
            write_json(recording.folder / er.META, recording.meta)
            recording.stop_at(end, grace=0.0 if key == MANUAL else 20.0)

    def _do_configure(self, argument) -> None:
        root, config = argument
        self.rolling.close()
        self.root = root
        self.config.update(config)
        self.rolling = self._new_rolling()

    def _do_recover(self, _argument) -> None:
        self.rolling.recover()
        busy = {r.folder for r in self.active.values()}
        for folder in er.find_unfinished(self.root):
            if folder not in busy:
                log.warning("Recovering interrupted recording %s", folder)
                info = er.finalize(folder, "interrupted")
                self._record_result(read_key(info), info, folder)
        self.rolling.apply_retention(self.config["retention_days"])

    def _housekeeping(self) -> None:
        for key in [k for k, r in self.active.items() if r.due]:
            self._finalize(key, "complete")
        for recording in self.active.values():
            if recording._pending:
                recording.flush()

    def _finalize(self, key, status: str) -> None:
        recording = self.active.pop(key)
        recording.flush()
        write_json(recording.folder / er.META, recording.meta)
        info = er.finalize(recording.folder, status)
        self._record_result(key, info, recording.folder)

    def _record_result(self, key, info: dict, folder: Path) -> None:
        if self.repos:
            event_id = info.get("event_id")
            if event_id is not None and not self.repos.events.get(event_id):
                event_id = None
            self.repos.recordings.save(Recording(
                None, info["kind"], str(folder), info["start_epoch"], info["end_epoch"], info["channels"],
                info["status"], event_id, info.get("simulated", False)))
            if event_id is not None:
                self.repos.events.update_fields(event_id, recording_status=info["status"],
                                                recording_path=str(folder))
        self.on_finished(key, info, folder)

    # ---- deletion ----------------------------------------------------------
    def delete(self, path: str) -> None:
        """Delete a recording, refusing anything outside the recordings folder."""
        target = Path(path).resolve()
        root = self.root.resolve()
        if root not in target.parents:
            raise ValueError("Refusing to delete files outside the recordings folder")
        if any(r.folder.resolve() == target for r in list(self.active.values())):
            raise ValueError("This recording is still being written")
        if target.is_dir():
            if not (target / er.INFO).exists():
                raise ValueError("Not a SeisStation recording folder")
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)


def read_key(info: dict):
    return info.get("event_id") if info.get("kind") == "event" else MANUAL


def load_info(folder: Path) -> dict | None:
    path = Path(folder) / er.INFO
    return read_json(path) if path.exists() else None
