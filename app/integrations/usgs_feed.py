"""Official USGS real-time GeoJSON summary feeds.

https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php
"""
BASE = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/"


def feed_url(name: str) -> str:
    return f"{BASE}{name}.geojson"
