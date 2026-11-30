"""Temporary: how does the server answer different history requests?"""
import socket, time, datetime

def run(label, commands, seconds=45):
    s = socket.create_connection(("rtserve.earthscope.org", 18000), timeout=20)
    f = s.makefile("rb")
    def send(t): s.sendall((t + "\r\n").encode())
    send("HELLO"); print(label, "|", f.readline().strip(), f.readline().strip())
    for c in commands:
        send(c); print("   ", c, "->", f.readline().strip())
    send("END")
    start = time.time(); n = 0; first = None; times = []
    s.settimeout(15)
    try:
        while time.time() - start < seconds:
            head = f.read(8)
            if head[:2] != b"SL":
                print("    other:", head, f.read1(80)); break
            rec = f.read(512); n += 1
            y = int.from_bytes(rec[20:22], "big"); d = int.from_bytes(rec[22:24], "big")
            stamp = datetime.datetime(y, 1, 1) + datetime.timedelta(d - 1, rec[24]*3600 + rec[25]*60 + rec[26])
            times.append(stamp)
            if first is None: first = time.time() - start
    except OSError as e:
        print("    stopped:", e)
    print(f"    {n} packets, first after {first}, data {min(times) if times else None} .. {max(times) if times else None}")
    s.close()

now = datetime.datetime.utcnow()
def stamp(m):
    t = now - datetime.timedelta(minutes=m)
    return f"{t.year},{t.month},{t.day},{t.hour},{t.minute},{t.second}"
one = ["STATION PASC CI", "SELECT 00BHZ.D"]
print("now", now)
import urllib.request, gzip
for url in ("https://rtserve.earthscope.org/streams?match=CI_PASC", "https://rtserve.earthscope.org:18000/streams?match=CI_PASC",
            "https://rtserve.earthscope.org/streams?match=_%5BHBES%5D_H_Z%2F", "http://rtserve.earthscope.org/streams?match=_%5BHBES%5D_H_Z%2F",
            "https://rtserve.earthscope.org/streams?match=CI_.*_%5BHBES%5D_H_Z"):
    try:
        t = time.time()
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"Accept-Encoding": "gzip"}), timeout=25)
        raw = r.read(); body = gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw
        lines = body.splitlines()
        print(url, r.status, len(raw), len(body), len(lines), round(time.time() - t, 1)); print(lines[:4])
        print([l for l in lines if b"CI_ADO" in l or b"CI_PASC_00_H" in l][:6])
    except Exception as e:
        print(url, e)
