"""One SeedLink connection that follows many stations (multi-station mode)."""
from __future__ import annotations

import logging

from app.acquisition.seedlink_client import SeedLinkError, SeedLinkSource
from app.models.station import Station

log = logging.getLogger(__name__)


class NetworkSource(SeedLinkSource):
    name = "stations"

    def __init__(self, stations: list, on_segment, host: str, port: int, timeout: float = 20.0):
        super().__init__(Station("", "", ""), [], on_segment, host=host, port=port, timeout=timeout)
        self.stations = list(stations)

    def _connect(self) -> None:
        from app.acquisition.source import State
        self.set_state(State.CONNECTING, f"Connecting to {self.host}:{self.port}")
        self._buffer = b""
        self._sock_got_data = False
        self.last_sequence = None             # sequence numbers are per station here
        self._sock = self._open()
        self._send("HELLO")
        self.server_id = self._line()
        self._line()
        if not self.server_id.lower().startswith("seedlink"):
            raise SeedLinkError(f"unexpected greeting {self.server_id!r}")
        accepted = 0
        for number, s in enumerate(self.stations):
            if self._stop.is_set():
                raise SeedLinkError("stopped")
            if number and number % 20 == 0:          # long lists take a while: show how far it is
                self.set_state(State.CONNECTING, f"asked for {number} of {len(self.stations)} stations")
            try:
                self._command(f"STATION {s.code} {s.network}")
                self._command(f"SELECT {s.location}{s.channel}.D")
                self._command("DATA")
                accepted += 1
            except SeedLinkError as exc:
                log.info("Server refused station %s: %s", s.key, exc)
        if not accepted:
            raise SeedLinkError("server refused every station")
        self._send("END")

    def _open(self):
        import socket
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.settimeout(self.timeout)
        return sock

    def accepts(self, channel: str) -> bool:
        return True
