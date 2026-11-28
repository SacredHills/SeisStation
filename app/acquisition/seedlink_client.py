"""SeedLink v3 client.

The protocol conversation is handled here (so timeouts, reconnection, sequence
resumption and shutdown are deterministic); miniSEED records are decoded with
ObsPy.
"""
from __future__ import annotations

import io
import logging
import socket
import time

import numpy as np

from app.acquisition.source import Source, State
from app.models.waveform import Segment

log = logging.getLogger(__name__)
HEADER, RECORD = 8, 512


class SeedLinkError(Exception):
    pass


def decode_record(record: bytes) -> list[Segment]:
    from obspy import read
    segments = []
    for tr in read(io.BytesIO(record), format="MSEED"):
        if tr.stats.npts == 0 or tr.stats.sampling_rate <= 0 or tr.data.dtype.kind not in "iuf":
            continue  # log / opaque records carry no waveform
        data = np.asarray(tr.data)
        if data.dtype.kind in "iu":
            data = data.astype(np.int32)
        segments.append(Segment(tr.id, tr.stats.starttime.timestamp, float(tr.stats.sampling_rate),
                                data, "seedlink"))
    return segments


class SeedLinkSource(Source):
    name = "seedlink"

    def __init__(self, station, channels, on_segment, host="rs.local", port=18000,
                 timeout=10.0, reconnect_delay=2.0):
        super().__init__(station, channels, on_segment)
        self.host, self.port = host, int(port)
        self.timeout = timeout
        self.reconnect_delay = reconnect_delay
        self.server_id = ""
        self.last_sequence: int | None = None
        self.sequence_jumps = 0
        self.reconnects = 0
        self._sock: socket.socket | None = None
        self._buffer = b""

    def interrupt(self) -> None:
        sock = self._sock
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def run(self) -> None:
        delay = self.reconnect_delay
        while not self._stop.is_set():
            got_data = False
            try:
                self._connect()
                got_data = self._stream()
                error = "connection closed by server"
            except socket.timeout:
                error = f"timed out after {self.timeout:.0f} s"
            except socket.gaierror:
                error = f"cannot resolve host '{self.host}'"
            except ConnectionRefusedError:
                error = f"connection refused by {self.host}:{self.port} (is SeedLink running?)"
            except (OSError, SeedLinkError) as exc:
                error = str(exc)
            finally:
                got_data = got_data or self._sock_got_data
                self._close()
            if self._stop.is_set():
                break
            self.reconnects += 1
            delay = self.reconnect_delay if got_data else delay
            self.set_state(State.RECONNECTING, f"SeedLink {error}; retrying in {delay:.0f} s")
            self._stop.wait(delay)
            delay = min(delay * 2, 60.0)

    _sock_got_data = False

    def _connect(self) -> None:
        self.set_state(State.CONNECTING, f"Connecting to {self.host}:{self.port}")
        self._buffer = b""
        self._sock_got_data = False
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock.settimeout(self.timeout)
        self._send("HELLO")
        self.server_id = self._line()
        organisation = self._line()
        if not self.server_id.lower().startswith("seedlink"):
            raise SeedLinkError(f"unexpected greeting {self.server_id!r}")
        log.info("SeedLink server: %s / %s", self.server_id, organisation)
        self._command(f"STATION {self.station.code} {self.station.network}")
        accepted = 0
        for channel in self.wanted or ["???"]:
            channel = channel.replace("*", "???")
            location = self.station.location if len(self.station.location) == 2 else ""
            try:
                self._command(f"SELECT {location}{channel}.D")
                accepted += 1
            except SeedLinkError as exc:
                log.warning("Server rejected channel %s: %s", channel, exc)
        if not accepted:
            raise SeedLinkError("server rejected every channel selector")
        if self.last_sequence is None:
            self._command("DATA")
        else:
            try:
                self._command(f"DATA {(self.last_sequence + 1) & 0xFFFFFF:06X}")
            except SeedLinkError:
                log.warning("Server cannot resume from sequence %06X", self.last_sequence)
                self.last_sequence = None
                self._command("DATA")
        self._send("END")

    def _stream(self) -> bool:
        self.set_state(State.CONNECTING, "Waiting for data")
        last_data = time.monotonic()
        keepalive_sent = False
        self._sock.settimeout(min(1.0, self.timeout))
        while not self._stop.is_set():
            try:
                header = self._peek(HEADER)
            except socket.timeout:
                idle = time.monotonic() - last_data
                if idle > 3 * self.timeout:
                    raise SeedLinkError(f"no data for {idle:.0f} s")
                if idle > self.timeout:
                    self.set_state(State.NO_DATA, f"No data for {idle:.0f} s")
                    if not keepalive_sent:
                        self._send("INFO ID")
                        keepalive_sent = True
                continue
            if header.startswith(b"ERROR") or header.startswith(b"END"):
                raise SeedLinkError("server ended the stream: " + header.decode(errors="replace").strip())
            if not header.startswith(b"SL"):
                raise SeedLinkError("lost packet framing")
            packet = self._read(HEADER + RECORD)
            if packet.startswith(b"SLINFO"):
                continue
            try:
                sequence = int(packet[2:8], 16)
                segments = decode_record(packet[HEADER:])
            except Exception as exc:  # one corrupt record must not end the session
                self.validator.rejected += 1
                log.warning("Bad SeedLink packet: %s", exc)
                continue
            if self.last_sequence is not None and sequence != (self.last_sequence + 1) & 0xFFFFFF:
                self.sequence_jumps += 1
            self.last_sequence = sequence
            last_data = time.monotonic()
            keepalive_sent = False
            self._sock_got_data = True
            for seg in segments:
                if self.accepts(seg.channel):
                    self.set_state(State.CONNECTED, f"Streaming from {self.host}:{self.port}")
                    self.emit(seg)
        return self._sock_got_data

    # ---- framing -----------------------------------------------------------
    def _send(self, text: str) -> None:
        self._sock.sendall(text.encode("ascii") + b"\r")

    def _fill(self, size: int) -> None:
        while len(self._buffer) < size:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise SeedLinkError("connection closed by server")
            self._buffer += chunk

    def _peek(self, size: int) -> bytes:
        self._fill(size)
        return self._buffer[:size]

    def _read(self, size: int) -> bytes:
        self._fill(size)
        data, self._buffer = self._buffer[:size], self._buffer[size:]
        return data

    def _line(self) -> str:
        while b"\r\n" not in self._buffer:
            if len(self._buffer) > 2000:
                raise SeedLinkError("server reply too long")
            self._fill(len(self._buffer) + 1)
        line, self._buffer = self._buffer.split(b"\r\n", 1)
        return line.decode("ascii", errors="replace")

    def _command(self, text: str) -> None:
        self._send(text)
        reply = self._line()
        if reply.strip() != "OK":
            raise SeedLinkError(f"'{text}' answered {reply!r}")

    def _close(self) -> None:
        if self._sock:
            self._sock.close()
        self._sock = None
