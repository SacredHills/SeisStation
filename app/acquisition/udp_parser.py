"""Raspberry Shake DATACAST packet format.

Each datagram carries one channel as ASCII text::

    {'EHZ', 1507760140.530, 614, 916, 1095, ...}

channel name, UTC epoch seconds of the first sample, then integer counts.
Reference: https://manual.raspberryshake.org/udp.html
The packet has no sequence number, station code or sample rate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

_PACKET = re.compile(
    r"^\{\s*'([A-Z0-9]{3})'\s*,\s*(\d{1,11}(?:\.\d+)?)\s*,((?:\s*-?\d{1,10}\s*,)*\s*-?\d{1,10})\s*\}\s*$")
MAX_PACKET = 65507


class PacketError(ValueError):
    pass


@dataclass
class DatacastPacket:
    channel: str
    timestamp: float
    samples: np.ndarray


def parse_packet(raw: bytes) -> DatacastPacket:
    if not raw or len(raw) > MAX_PACKET:
        raise PacketError("empty or oversized datagram")
    try:
        text = raw.decode("ascii").strip("\x00\r\n ")
    except UnicodeDecodeError as exc:
        raise PacketError("not ASCII text") from exc
    match = _PACKET.match(text)
    if not match:
        raise PacketError(f"not a DATACAST packet: {text[:40]!r}")
    values = np.array([int(v) for v in match.group(3).split(",")], dtype=np.int64)
    info = np.iinfo(np.int32)
    if values.min() < info.min or values.max() > info.max:
        raise PacketError("sample outside 32-bit range")
    timestamp = float(match.group(2))
    if timestamp <= 0:
        raise PacketError("invalid timestamp")
    return DatacastPacket(match.group(1), timestamp, values.astype(np.int32))


def format_packet(channel: str, timestamp: float, samples) -> bytes:
    """Inverse of :func:`parse_packet` (used by tests and the packet replayer)."""
    body = ", ".join(str(int(v)) for v in samples)
    return f"{{'{channel}', {timestamp:.3f}, {body}}}".encode("ascii")
