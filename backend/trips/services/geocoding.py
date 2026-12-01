"""Place search via Photon (OpenStreetMap data, built for type-ahead)."""

from __future__ import annotations

import hashlib

from django.conf import settings
from django.core.cache import cache

from .http import get_json

GEOCODE_CACHE_SECONDS = 24 * 60 * 60
# Photon layers that make sense as trip endpoints.
LAYERS = ("city", "locality", "district", "county", "state", "house", "street")


def search_places(query: str, limit: int = 6, near: tuple[float, float] | None = None) -> list[dict]:
    query = " ".join(query.split())[:120]
    if len(query) < 2:
        return []
    key = "geo:" + hashlib.sha1(f"{query.lower()}|{limit}|{near}".encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached

    params: list[tuple[str, str]] = [("q", query), ("limit", str(limit * 2)), ("lang", "en")]
    params += [("layer", layer) for layer in LAYERS]
    if near:
        params += [("lat", f"{near[0]:.3f}"), ("lon", f"{near[1]:.3f}")]
    body = get_json("Place search", settings.PHOTON_URL, params=params, timeout=8)

    results, seen = [], set()
    for feature in body.get("features", []):
        props = feature.get("properties", {})
        lon, lat = feature.get("geometry", {}).get("coordinates", [None, None])
        if lat is None:
            continue
        label = format_label(props)
        if label in seen:
            continue
        seen.add(label)
        results.append({"name": label, "short": props.get("name") or label.split(",")[0], "lat": lat, "lon": lon, "kind": props.get("type") or props.get("osm_value")})
        if len(results) >= limit:
            break
    cache.set(key, results, GEOCODE_CACHE_SECONDS)
    return results


def format_label(props: dict) -> str:
    street = " ".join(p for p in (props.get("housenumber"), props.get("street")) if p)
    name = props.get("name")
    city = props.get("city") or props.get("town") or props.get("village")
    parts = [name, street, city if city != name else None, props.get("state"), _country(props)]
    out: list[str] = []
    for part in parts:
        if part and part not in out:
            out.append(part)
    return ", ".join(out)


def _country(props: dict) -> str | None:
    return "USA" if props.get("countrycode") == "US" else props.get("country")
