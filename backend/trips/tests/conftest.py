"""Shared fakes: deterministic routing and weather so tests never touch the network."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from django.core.cache import cache

from trips.services.geo import cumulative_miles
from trips.services.providers import ProviderRoute
from trips.services.weather import OpenMeteoClient


def straight_route(a, b, mph: float = 60.0, n: int = 200, provider: str = "fake", highways=None) -> ProviderRoute:
    coords = [(a[0] + (b[0] - a[0]) * i / (n - 1), a[1] + (b[1] - a[1]) * i / (n - 1)) for i in range(n)]
    cum = cumulative_miles(coords)
    return ProviderRoute(
        coords=coords,
        cum_miles=cum,
        cum_seconds=[m / mph * 3600 for m in cum],
        provider=provider,
        highway_miles=highways or {"I-80": cum[-1]},
    )


def bent_route(a, b, via, mph: float = 60.0, provider: str = "fake", highways=None) -> ProviderRoute:
    first = straight_route(a, via, mph, 100, provider)
    second = straight_route(via, b, mph, 100, provider)
    coords = first.coords + second.coords[1:]
    cum = cumulative_miles(coords)
    return ProviderRoute(coords=coords, cum_miles=cum, cum_seconds=[m / mph * 3600 for m in cum], provider=provider, highway_miles=highways or {"I-70": cum[-1]})


class FakeProvider:
    """Returns a fixed list of routes for A→B and a bent route for any via request."""

    name = "fake"

    def __init__(self, routes, fail: bool = False):
        self._routes = routes
        self.fail = fail
        self.calls = []

    def routes(self, waypoints, *, gross_weight_lb, alternatives):
        from trips.services.http import UpstreamError

        self.calls.append((tuple(waypoints), gross_weight_lb, alternatives))
        if self.fail:
            raise UpstreamError("Fake routing", "down")
        if len(waypoints) == 3:
            return [bent_route(waypoints[0], waypoints[2], waypoints[1], highways={f"I-{len(self.calls)}": 100})]
        return list(self._routes)


class FakeWeather(OpenMeteoClient):
    """Weather field defined by a function of (lat, lon, hour) — no HTTP."""

    def __init__(self, field=None):
        super().__init__(base_url="http://fake", api_key="")
        self.field = field or (lambda lat, lon, hour: {"wind_speed_10m": 10.0})
        self.batches = 0

    def _fetch_batch(self, batch):
        self.batches += 1
        out = {}
        for cell, hours in batch:
            start, end = min(hours), max(hours)
            h = start
            while h <= end:
                values = {var: 0.0 for var in ("temperature_2m", "rain", "showers", "snowfall", "wind_speed_10m", "wind_gusts_10m", "visibility")}
                values["weather_code"] = 0
                values.update(self.field(cell[0], cell[1], h))
                out[(cell, h)] = values
                h += timedelta(hours=1)
        return out


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def departure():
    return (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)


CHICAGO = (41.8781, -87.6298)
DENVER = (39.7392, -104.9903)
