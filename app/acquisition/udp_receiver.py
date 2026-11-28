"""UDP DATACAST receiver."""
from __future__ import annotations

import logging
import socket
import time

from app.acquisition.source import Source, State
from app.acquisition.udp_parser import PacketError, parse_packet
from app.models.waveform import Segment, make_nslc

log = logging.getLogger(__name__)
STANDARD_RATES = (20.0, 40.0, 50.0, 100.0, 200.0, 250.0, 500.0)


class RateEstimator:
    """Infer the sample rate from consecutive packet timestamps.

    Lost packets can only make an estimate too *low*, so the highest standard
    rate seen over a few intervals is used. Packets are held until then.
    """

    def __init__(self, configured: float = 0.0, needed: int = 4):
        self.rate = configured or None
        self.needed = needed
        self.pending: dict[float, object] = {}

    def add(self, packet) -> list:
        if self.rate:
            return [packet]
        self.pending[packet.timestamp] = packet
        if len(self.pending) < self.needed:
            return []
        ordered = [self.pending[t] for t in sorted(self.pending)]
        found = []
        for a, b in zip(ordered, ordered[1:]):
            estimate = len(a.samples) / (b.timestamp - a.timestamp)
            found += [r for r in STANDARD_RATES if abs(estimate - r) / r < 0.03]
        if not found:
            self.pending.pop(min(self.pending))
            return []
        self.rate = max(found)
        self.pending.clear()
        return ordered


class UdpSource(Source):
    name = "udp"

    def __init__(self, station, channels, on_segment, host="0.0.0.0", port=8888,
                 sample_rate=0.0, timeout=10.0):
        super().__init__(station, channels, on_segment)
        self.host, self.port = host, int(port)
        self.configured_rate = sample_rate
        self.timeout = timeout
        self.bad_packets = 0
        self.foreign_packets = 0
        self.sender: str | None = None
        self.bound_port: int | None = None
        self._rates: dict[str, RateEstimator] = {}

    def run(self) -> None:
        while not self._stop.is_set():
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
                    sock.bind((self.host, self.port))
                except OSError as exc:
                    self.set_state(State.RECONNECTING,
                                   f"Cannot listen on {self.host}:{self.port} ({exc.strerror or exc}). "
                                   "Is another program using the port?")
                    self._stop.wait(2.0)
                    continue
                self.bound_port = sock.getsockname()[1]
                sock.settimeout(0.25)
                self.set_state(State.CONNECTING, f"Listening on {self.host}:{self.bound_port}; waiting for data")
                self._receive(sock)
            finally:
                sock.close()

    def _receive(self, sock) -> None:
        last = 0.0
        while not self._stop.is_set():
            try:
                raw, address = sock.recvfrom(65535)
            except socket.timeout:
                if last and time.monotonic() - last > self.timeout:
                    self.set_state(State.NO_DATA, f"No packets for {self.timeout:.0f} s")
                continue
            except OSError as exc:
                self.set_state(State.RECONNECTING, f"Socket error: {exc}")
                return
            now = time.monotonic()
            # Two Shakes sending to one port must not be mixed into one stream.
            if self.sender and address[0] != self.sender and now - last < self.timeout:
                self.foreign_packets += 1
                self.message = f"Ignoring packets from a second host ({address[0]}); using {self.sender}"
                continue
            if self.handle_datagram(raw):
                self.sender = address[0]
                last = now
                if not self.foreign_packets:
                    self.message = f"Receiving from {address[0]} on port {self.bound_port}"
                self.set_state(State.CONNECTED)

    def handle_datagram(self, raw: bytes) -> bool:
        try:
            packet = parse_packet(raw)
        except PacketError as exc:
            self.bad_packets += 1
            if self.bad_packets in (1, 10, 100) or self.bad_packets % 1000 == 0:
                log.warning("Invalid UDP packet (%d so far): %s", self.bad_packets, exc)
            return False
        if self.accepts(packet.channel):
            estimator = self._rates.setdefault(packet.channel, RateEstimator(self.configured_rate))
            for ready in estimator.add(packet):
                s = self.station
                self.emit(Segment(make_nslc(s.network, s.code, s.location, ready.channel),
                                  ready.timestamp, estimator.rate, ready.samples, self.name))
        return True
