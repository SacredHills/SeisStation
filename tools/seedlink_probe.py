"""Temporary diagnostic: what does the live SeedLink server offer, and which selectors work?"""
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from obspy.clients.seedlink.basic_client import Client  # noqa: E402

from app.network.stations import choose, fetch_stations  # noqa: E402

HOST = "rtserve.earthscope.org"
found = fetch_stations("https://service.earthscope.org/fdsnws/station/1/query", 36.7, -119.8, 400, time.time())
print("metadata stations", len(found))
start = time.time()
try:
    info = Client(HOST, timeout=90).get_info(level="channel")
    print("INFO entries", len(info), "seconds", round(time.time() - start), "sample", info[:5])
    have = {(n, s, loc, c) for n, s, loc, c in info}
    listed = [x for x in found if (x.network, x.code, x.location, x.channel) in have]
    print("exact matches", len(listed))
    for x in found[:40]:
        print(x.nslc, sorted({(loc, c) for n, s, loc, c in info if (n, s) == (x.network, x.code) and c[-1] == "Z"}))
except Exception as exc:
    print("INFO failed", type(exc).__name__, exc)
    listed = []


def trial(commands, seconds=25):
    seen = {}
    with socket.create_connection((HOST, 18000), timeout=20) as s:
        s.settimeout(5)
        replies = []
        for c in ["HELLO", *commands]:
            s.sendall(c.encode() + b"\r")
            time.sleep(0.15)
            replies.append((c, s.recv(500)))
        s.sendall(b"END\r")
        data, end = b"", time.time() + seconds
        while time.time() < end:
            try:
                data += s.recv(65536)
            except socket.timeout:
                pass
            while len(data) >= 520:
                i = data.find(b"SL")
                packet, data = data[i:i + 520], data[i + 520:]
                if len(packet) == 520:
                    key = packet[16:28].decode(errors="replace")
                    seen[key] = seen.get(key, 0) + 1
    print(commands[:6], "->", seen, "| replies", [r for _, r in replies][:4])


for x in (listed or found)[:4]:
    trial([f"STATION {x.code} {x.network}", f"SELECT {x.location}{x.channel}.D", "DATA"])
    trial([f"STATION {x.code} {x.network}", f"SELECT ??{x.channel[:2]}?.D", "DATA"])
    trial([f"STATION {x.code} {x.network}", "DATA"])
picked = choose(listed or found, 12, 400)
commands = []
for x in picked:
    commands += [f"STATION {x.code} {x.network}", f"SELECT {x.location}{x.channel}.D", "DATA"]
trial(commands, 60)
print([x.nslc for x in picked])
