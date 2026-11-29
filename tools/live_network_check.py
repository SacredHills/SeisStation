"""Check live station streaming against the real services (needs Internet access).

    python tools/live_network_check.py [radius_km] [station_count] [seconds]
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.app_config import defaults  # noqa: E402
from app.models.station import Station  # noqa: E402
from app.network.monitor import NetworkMonitor  # noqa: E402

config = defaults()["network"]
seconds = 180
if len(sys.argv) > 3:
    config.update(radius_km=float(sys.argv[1]), max_stations=int(sys.argv[2]))
    seconds = int(sys.argv[3])
home = Station("AM", "R0000", "00", 36.7, -119.8, 0.0, "")      # central California
monitor = NetworkMonitor(lambda: config, lambda: home)
packets: dict = {}                   # station -> longest stretch of data in one packet (s)
receive = monitor._segment


def measure(source, seg):
    packets[seg.nslc] = max(packets.get(seg.nslc, 0.0), seg.npts * seg.delta)
    receive(source, seg)


monitor._segment = measure
watched = ""                         # the station that would be on the main display
monitor.start()
try:
    for _ in range(seconds // 10):
        time.sleep(10)
        states = monitor.station_states()
        if not watched:
            watched = next((s.key for s, _, d in states if d is not None), "")
            monitor.focus(watched)
        delays = sorted(d for _, _, d in states if d is not None)
        median = delays[len(delays) // 2] if delays else float("nan")
        print(f"{monitor.status}; chosen {len(states)}, delivering {len(delays)}, median delay {median:.0f} s, "
              f"estimates {len(monitor.current_estimates())}", flush=True)
    lengths = sorted(packets.values())
    if lengths:
        print(f"longest packet per station: median {lengths[len(lengths) // 2]:.1f} s, "
              f"most {lengths[-1]:.1f} s")
    held = monitor.focus_buffer.bounds()
    main_seconds = held[1] - held[0] if held else 0.0
    delay = monitor.delay(watched)
    print(f"main display station {watched}: {main_seconds:.0f} s held, "
          f"{'-' if delay is None else round(delay)} s behind, packets up to "
          f"{max((v for k, v in packets.items() if k.startswith(watched + '.')), default=0):.1f} s")
    for station, state, delay in states:
        print(f"  {station.nslc:18} {station.distance_km:5.0f} km {state:9} "
              f"{'-' if delay is None else round(delay)}")
finally:
    monitor.stop()
if len(delays) < 5:
    sys.exit("fewer than five stations delivered data")
if main_seconds < 30:
    sys.exit("the main display station kept no history")
