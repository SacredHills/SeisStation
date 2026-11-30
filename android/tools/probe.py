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
run("A DATA", one + ["DATA"], 20)
run("B TIME 15 min", one + [f"TIME {stamp(15)}"])
run("C TIME with end", one + [f"TIME {stamp(15)} {stamp(-600)}"])
run("D DATA seq -1 with start", one + [f"DATA FFFFFF {stamp(15)}"])
run("E DATA 0 with start", one + [f"DATA 000000 {stamp(15)}"])
run("F FETCH 0 with start", one + [f"FETCH 000000 {stamp(15)}"])
run("G TIME HHZ blank location", ["STATION SSS CI", "SELECT BHZ.D", f"TIME {stamp(15)}"])
run("H TIME two stations", one + [f"TIME {stamp(5)}", "STATION RVR CI", "SELECT HHZ.D", f"TIME {stamp(5)}"])
