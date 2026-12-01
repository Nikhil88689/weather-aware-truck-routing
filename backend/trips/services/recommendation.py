"""Route scoring and recommendation.

Spec preference order:
  1. fewest Severe miles  2. fewest High miles  3. lowest average risk  4. shortest travel time

No Travel is stricter than Severe (the truck must not be there at all), so No Travel
miles are compared before Severe miles. Each criterion is compared with a small
tolerance so that, e.g., 0.2 mi of difference never outweighs an hour of driving.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .risk import RiskLevel

MILES_TOLERANCE = 0.5
AVG_RISK_TOLERANCE = 0.01


@dataclass
class RouteScore:
    route_id: str
    name: str
    duration_s: float
    distance_mi: float
    miles_by_level: dict[RiskLevel, float] = field(default_factory=dict)
    unknown_mi: float = 0.0  # miles whose ETA is beyond the forecast horizon

    @property
    def no_travel_mi(self) -> float:
        return self.miles_by_level.get(RiskLevel.NO_TRAVEL, 0.0)

    @property
    def severe_mi(self) -> float:
        return self.miles_by_level.get(RiskLevel.SEVERE, 0.0)

    @property
    def high_mi(self) -> float:
        return self.miles_by_level.get(RiskLevel.HIGH, 0.0)

    @property
    def avg_risk(self) -> float:
        """Distance-weighted mean risk level (0 = Low … 4 = No Travel) over forecast miles."""
        known = sum(self.miles_by_level.values())
        if known <= 0:
            return 0.0
        return sum(int(level) * miles for level, miles in self.miles_by_level.items()) / known

    @property
    def max_level(self) -> RiskLevel:
        present = [lvl for lvl, miles in self.miles_by_level.items() if miles > 0]
        return max(present) if present else RiskLevel.LOW


# (label, value getter, tolerance, formatter)
CRITERIA = (
    ("No Travel miles", lambda s: s.no_travel_mi, MILES_TOLERANCE, lambda v: f"{v:,.0f} mi"),
    ("Severe miles", lambda s: s.severe_mi, MILES_TOLERANCE, lambda v: f"{v:,.0f} mi"),
    ("High miles", lambda s: s.high_mi, MILES_TOLERANCE, lambda v: f"{v:,.0f} mi"),
    ("average risk", lambda s: s.avg_risk, AVG_RISK_TOLERANCE, lambda v: f"{v:.2f}"),
    ("travel time", lambda s: s.duration_s, 60.0, lambda v: format_duration(v)),
)


def compare(a: RouteScore, b: RouteScore) -> tuple[int, int]:
    """(-1 if a is better, 1 if b is better, 0 tie), and the index of the deciding criterion."""
    for index, (_, getter, tolerance, _) in enumerate(CRITERIA):
        va, vb = getter(a), getter(b)
        if abs(va - vb) > tolerance:
            return (-1 if va < vb else 1), index
    return 0, len(CRITERIA) - 1


def rank(scores: list[RouteScore]) -> list[RouteScore]:
    """Stable ranking: insertion sort with the tolerant comparator (n = 3)."""
    ranked: list[RouteScore] = []
    for score in scores:
        pos = len(ranked)
        for i, other in enumerate(ranked):
            if compare(score, other)[0] < 0:
                pos = i
                break
        ranked.insert(pos, score)
    return ranked


def explain(ranked: list[RouteScore]) -> dict:
    """Human-readable justification of the winner versus each alternative."""
    best = ranked[0]
    fastest = min(ranked, key=lambda s: s.duration_s)
    comparisons = []
    for other in ranked[1:]:
        outcome, index = compare(best, other)
        label, getter, _, fmt = CRITERIA[index]
        if outcome == 0:
            text = f"Ties with {other.name} on every criterion."
        elif index == len(CRITERIA) - 1:
            text = f"Same weather exposure as {other.name}, but {format_duration(other.duration_s - best.duration_s)} faster."
        else:
            text = f"{label.capitalize()}: {fmt(getter(best))} vs {fmt(getter(other))} on {other.name}."
        comparisons.append({"route_id": other.route_id, "criterion": label, "text": text})

    if best.no_travel_mi > MILES_TOLERANCE:
        headline = f"Every option crosses No Travel conditions — {best.name} has the least exposure. Consider delaying departure."
        verdict = "no_travel"
    elif best.severe_mi > MILES_TOLERANCE:
        headline = f"{best.name} minimises Severe-weather miles, but caution is required."
        verdict = "caution"
    elif best.route_id == fastest.route_id:
        headline = f"{best.name} is both the safest and the fastest option."
        verdict = "clear"
    else:
        extra = format_duration(best.duration_s - fastest.duration_s)
        headline = f"{best.name} trades {extra} of extra travel time for lower weather risk than {fastest.name}."
        verdict = "tradeoff"
    return {"route_id": best.route_id, "verdict": verdict, "headline": headline, "comparisons": comparisons}


def format_duration(seconds: float) -> str:
    minutes = int(round(abs(seconds) / 60))
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    return f"{hours} h" if hours else f"{mins} min"
