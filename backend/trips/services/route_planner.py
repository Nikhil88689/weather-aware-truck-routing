"""Produce exactly three meaningfully different truck routes.

Public routing engines often return only one or two alternatives. To always give
the driver three real choices we:

1. ask Valhalla (truck costing) for the best route + its native alternates;
2. if fewer than three *distinct* routes come back, route through via-points
   offset perpendicular to the trip on either side of the corridor — a standard
   way to force a different highway choice;
3. fall back to OSRM (with truck speed caps) if Valhalla is unavailable.

Candidates that mostly overlap an already-chosen route, or that are unreasonable
detours, are discarded.
"""

from __future__ import annotations

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.cache import cache

from .geo import LatLon, bearing_deg, destination_point, haversine_mi, interpolate_along, resample
from .http import UpstreamError
from .providers import OsrmProvider, ProviderRoute, RoutingProvider, ValhallaProvider

log = logging.getLogger(__name__)

ROUTE_COUNT = 3
OVERLAP_LIMIT = 0.80  # a candidate sharing >80% of its length with a chosen route is "the same route"
DETOUR_LIMITS = (1.35, 1.8)  # max duration vs fastest: strict first, relaxed if still short of three


def overlap_ratio(candidate: ProviderRoute, other: ProviderRoute, tolerance_mi: float = 1.0) -> float:
    """Share of the candidate's length that runs within ``tolerance_mi`` of ``other``."""
    step = max(0.5, candidate.distance_mi / 300)
    cand_pts = resample(candidate.coords, candidate.cum_miles, step)
    other_pts = resample(other.coords, other.cum_miles, max(0.25, other.distance_mi / 2000))
    cell = 0.05  # degrees, ~3.5 mi — bigger than the tolerance so neighbours cover it
    buckets: dict[tuple[int, int], list[LatLon]] = {}
    for p in other_pts:
        buckets.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append(p)
    near = 0
    for p in cand_pts:
        bi, bj = int(p[0] // cell), int(p[1] // cell)
        if any(
            haversine_mi(p, q) <= tolerance_mi
            for di in (-1, 0, 1)
            for dj in (-1, 0, 1)
            for q in buckets.get((bi + di, bj + dj), ())
        ):
            near += 1
    return near / len(cand_pts)


def _via_points(primary: ProviderRoute, origin: LatLon, destination: LatLon) -> list[LatLon]:
    """Points offset left/right of the corridor at increasing distances."""
    straight = haversine_mi(origin, destination)
    heading = bearing_deg(origin, destination)
    vias: list[LatLon] = []
    # (position along the primary route, offset as a share of trip length) — gentlest detours first.
    for anchor, fraction in ((0.5, 0.18), (0.5, 0.35), (0.33, 0.25)):
        offset = min(160.0, max(6.0, straight * fraction))
        point, _ = interpolate_along(primary.coords, primary.cum_miles, primary.distance_mi * anchor)
        for side in (90, -90):
            vias.append(destination_point(point, heading + side, offset))
    return vias


class RoutePlanner:
    def __init__(self, primary: RoutingProvider | None = None, fallback: RoutingProvider | None = None):
        self.primary = primary or ValhallaProvider()
        self.fallback = fallback or OsrmProvider()

    def find_routes(self, origin: LatLon, destination: LatLon, gross_weight_lb: float) -> list[ProviderRoute]:
        key = self._cache_key(origin, destination, gross_weight_lb)
        cached = cache.get(key)
        if cached:
            return cached
        routes = self._find(origin, destination, gross_weight_lb)
        cache.set(key, routes, settings.ROUTE_CACHE_SECONDS)
        return routes

    # ------------------------------------------------------------------
    def _find(self, origin: LatLon, destination: LatLon, weight: float) -> list[ProviderRoute]:
        provider: RoutingProvider = self.primary
        try:
            candidates = provider.routes([origin, destination], gross_weight_lb=weight, alternatives=2)
        except UpstreamError as exc:
            log.warning("primary router failed, using fallback: %s", exc)
            provider = self.fallback
            candidates = provider.routes([origin, destination], gross_weight_lb=weight, alternatives=3)

        chosen = self._select(candidates, [], DETOUR_LIMITS[0])
        if len(chosen) < ROUTE_COUNT:
            detours = self._detours(provider, chosen[0], origin, destination, weight)
            for limit in DETOUR_LIMITS:
                chosen = self._select(detours, chosen, limit)
                if len(chosen) >= ROUTE_COUNT:
                    break
        if len(chosen) < ROUTE_COUNT and provider is not self.fallback:
            try:
                extra = self.fallback.routes([origin, destination], gross_weight_lb=weight, alternatives=3)
                chosen = self._select(extra, chosen, DETOUR_LIMITS[-1])
            except UpstreamError as exc:
                log.info("fallback alternatives unavailable: %s", exc)
        return sorted(chosen, key=lambda r: r.duration_s)[:ROUTE_COUNT]

    def _detours(self, provider: RoutingProvider, primary: ProviderRoute, origin: LatLon, destination: LatLon, weight: float) -> list[ProviderRoute]:
        vias = _via_points(primary, origin, destination)

        def route_via(via: LatLon) -> ProviderRoute | None:
            try:
                return provider.routes([origin, via, destination], gross_weight_lb=weight, alternatives=0)[0]
            except UpstreamError:
                return None  # e.g. via-point over water or no road nearby

        # Small pool: public routing servers rate-limit aggressive clients.
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(route_via, vias[:6]))
        return [r for r in results if r is not None]

    @staticmethod
    def _select(candidates: list[ProviderRoute], chosen: list[ProviderRoute], detour_limit: float) -> list[ProviderRoute]:
        chosen = list(chosen)
        for cand in sorted(candidates, key=lambda r: r.duration_s):
            if len(chosen) >= ROUTE_COUNT:
                break
            if chosen:
                fastest = min(r.duration_s for r in chosen)
                if cand.duration_s > fastest * detour_limit:
                    continue
                if any(overlap_ratio(cand, existing) > OVERLAP_LIMIT for existing in chosen):
                    continue
            chosen.append(cand)
        return chosen

    @staticmethod
    def _cache_key(origin: LatLon, destination: LatLon, weight: float) -> str:
        raw = f"{origin[0]:.4f},{origin[1]:.4f}|{destination[0]:.4f},{destination[1]:.4f}|{round(weight, -3)}"
        return "routes:" + hashlib.sha1(raw.encode()).hexdigest()
