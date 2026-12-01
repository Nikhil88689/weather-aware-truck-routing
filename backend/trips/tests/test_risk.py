import math

import pytest

from trips.services.risk import RAIN, SNOW, WIND, Conditions, RiskLevel, assess, continuous_score, wind_level_for_load

L, M, H, S, N = RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.SEVERE, RiskLevel.NO_TRAVEL


@pytest.mark.parametrize(
    "mph, level",
    [(0, L), (24.9, L), (25, M), (34, M), (34.9, M), (35, H), (44.9, H), (45, S), (54.9, S), (55, N), (80, N)],
)
def test_wind_bands(mph, level):
    assert WIND.classify(mph) is level


@pytest.mark.parametrize(
    "inches, level",
    [(0, L), (0.099, L), (0.10, M), (0.24, M), (0.25, H), (0.49, H), (0.50, S), (1.00, S), (1.001, N), (2.5, N)],
)
def test_rain_bands(inches, level):
    assert RAIN.classify(inches) is level


@pytest.mark.parametrize(
    "inches, level",
    [(0, L), (0.49, L), (0.5, M), (0.99, M), (1.0, H), (1.99, H), (2.0, S), (3.0, S), (3.01, N)],
)
def test_snow_bands(inches, level):
    assert SNOW.classify(inches) is level


@pytest.mark.parametrize(
    "mph, load, level, adjusted",
    [
        (55, 0, N, False),  # ≥55 mph is No Travel for any load
        (60, 80_000, N, False),
        (45, 30_000, S, False),  # exactly 30,000 lb is not "> 30,000"
        (45, 30_001, N, True),  # 45–54 mph + >30,000 lb → No Travel
        (54.9, 45_000, N, True),
        (44.9, 30_001, H, False),  # below 45 mph the No Travel load rule does not apply
        (35, 40_000, H, False),  # exactly 40,000 lb is not "> 40,000"
        (35, 40_001, S, True),  # 35–44 mph + >40,000 lb → Severe
        (44.9, 75_000, S, True),
        (34.9, 75_000, M, False),
    ],
)
def test_load_rules(mph, load, level, adjusted):
    assert wind_level_for_load(mph, load) == (level, adjusted)


def test_overall_level_is_worst_condition():
    result = assess(Conditions(wind_mph=26, rain_in_hr=0.3, snow_in_hr=0.0), load_lb=10_000)
    assert result.level is H
    assert (result.wind_level, result.rain_level, result.snow_level) == (M, H, L)
    assert len(result.reasons) == 2


def test_load_adjustment_is_explained():
    result = assess(Conditions(wind_mph=38, rain_in_hr=0, snow_in_hr=0), load_lb=42_000)
    assert result.level is S and result.load_adjusted
    assert "raised from High" in result.reasons[0]


def test_calm_weather_has_no_reasons():
    result = assess(Conditions(5, 0, 0), 20_000)
    assert result.level is L and result.reasons == []


@pytest.mark.parametrize("bands", [WIND, RAIN, SNOW])
def test_continuous_score_agrees_with_discrete_level(bands):
    top = bands.no_travel * 1.5
    for k in range(0, 3001):
        value = top * k / 3000
        assert math.floor(bands.score(value)) == int(bands.classify(value)), value


def test_continuous_score_applies_load_rules():
    assert continuous_score(Conditions(38, 0, 0), 20_000) < 3
    assert continuous_score(Conditions(38, 0, 0), 42_000) >= 3
    assert continuous_score(Conditions(46, 0, 0), 35_000) == 4
