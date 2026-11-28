"""One-shot connection checks for the settings page (run off the UI thread)."""
from __future__ import annotations

import socket
import time

from app.acquisition.udp_parser import PacketError, parse_packet


def check_seedlink(host: str, port: int, timeout: float = 10.0) -> tuple[bool, str]:
    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b"HELLO\r")
            reply = b""
            while reply.count(b"\r\n") < 2 and len(reply) < 2000:
                chunk = sock.recv(500)
                if not chunk:
                    break
                reply += chunk
    except OSError as exc:
        return False, f"Cannot reach {host}:{port}: {exc}"
    lines = reply.decode("ascii", errors="replace").splitlines()
    if not lines or not lines[0].lower().startswith("seedlink"):
        return False, f"{host}:{port} answered, but not as a SeedLink server"
    ms = (time.monotonic() - started) * 1000
    return True, f"SeedLink server reachable in {ms:.0f} ms:\n" + "\n".join(lines[:2])


def check_udp(host: str, port: int, timeout: float = 5.0) -> tuple[bool, str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        try:
            sock.bind((host, port))
        except OSError as exc:
            return False, f"Cannot listen on {host}:{port}: {exc}"
        deadline = time.monotonic() + timeout
        channels, bad, sender = {}, 0, ""
        while time.monotonic() < deadline:
            sock.settimeout(max(0.05, deadline - time.monotonic()))
            try:
                raw, address = sock.recvfrom(65535)
            except socket.timeout:
                break
            try:
                packet = parse_packet(raw)
            except PacketError:
                bad += 1
                continue
            sender = address[0]
            channels[packet.channel] = channels.get(packet.channel, 0) + 1
        if channels:
            found = ", ".join(f"{c} ({n} packets)" for c, n in sorted(channels.items()))
            return True, f"Receiving DATACAST from {sender}: {found}" + (f"; {bad} invalid" if bad else "")
        if bad:
            return False, f"{bad} datagrams arrived but none were DATACAST packets"
        return False, (f"No packets on port {port} within {timeout:.0f} s. Check the Shake's DATACAST "
                       "target IP/port and this computer's firewall.")
    finally:
        sock.close()
