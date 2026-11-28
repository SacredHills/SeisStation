import socket

import numpy as np
import pytest

from app.acquisition.source import State
from app.acquisition.udp_parser import PacketError, format_packet, parse_packet
from app.acquisition.udp_receiver import RateEstimator, UdpSource
from app.models.station import Station
from conftest import T0, wait_for

# Example layout from https://manual.raspberryshake.org/udp.html
DOCUMENTED = b"{'SHZ', 1507760140.530, 614, 916, 1095, 1156, 839, -923}"


def test_parses_documented_format():
    p = parse_packet(DOCUMENTED)
    assert p.channel == "SHZ"
    assert p.timestamp == pytest.approx(1507760140.530)
    assert p.samples.tolist() == [614, 916, 1095, 1156, 839, -923]
    assert p.samples.dtype == np.int32


@pytest.mark.parametrize("raw", [
    b"", b"hello", b"{'SHZ', 150.0}", b"{'SHZ', 150.0, 1, 2", b"{'SHZ', 150.0, 1, x}",
    b"{SHZ, 150.0, 1}", b"{'SHZ', abc, 1}", b"{'SHZ', 150.0, 1.5}", b"{'SHZ', 150.0, 99999999999}",
    b"{'SHZ', 150.0, 1}{'SHZ', 151.0, 2}", b"\xff\xfe\x00", b"{'SHZ', 0, 1}"])
def test_rejects_malformed(raw):
    with pytest.raises(PacketError):
        parse_packet(raw)


def test_roundtrip():
    p = parse_packet(format_packet("EHZ", T0 + 0.25, range(-5, 20)))
    assert p.samples.tolist() == list(range(-5, 20)) and p.timestamp == pytest.approx(T0 + 0.25)


def packets(channel="EHZ", count=8, n=25, rate=100.0):
    return [format_packet(channel, T0 + i * n / rate, [i] * n) for i in range(count)]


@pytest.mark.parametrize("rate,n", [(100.0, 25), (50.0, 25)])
def test_rate_inference_even_with_loss_and_reordering(rate, n):
    estimator = RateEstimator()
    raw = packets(count=8, n=n, rate=rate)
    order = [1, 0, 3, 4, 5, 6]           # packet 2 lost, 0/1 swapped
    out = []
    for i in order:
        out += estimator.add(parse_packet(raw[i]))
    assert estimator.rate == rate
    assert [p.timestamp for p in out] == sorted(p.timestamp for p in out)
    assert len(out) == len(order)


def test_receiver_over_a_real_socket():
    received = []
    source = UdpSource(Station(code="R1234"), ["EHZ"], lambda name, seg: received.append(seg),
                       host="127.0.0.1", port=0, timeout=0.5)
    source.start()
    try:
        assert wait_for(lambda: source.bound_port)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        raw = packets()
        for datagram in [*raw[:5], b"garbage", raw[4], raw[7], raw[6], *packets("EHN")]:
            sender.sendto(datagram, ("127.0.0.1", source.bound_port))
        assert wait_for(lambda: len(received) >= 8)
        sender.close()
        assert {s.nslc for s in received} == {"AM.R1234.00.EHZ"}     # EHN filtered out
        assert received[0].sample_rate == 100.0 and received[0].data.tolist() == [0] * 25
        totals = source.validator.totals()
        assert totals["duplicates"] == 1 and totals["gaps"] >= 1 and totals["out_of_order"] == 1
        assert source.bad_packets == 1
        assert wait_for(lambda: source.state == State.NO_DATA, 3)
    finally:
        source.stop()
    assert source.state == State.DISCONNECTED


def test_port_in_use_reports_clear_error():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    source = UdpSource(Station(), [], lambda *a: None, host="127.0.0.1", port=blocker.getsockname()[1])
    source.start()
    try:
        assert wait_for(lambda: "Cannot listen" in source.message)
    finally:
        source.stop()
        blocker.close()
