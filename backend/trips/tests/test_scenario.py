from datetime import timedelta

from rest_framework.test import APIClient

from trips.services.scenario import PEAK_WIND_MPH, StormScenario, storm_for_trip

from .conftest import CHICAGO, DENVER
from .test_api import body, fakes  # noqa: F401  (fixture re-export)


def test_storm_peaks_at_centre_and_peak_time(departure):
    storm = StormScenario(40.0, -95.0, departure)
    assert storm.intensity(40.0, -95.0, departure) == 1.0
    assert storm.intensity(40.0, -95.0, departure + timedelta(hours=30)) == 0.0
    assert storm.intensity(44.0, -95.0, departure) < 0.05  # ~275 mi away


def test_overlay_only_raises_values_and_snows_when_freezing(departure):
    storm = StormScenario(40.0, -95.0, departure)
    calm = {"wind_speed_10m": 70.0, "rain": 0.0, "snowfall": 0.0, "temperature_2m": 50.0}
    out = storm.apply(40.0, -95.0, departure, calm)
    assert out["wind_speed_10m"] == 70.0  # never lowers the real forecast
    assert out["rain"] > 0.5
    frozen = storm.apply(40.0, -95.0, departure, {"wind_speed_10m": 0.0, "temperature_2m": 20.0})
    assert frozen["snowfall"] > 2.0 and frozen["wind_speed_10m"] == PEAK_WIND_MPH


def test_storm_sits_between_origin_and_destination(departure):
    storm = storm_for_trip(CHICAGO, DENVER, departure, 6 * 3600)
    assert DENVER[1] < storm.lon < CHICAGO[1]
    assert storm.peak_time == departure + timedelta(hours=6)


def test_plan_with_simulated_storm_raises_risk_and_reports_it(fakes, departure):  # noqa: F811
    calm = APIClient().post("/api/trips/plan", body(departure, load_lb=10_000), format="json").json()
    stormy = APIClient().post("/api/trips/plan", body(departure, load_lb=10_000, simulate_storm=True), format="json").json()
    assert calm["scenario"] is None and stormy["scenario"]["kind"] == "storm"
    worst = lambda plan: max(r["summary"]["avg_risk"] for r in plan["routes"])  # noqa: E731
    assert worst(stormy) > worst(calm)
    assert any("simulated storm" in n for n in stormy["notes"])
    # The heatmap accepts the same scenario so map and checkpoints agree.
    line = [[CHICAGO[1], CHICAGO[0]], [DENVER[1], DENVER[0]]]
    res = APIClient().post(
        "/api/trips/heatmap",
        {"routes": [line], "departure": departure.isoformat(), "load_lb": 10_000, "scenario": stormy["scenario"]},
        format="json",
    )
    assert res.status_code == 200 and max(max(v for v in row if v is not None) for row in res.json()["series"]["wind"]) > 40
