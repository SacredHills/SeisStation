"""Load stored recordings and export selections."""
from __future__ import annotations

from pathlib import Path

from app.acquisition.data_buffer import DataBuffer
from app.models.waveform import Segment
from app.recording import event_recorder as er
from app.recording import miniseed_exporter as mseed
from app.recording.sac_importer import load_files


def load_recording(path) -> list[Segment]:
    path = Path(path)
    if path.is_dir():
        for name in ("waveform.mseed", er.PART):
            if (path / name).exists():
                return mseed.read_segments(path / name)
        files = sorted(path.glob("*.sac"))
        if files:
            return load_files(files)
        raise ValueError("this folder contains no waveform data")
    if not path.exists():
        raise ValueError(f"{path.name} no longer exists")
    return load_files([path])


def to_buffer(segments: list[Segment]) -> DataBuffer:
    """A private buffer large enough for the whole recording (for playback)."""
    if not segments:
        raise ValueError("no data")
    buffer = DataBuffer(seconds=float("inf"), memory_limit_bytes=2 ** 40)
    for segment in segments:
        buffer.add(segment)
    return buffer
