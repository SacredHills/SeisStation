"""Base map configuration. The bundled country outlines always work offline."""
from __future__ import annotations

from app.utilities.platform_utils import asset_path


def basemap_path():
    return asset_path("maps", "world_countries_50m.geojson")


def detail_path():
    """State, county, lake and river outlines plus place names (tools/make_basemap.py)."""
    return asset_path("maps", "detail.json")


FAULTS_ATTRIBUTION = "Faults: GEM Active Faults (CC BY-SA 4.0)"


def faults_path():
    """Active fault traces and plate boundaries (tools/make_faults.py)."""
    return asset_path("maps", "faults.geojson")


def provider_config(map_settings: dict) -> dict:
    url = map_settings["tile_url"].strip()
    use = bool(map_settings["use_online_tiles"]) and url.startswith("https://") and "{z}" in url
    attribution = "Made with Natural Earth"
    if use:
        attribution = f"{map_settings['tile_attribution']} · {attribution}"
    return {"tiles": url if use else "", "attribution": attribution}
