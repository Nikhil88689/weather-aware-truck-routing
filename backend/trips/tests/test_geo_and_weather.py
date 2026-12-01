from datetime import datetime, timedelta, timezone

import pytest

from trips.services.geo import (
    cumulative_miles,
    decode_polyline,
    haversine_mi,
    interpolate_along,
    inverse_mercator_y,
    mercator_y,
    simplify,
)
from trips.services.weather import _blend, adaptive_step, snap

from .conftest import FakeWeather


def test_decode_polyline_reference_example():
    # Example from Google's encoded polyline documentation.
    pts = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    flat = [v for p in pts for v in p]
    assert flat == pytest.approx([38.5, -120.2, 40.7, -120.95, 43.252, -126.453])


def test_haversine_known_distance():
    assert haversine_mi((41.8781, -87.6298), (39.7392, -104.9903)) == pytest.approx(920, rel=0.01)


def test_interpolate_along_midpoint():
    coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
    cum = cumulative_miles(coords)
    point, seg = interpolate_along(coords, cum, cum[-1] * 0.75)
    assert point == pytest.approx((0.0, 1.5)) and seg == 1


def test_simplify_keeps_endpoints_and_drops_collinear_points():
    line = [(0.0, i / 10) for i in range(11)]
    assert simplify(line, 0.001) == [line[0], line[-1]]


def test_mercator_roundtrip():
    for lat in (-60, 0, 25.5, 49.9):
        assert inverse_mercator_y(mercator_y(lat)) == pytest.approx(lat)


def test_snap_and_adaptive_step():
    assert snap(41.876, -87.627) == (41.9, -87.65)
    pts = [(40 + i * 0.01, -100 + i * 0.01) for i in range(1000)]
    step = adaptive_step(pts, max_cells=50)
    assert len({snap(a, b, step) for a, b in pts}) <= 50 and step > 0.05


def _hour(values):
    base = {"temperature_2m": 40, "rain": 0, "showers": 0, "snowfall": 0, "wind_speed_10m": 0, "wind_gusts_10m": 0, "weather_code": 0, "visibility": 52800}
    base.update(values)
    return base


def test_blend_interpolates_wind_and_uses_precip_bucket_containing_eta():
    a = _hour({"wind_speed_10m": 20, "rain": 0.9})  # hour ending at h0
    b = _hour({"wind_speed_10m": 40, "rain": 0.2, "showers": 0.1})  # hour h0 → h1
    s = _blend(a, b, 0.25)
    assert s.wind_mph == pytest.approx(25)
    assert s.rain_in_hr == pytest.approx(0.3)  # rain + showers from the bucket that contains the ETA
    assert s.visibility_mi == pytest.approx(10)
    on_the_hour = _blend(a, b, 0.0)
    assert on_the_hour.rain_in_hr == pytest.approx(0.9)


def test_samples_at_uses_eta_hour_and_caches():
    t0 = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
    weather = FakeWeather(lambda lat, lon, hour: {"wind_speed_10m": (hour - t0).total_seconds() / 3600 * 10})
    out = weather.samples_at([(40.0, -100.0, t0 + timedelta(minutes=30)), (40.0, -100.0, t0 + timedelta(hours=2))])
    assert out[0].wind_mph == pytest.approx(5)
    assert out[1].wind_mph == pytest.approx(20)
    calls = weather.batches
    weather.samples_at([(40.0, -100.0, t0 + timedelta(minutes=30))])
    assert weather.batches == calls  # served from cache


def test_beyond_forecast_horizon_is_none():
    weather = FakeWeather()
    out = weather.samples_at([(40.0, -100.0, datetime.now(timezone.utc) + timedelta(days=30))])
    assert out == [None]
