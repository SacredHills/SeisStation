"""Products attached to one USGS event (ShakeMap, Did You Feel It, ...)."""
from __future__ import annotations

from app.integrations.usgs_client import UsgsClient, UsgsError


def parse_details(document: dict) -> dict:
    try:
        props = document["properties"]
        products = props.get("products") or {}
    except (KeyError, TypeError) as exc:
        raise UsgsError("invalid event detail document") from exc
    result = {"url": props.get("url") or "", "felt": props.get("felt"), "mmi": props.get("mmi"),
              "alert": props.get("alert"), "products": sorted(products), "shakemap": None}
    maps = products.get("shakemap")
    if maps:
        best = max(maps, key=lambda p: p.get("preferredWeight", 0))
        contents = best.get("contents") or {}
        images = {name: item.get("url") for name, item in contents.items()
                  if name.endswith((".jpg", ".png")) and item.get("url")}
        preferred = next((images[n] for n in ("download/intensity.jpg", "download/intensity.png")
                          if n in images), next(iter(images.values()), None))
        extra = best.get("properties") or {}
        result["shakemap"] = {"image": preferred, "max_mmi": extra.get("maxmmi"),
                              "page": f"{result['url']}/shakemap" if result["url"] else ""}
    return result


def fetch_details(client: UsgsClient, detail_url: str) -> dict:
    if not detail_url.startswith("https://earthquake.usgs.gov/"):
        raise UsgsError("no USGS detail feed is available for this event")
    return parse_details(client.get_json(detail_url))
