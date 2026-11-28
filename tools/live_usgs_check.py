"""Check the USGS client against the live service (needs Internet access)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.integrations.usgs_client import UsgsClient  # noqa: E402
from app.integrations.usgs_event_details import fetch_details  # noqa: E402

client = UsgsClient(30)
feed, _, invalid = client.fetch_feed("2.5_week")
print(f"feed: {len(feed)} events, {invalid} invalid")
queried, _, bad = client.query(start=time.time() - 7 * 86400, min_magnitude=4.5, limit=50)
print(f"query: {len(queried)} events, {bad} invalid")
details = fetch_details(client, queried[0].detail_url)
print("details:", details["products"])
if not feed or not queried or invalid > len(feed) // 10:
    sys.exit("unexpected USGS response")
