"""Weather risk classification — a direct, test-covered encoding of the spec.

Condition   Low          Moderate    High        Severe      No Travel
Wind        <25 mph      25–34       35–44       45–54       ≥55 mph
Rain        <0.10 in/hr  0.10–0.25   0.25–0.50   0.50–1.00   >1.00
Snow        <0.5 in/hr   0.5–1.0     1.0–2.0     2.0–3.0     >3.0

Load rules
  * ≥55 mph               → No Travel for any load
  * 45–54 mph + >30,000 lb → No Travel
  * 35–44 mph + >40,000 lb → Severe

Boundary convention: forecasts are continuous, so each band's lower bound is
inclusive (34.9 mph is Moderate, 35.0 mph is High; 0.25 in/hr of rain is High).
The No Travel bound follows the table literally: inclusive for wind (≥55) and
exclusive for rain/snow (>1.00, >3.0).

This module is pure (no I/O) so it can be tested exhaustively.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return _LABELS[self]

    @property
    def key(self) -> str:
        return self.name.lower()


_LABELS = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}


@dataclass(frozen=True)
class Bands:
    """Lower bounds of Moderate, High and Severe, plus the No Travel bound."""

    condition: str
    unit: str
    moderate: float
    high: float
    severe: float
    no_travel: float
    no_travel_inclusive: bool

    def classify(self, value: float) -> RiskLevel:
        if value > self.no_travel or (self.no_travel_inclusive and value >= self.no_travel):
            return RiskLevel.NO_TRAVEL
        if value >= self.severe:
            return RiskLevel.SEVERE
        if value >= self.high:
            return RiskLevel.HIGH
        if value >= self.moderate:
            return RiskLevel.MODERATE
        return RiskLevel.LOW

    def score(self, value: float) -> float:
        """Continuous 0–4 score that agrees with :meth:`classify` at every band edge.

        Used for smooth heatmap shading; ``floor(score)`` equals the discrete level.
        """
        stops = (0.0, self.moderate, self.high, self.severe, self.no_travel)
        if value <= 0:
            return 0.0
        if self.classify(value) is RiskLevel.NO_TRAVEL:
            return 4.0
        for index in range(1, len(stops)):
            lower, upper = stops[index - 1], stops[index]
            if value < upper:
                return min((index - 1) + (value - lower) / (upper - lower), 3.999)
        return 3.999  # exactly on an exclusive No Travel bound (e.g. 1.00 in/hr rain)

    def as_dict(self) -> dict:
        return {
            "condition": self.condition,
            "unit": self.unit,
            "moderate": self.moderate,
            "high": self.high,
            "severe": self.severe,
            "no_travel": self.no_travel,
            "no_travel_inclusive": self.no_travel_inclusive,
        }


WIND = Bands("wind", "mph", 25, 35, 45, 55, no_travel_inclusive=True)
RAIN = Bands("rain", "in/hr", 0.10, 0.25, 0.50, 1.00, no_travel_inclusive=False)
SNOW = Bands("snow", "in/hr", 0.5, 1.0, 2.0, 3.0, no_travel_inclusive=False)

# Load rules: (wind lower bound, wind upper bound exclusive, load strictly above, resulting level)
LOAD_RULES: tuple[tuple[float, float, float, RiskLevel], ...] = (
    (45, 55, 30_000, RiskLevel.NO_TRAVEL),
    (35, 45, 40_000, RiskLevel.SEVERE),
)


@dataclass(frozen=True)
class Conditions:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass
class RiskAssessment:
    level: RiskLevel
    wind_level: RiskLevel
    rain_level: RiskLevel
    snow_level: RiskLevel
    load_adjusted: bool = False
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "level": self.level.key,
            "label": self.level.label,
            "score": int(self.level),
            "by_condition": {
                "wind": self.wind_level.key,
                "rain": self.rain_level.key,
                "snow": self.snow_level.key,
            },
            "load_adjusted": self.load_adjusted,
            "reasons": self.reasons,
        }


def wind_level_for_load(wind_mph: float, load_lb: float) -> tuple[RiskLevel, bool]:
    """Return the wind risk after applying the load rules, and whether a load rule fired."""
    base = WIND.classify(wind_mph)
    for lower, upper, heavier_than, level in LOAD_RULES:
        if lower <= wind_mph < upper and load_lb > heavier_than and level > base:
            return level, True
    return base, False


def assess(conditions: Conditions, load_lb: float) -> RiskAssessment:
    """Classify one checkpoint. The overall level is the worst of wind, rain and snow."""
    wind_level, load_adjusted = wind_level_for_load(conditions.wind_mph, load_lb)
    rain_level = RAIN.classify(conditions.rain_in_hr)
    snow_level = SNOW.classify(conditions.snow_in_hr)
    overall = max(wind_level, rain_level, snow_level)

    reasons: list[str] = []
    if wind_level > RiskLevel.LOW:
        text = f"Wind {conditions.wind_mph:.0f} mph → {wind_level.label}"
        if load_adjusted:
            text += f" (raised from {WIND.classify(conditions.wind_mph).label} for {load_lb:,.0f} lb load)"
        reasons.append(text)
    if rain_level > RiskLevel.LOW:
        reasons.append(f"Rain {conditions.rain_in_hr:.2f} in/hr → {rain_level.label}")
    if snow_level > RiskLevel.LOW:
        reasons.append(f"Snow {conditions.snow_in_hr:.2f} in/hr → {snow_level.label}")

    return RiskAssessment(
        level=overall,
        wind_level=wind_level,
        rain_level=rain_level,
        snow_level=snow_level,
        load_adjusted=load_adjusted,
        reasons=reasons,
    )


def continuous_score(conditions: Conditions, load_lb: float) -> float:
    """Smooth 0–4 score (worst condition, load rules applied) for heatmap rendering."""
    wind_score = WIND.score(conditions.wind_mph)
    wind_level, adjusted = wind_level_for_load(conditions.wind_mph, load_lb)
    if adjusted:
        wind_score = max(wind_score, float(wind_level))
    return max(wind_score, RAIN.score(conditions.rain_in_hr), SNOW.score(conditions.snow_in_hr))


def rules_as_dict() -> dict:
    """Serialisable description of the rules — the frontend legend renders from this."""
    return {
        "levels": [{"key": level.key, "label": level.label, "score": int(level)} for level in RiskLevel],
        "bands": {bands.condition: bands.as_dict() for bands in (WIND, RAIN, SNOW)},
        "load_rules": [
            {
                "wind_min_mph": lower,
                "wind_max_mph_exclusive": upper,
                "load_over_lb": heavier_than,
                "level": level.key,
            }
            for lower, upper, heavier_than, level in LOAD_RULES
        ],
    }
