"""OSRM fallback provider.

OSRM's public server only offers a car profile, so per-segment times are slowed to
a truck-realistic maximum speed. Used only when Valhalla is unavailable or cannot
produce enough distinct alternatives.
"""

from __future__ import annotations

from collections import Counter

from django.conf import settings

from ..geo import LatLon, cumulative_miles, decode_polyline
from ..http import UpstreamError, get_json
from .base import ProviderRoute, highway_miles

TRUCK_MAX_MPH = 65.0


class OsrmProvider:
    name = "osrm"

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.OSRM_URL).rstrip("/")

    def routes(self, waypoints: list[LatLon], *, gross_weight_lb: float, alternatives: int) -> list[ProviderRoute]:
        path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in waypoints)
        params = {
            "alternatives": str(alternatives) if alternatives and len(waypoints) == 2 else "false",
            "overview": "full",
            "geometries": "polyline6",
            "annotations": "duration",
            "steps": "true",  # needed for road refs ('I 40'), used to label routes
        }
        body = get_json("OSRM routing", f"{self.base_url}/route/v1/driving/{path}", params=params)
        if body.get("code") != "Ok" or not body.get("routes"):
            raise UpstreamError("OSRM routing", body.get("message") or body.get("code") or "no route found")
        return [self._parse_route(route) for route in body["routes"]]

    def _parse_route(self, route: dict) -> ProviderRoute:
        coords = decode_polyline(route["geometry"], precision=6)
        cum_mi = cumulative_miles(coords)
        seg_seconds: list[float] = []
        names: Counter = Counter()
        for leg in route["legs"]:
            seg_seconds.extend(leg.get("annotation", {}).get("duration", []))
            for step in leg.get("steps", []):
                for ref in (step.get("ref") or "").split(";"):
                    if ref.strip():
                        names[ref.strip()] += step.get("distance", 0) / 1609.344
        if len(seg_seconds) != len(coords) - 1:  # annotations unavailable: spread total time by distance
            total = float(route["duration"])
            seg_seconds = [
                total * (cum_mi[i + 1] - cum_mi[i]) / cum_mi[-1] if cum_mi[-1] else 0.0 for i in range(len(coords) - 1)
            ]
        cum_s = [0.0]
        for i, seconds in enumerate(seg_seconds):
            truck_floor = (cum_mi[i + 1] - cum_mi[i]) / TRUCK_MAX_MPH * 3600
            cum_s.append(cum_s[-1] + max(float(seconds), truck_floor))
        return ProviderRoute(coords=coords, cum_miles=cum_mi, cum_seconds=cum_s, provider=self.name, highway_miles=highway_miles(names))
