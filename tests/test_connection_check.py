import socket
import threading
import time

from app.acquisition.connection_test import check_seedlink, check_udp
from app.acquisition.udp_parser import format_packet


def free_port(kind=socket.SOCK_DGRAM):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_udp_check_reports_received_channels():
    port = free_port()
    stop = threading.Event()

    def send():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            while not stop.wait(0.05):
                sock.sendto(format_packet("EHZ", time.time(), [1, 2, 3]), ("127.0.0.1", port))

    thread = threading.Thread(target=send)
    thread.start()
    try:
        ok, text = check_udp("127.0.0.1", port, 0.6)
    finally:
        stop.set()
        thread.join()
    assert ok and "EHZ" in text


def test_udp_check_silence_and_refused_seedlink():
    ok, text = check_udp("127.0.0.1", free_port(), 0.2)
    assert not ok and "No packets" in text
    ok, text = check_seedlink("127.0.0.1", free_port(socket.SOCK_STREAM), 1)
    assert not ok and "Cannot reach" in text


def test_seedlink_check_identifies_server():
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        conn, _ = server.accept()
        with conn:
            conn.recv(100)
            conn.sendall(b"SeedLink v3.1 (test)\r\nTest server\r\n")

    thread = threading.Thread(target=serve)
    thread.start()
    ok, text = check_seedlink("127.0.0.1", server.getsockname()[1], 2)
    thread.join()
    server.close()
    assert ok and "Test server" in text
