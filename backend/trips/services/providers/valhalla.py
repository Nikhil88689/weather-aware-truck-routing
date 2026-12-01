"""Valhalla routing with the ``truck`` costing model.

Truck costing respects truck restrictions (weight, height, hazmat, truck routes)
and uses truck speeds, so travel times are realistic for a loaded tractor-trailer.

The public server rejects requests whose straight-line length through all
locations exceeds ~1,500 km. Via-routes are therefore requested leg by leg and
stitched together, and a single leg over the limit fails fast so the planner can
fall back to OSRM without a wasted round-trip.
"""

from __future__ import annotations

from collections import Counter

from django.conf import settings

from ..geo import LatLon, decode_polyline, haversine_mi
from ..http import UpstreamError, post_json
from .base import ProviderRoute, highway_miles, spread_time, stitch

LB_TO_METRIC_TON = 0.000453592
MAX_LEG_CROW_MI = 925.0  # ~1,490 km, just under the public server's 1,500 km limit


class ValhallaProvider:
    name = "valhalla"

    def __init__(self, base_url: str | None = None, max_leg_crow_mi: float = MAX_LEG_CROW_MI):
        self.base_url = (base_url or settings.VALHALLA_URL).rstrip("/")
        self.max_leg_crow_mi = max_leg_crow_mi

    def routes(self, waypoints: list[LatLon], *, gross_weight_lb: float, alternatives: int) -> list[ProviderRoute]:
        legs = list(zip(waypoints, waypoints[1:]))
        too_long = [haversine_mi(a, b) for a, b in legs if haversine_mi(a, b) > self.max_leg_crow_mi]
        if too_long:
            raise UpstreamError("Valhalla routing", f"leg of {too_long[0]:,.0f} mi exceeds the public server limit")
        if len(legs) == 1:
            return self._request(legs[0], gross_weight_lb, alternatives)
        # Multi-leg (via) routes: one request per leg, best route of each, stitched.
        return [stitch([self._request(leg, gross_weight_lb, 0)[0] for leg in legs])]

    def _request(self, leg: tuple[LatLon, LatLon], gross_weight_lb: float, alternatives: int) -> list[ProviderRoute]:
        payload = {
            "locations": [{"lat": lat, "lon": lon} for lat, lon in leg],
            "costing": "truck",
            "costing_options": {"truck": {"weight": round(gross_weight_lb * LB_TO_METRIC_TON, 2)}},
            "units": "miles",
            "directions_type": "maneuvers",
            "alternates": alternatives,
        }
        body = post_json("Valhalla routing", f"{self.base_url}/route", payload)
        trips = [body.get("trip")] + [alt.get("trip") for alt in body.get("alternates", [])]
        routes = [self._parse_trip(trip) for trip in trips if trip]
        if not routes:
            raise UpstreamError("Valhalla routing", "no route found")
        return routes

    def _parse_trip(self, trip: dict) -> ProviderRoute:
        coords: list[LatLon] = []
        spans: list[tuple[int, int, float]] = []
        names: Counter = Counter()
        for leg in trip["legs"]:
            offset = max(0, len(coords) - 1)
            shape = decode_polyline(leg["shape"], precision=6)
            coords.extend(shape if not coords else shape[1:])
            for m in leg.get("maneuvers", []):
                begin, end = offset + m["begin_shape_index"], offset + m["end_shape_index"]
                if end > begin:
                    spans.append((begin, end, float(m.get("time", 0.0))))
                for street in m.get("street_names", []):
                    names[street] += float(m.get("length", 0.0))
        cum_mi, cum_s = spread_time(coords, spans)
        return ProviderRoute(coords=coords, cum_miles=cum_mi, cum_seconds=cum_s, provider=self.name, highway_miles=highway_miles(names))
