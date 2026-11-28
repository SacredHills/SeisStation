"""SeedLink client against a local server speaking the v3 protocol with real miniSEED."""
import socket
import threading

import numpy as np

from app.acquisition.seedlink_client import SeedLinkSource, decode_record
from app.acquisition.source import State
from app.models.station import Station
from app.models.waveform import merge_segments
from app.recording.miniseed_exporter import encode
from conftest import T0, noise, segment, wait_for


def records(count=6, per=200, channel="EHZ"):
    data = noise(count * per / 100.0)
    out = []
    for i in range(count):
        blob = encode([segment(T0 + i * per / 100, data=data[i * per:(i + 1) * per],
                               nslc=f"AM.R1234.00.{channel}")])
        assert len(blob) == 512
        out.append(blob)
    return data, out


class FakeSeedLink(threading.Thread):
    def __init__(self, batches):
        super().__init__(daemon=True)
        self.batches = batches            # one list of (seq, record) per connection
        self.commands: list[list[str]] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        self.hold = threading.Event()

    def run(self):
        try:
            for batch in self.batches:
                conn, _ = self.sock.accept()
                self._serve(conn, batch)
        except OSError:
            pass

    def _serve(self, conn, batch):
        log, buffer = [], b""
        self.commands.append(log)
        with conn:
            while True:
                while b"\r" not in buffer:
                    chunk = conn.recv(100)
                    if not chunk:
                        return
                    buffer += chunk
                line, buffer = buffer.split(b"\r", 1)
                command = line.decode().strip()
                log.append(command)
                if command == "HELLO":
                    conn.sendall(b"SeedLink v3.1 (fake)\r\nTest server\r\n")
                elif command == "END":
                    break
                else:
                    conn.sendall(b"OK\r\n")
            for seq, record in batch:
                packet = b"SL%06X" % seq + record
                for i in range(0, len(packet), 100):   # arbitrary TCP fragmentation
                    conn.sendall(packet[i:i + 100])
            if batch is self.batches[-1]:
                self.hold.wait(10)

    def close(self):
        self.hold.set()
        self.sock.close()


def test_decode_record_preserves_samples():
    data, recs = records(1)
    (seg,) = decode_record(recs[0])
    assert seg.nslc == "AM.R1234.00.EHZ" and seg.sample_rate == 100
    assert np.array_equal(seg.data, data) and seg.start == T0


def test_stream_reconnect_and_sequence_resume():
    data, recs = records(6)
    server = FakeSeedLink([[(i, recs[i]) for i in range(3)], [(i, recs[i]) for i in range(3, 6)]])
    server.start()
    received = []
    source = SeedLinkSource(Station(code="R1234"), ["EHZ", "EHN"], lambda n, s: received.append(s),
                            "127.0.0.1", server.port, timeout=3, reconnect_delay=0.1)
    source.start()
    try:
        assert wait_for(lambda: len(received) == 6)
        assert source.state == State.CONNECTED and source.reconnects == 1
        (merged,) = merge_segments(received)
        assert np.array_equal(merged.data, data)
        assert server.commands[0] == ["HELLO", "STATION R1234 AM", "SELECT 00EHZ.D", "SELECT 00EHN.D",
                                      "DATA", "END"]
        assert "DATA 000003" in server.commands[1]
        assert source.sequence_jumps == 0
    finally:
        source.stop()
        server.close()


def test_connection_refused_is_reported_and_stop_is_prompt():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    source = SeedLinkSource(Station(), ["EHZ"], lambda *a: None, "127.0.0.1", port, timeout=1,
                            reconnect_delay=0.1)
    source.start()
    assert wait_for(lambda: source.state == State.RECONNECTING)
    assert "refused" in source.message or "SeedLink" in source.message
    source.stop(timeout=3)
    assert source.state == State.DISCONNECTED


def test_obspy_client_accepts_our_test_server():
    """Guards the fake server against drifting from what a standard client expects."""
    from obspy.clients.seedlink.client.seedlinkconnection import SeedLinkConnection
    _, recs = records(1)
    server = FakeSeedLink([[(0, recs[0])]])
    server.start()
    connection = SeedLinkConnection(timeout=5)
    connection.set_sl_address(f"127.0.0.1:{server.port}")
    connection.add_stream("AM", "R1234", "EHZ", seqnum=-1, timestamp=None)
    packet = connection.collect()
    assert packet.get_trace().id == "AM.R1234.00.EHZ"
    connection.close()
    server.close()
