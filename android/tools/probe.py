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
import re, urllib.request, gzip
def info(what):
    s = socket.create_connection(("rtserve.earthscope.org", 18000), timeout=60)
    f = s.makefile("rb"); t = time.time()
    s.sendall(b"HELLO\r\n"); f.readline(); f.readline()
    s.sendall(f"INFO {what}\r\n".encode())
    xml = bytearray(); packets = 0
    while True:
        head = f.read(8)
        if not head.startswith(b"SLINFO"): print("other", head); break
        rec = f.read(512); packets += 1
        off = int.from_bytes(rec[44:46], "big"); n = int.from_bytes(rec[30:32], "big")
        xml += rec[off:off+n]
        if head[7:8] != b"*": break
    text = xml.decode("ascii", "replace")
    print(what, packets, "packets", len(text), "chars", round(time.time()-t, 1), "s")
    print(text[:900])
    for code in ("SSS", "RVR", "PASC", "ADO"):
        m = re.search(r'<station[^>]*name="%s"[^>]*network="CI".*?(</station>|/>)' % code, text, re.S)
        print(code, m.group(0)[:700] if m else None)
    print("stations", text.count("<station "), "CI", len(re.findall(r'network="CI"', text)))
info("STATIONS")
info("STREAMS")
for url in ("http://rtserve.earthscope.org:18000/streamids?match=CI_PASC", "http://rtserve.earthscope.org:18000/streams?match=CI_PASC",
            "http://rtserve.earthscope.org/streamids?match=CI_PASC"):
    try:
        r = urllib.request.urlopen(url, timeout=20); body = r.read(); print(url, r.status, len(body)); print(body[:600])
    except Exception as e:
        print(url, e)
