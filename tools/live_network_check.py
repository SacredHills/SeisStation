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
monitor.start()
try:
    for _ in range(seconds // 10):
        time.sleep(10)
        states = monitor.station_states()
        delays = sorted(d for _, _, d in states if d is not None)
        median = delays[len(delays) // 2] if delays else float("nan")
        print(f"{monitor.status}; chosen {len(states)}, delivering {len(delays)}, median delay {median:.0f} s, "
              f"estimates {len(monitor.current_estimates())}", flush=True)
    for station, state, delay in states:
        print(f"  {station.nslc:18} {station.distance_km:5.0f} km {state:9} "
              f"{'-' if delay is None else round(delay)}")
finally:
    monitor.stop()
if len(delays) < 5:
    sys.exit("fewer than five stations delivered data")
