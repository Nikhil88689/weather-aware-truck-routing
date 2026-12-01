"""API contract tests with routing and weather replaced by deterministic fakes."""

from datetime import timedelta

import pytest
from rest_framework.test import APIClient

from trips.services import heatmap as heatmap_module
from trips.services import trip_planner as planner_module
from trips.services.route_planner import RoutePlanner

from .conftest import CHICAGO, DENVER, FakeProvider, FakeWeather, bent_route, straight_route

STORM_LON = -96.0  # a band of 40 mph wind across the straight route


def storm(lat, lon, hour):
    return {"wind_speed_10m": 40.0 if abs(lon - STORM_LON) < 1.0 else 8.0}


@pytest.fixture
def fakes(monkeypatch):
    routes = [
        straight_route(CHICAGO, DENVER, mph=60, highways={"I-80": 900}),  # fastest, crosses the storm
        bent_route(CHICAGO, DENVER, (45.5, -96.0), mph=60, highways={"I-90": 900}),  # also crosses the storm band
        bent_route(CHICAGO, DENVER, (36.0, -97.0), mph=60, highways={"I-40": 900}),
    ]
    weather = FakeWeather(storm)
    monkeypatch.setattr(planner_module, "RoutePlanner", lambda: RoutePlanner(FakeProvider(routes), FakeProvider([], fail=True)))
    monkeypatch.setattr(planner_module, "OpenMeteoClient", lambda: weather)
    monkeypatch.setattr(heatmap_module, "OpenMeteoClient", lambda: weather)
    return weather


def body(departure, **overrides):
    data = {
        "origin": {"lat": CHICAGO[0], "lon": CHICAGO[1], "name": "Chicago"},
        "destination": {"lat": DENVER[0], "lon": DENVER[1], "name": "Denver"},
        "departure": departure.isoformat(),
        "load_lb": 42_000,
        "interval_mi": 25,
        "apply_hos": True,
    }
    data.update(overrides)
    return data


def test_meta_exposes_rules():
    res = APIClient().get("/api/meta")
    assert res.status_code == 200
    assert res.json()["risk_rules"]["bands"]["wind"]["no_travel"] == 55
    assert res.json()["intervals_mi"] == [10, 25, 50]


def test_plan_returns_three_ranked_routes(fakes, departure):
    res = APIClient().post("/api/trips/plan", body(departure), format="json")
    assert res.status_code == 200, res.content
    data = res.json()
    assert [r["id"] for r in data["routes"]] == ["A", "B", "C"]
    assert sorted(r["summary"]["rank"] for r in data["routes"]) == [1, 2, 3]
    for route in data["routes"]:
        cps = route["checkpoints"]
        assert cps[0]["mile"] == 0 and cps[-1]["mile"] == route["distance_mi"]
        levels = route["summary"]["miles_by_level"]
        assert sum(levels.values()) + route["summary"]["unknown_mi"] == pytest.approx(route["distance_mi"], abs=0.5)
        assert route["path"][0][2] == 0 and route["path"][-1][2] == pytest.approx(route["total_s"], abs=1)
        assert [p[2] for p in route["path"]] == sorted(p[2] for p in route["path"])


def test_heavy_load_in_wind_band_is_severe_and_steers_recommendation(fakes, departure):
    data = APIClient().post("/api/trips/plan", body(departure), format="json").json()
    by_id = {r["id"]: r for r in data["routes"]}
    # 40 mph + 42,000 lb → Severe on routes crossing the band.
    assert by_id["A"]["summary"]["severe_mi"] > 0
    severe_cp = next(c for c in by_id["A"]["checkpoints"] if c["risk"]["level"] == "severe")
    assert severe_cp["risk"]["load_adjusted"] is True
    winner = data["recommendation"]["route_id"]
    assert by_id[winner]["summary"]["severe_mi"] == min(r["summary"]["severe_mi"] for r in data["routes"])


def test_light_load_same_wind_is_only_high(fakes, departure):
    data = APIClient().post("/api/trips/plan", body(departure, load_lb=20_000), format="json").json()
    assert all(r["summary"]["severe_mi"] == 0 for r in data["routes"])
    assert any(r["summary"]["high_mi"] > 0 for r in data["routes"])


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"interval_mi": 15}, "interval_mi"),
        ({"load_lb": -5}, "load_lb"),
        ({"load_lb": 90_000}, "load_lb"),
        ({"destination": {"lat": CHICAGO[0], "lon": CHICAGO[1]}}, "destination"),
    ],
)
def test_plan_validation(overrides, field, departure):
    res = APIClient().post("/api/trips/plan", body(departure, **overrides), format="json")
    assert res.status_code == 400
    assert field in res.json()["details"]


def test_past_departure_rejected(departure):
    res = APIClient().post("/api/trips/plan", body(departure - timedelta(days=1)), format="json")
    assert res.status_code == 400 and "departure" in res.json()["details"]


def test_heatmap_grid_and_series(fakes, departure):
    line = [[CHICAGO[1], CHICAGO[0]], [DENVER[1], DENVER[0]]]
    res = APIClient().post("/api/trips/heatmap", {"routes": [line], "departure": departure.isoformat(), "load_lb": 42_000}, format="json")
    assert res.status_code == 200, res.content
    data = res.json()
    assert data["hours"] == heatmap_module.HOURS and 0 < len(data["cells"]) <= heatmap_module.MAX_CELLS
    assert all(len(row) == heatmap_module.HOURS for row in data["series"]["risk"])
    # Storm band cells score Severe (≥3) for a 42,000 lb load; calm cells stay Low.
    storm_rows = [row for cell, row in zip(data["cells"], data["series"]["risk"]) if abs(cell[3] - STORM_LON) < 0.5]
    calm_rows = [row for cell, row in zip(data["cells"], data["series"]["risk"]) if abs(cell[3] - STORM_LON) > 2]
    assert storm_rows and all(row[0] >= 3 for row in storm_rows)
    assert calm_rows and all(row[0] < 1 for row in calm_rows)


def test_upstream_failure_returns_502(monkeypatch, departure):
    monkeypatch.setattr(planner_module, "RoutePlanner", lambda: RoutePlanner(FakeProvider([], fail=True), FakeProvider([], fail=True)))
    res = APIClient().post("/api/trips/plan", body(departure), format="json")
    assert res.status_code == 502 and "temporarily unavailable" in res.json()["error"]
