"""Provider-neutral route representation shared by every routing backend."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

from ..geo import LatLon, cumulative_miles


@dataclass
class ProviderRoute:
    """A drivable route with timing at every vertex.

    ``cum_seconds`` is pure driving time (no rest breaks); the HOS model layers
    breaks on top of it to produce real-world ETAs.
    """

    coords: list[LatLon]
    cum_miles: list[float]
    cum_seconds: list[float]
    provider: str
    highway_miles: dict[str, float] = field(default_factory=dict)  # e.g. {"I-80": 412.0}

    @property
    def highways(self) -> list[str]:
        """Highways ranked by miles driven on them, interstates first."""
        ranked = sorted(self.highway_miles.items(), key=lambda kv: (not kv[0].startswith("I-"), -kv[1]))
        return [name for name, _ in ranked]

    @property
    def distance_mi(self) -> float:
        return self.cum_miles[-1]

    @property
    def duration_s(self) -> float:
        return self.cum_seconds[-1]


class RoutingProvider(Protocol):
    name: str

    def routes(self, waypoints: list[LatLon], *, gross_weight_lb: float, alternatives: int) -> list[ProviderRoute]:
        """Return the primary route followed by up to ``alternatives`` alternates."""
        ...


def spread_time(coords: list[LatLon], segments: list[tuple[int, int, float]]) -> tuple[list[float], list[float]]:
    """Distribute each (start_idx, end_idx, seconds) span over its vertices by distance.

    Routing engines report time per maneuver/leg; checkpoint ETAs need time at every
    vertex, so each span's duration is spread proportionally to distance within it.
    """
    cum_mi = cumulative_miles(coords)
    cum_s = [0.0] * len(coords)
    for start, end, seconds in segments:
        span_mi = cum_mi[end] - cum_mi[start]
        base = cum_s[start]
        for i in range(start + 1, end + 1):
            frac = (cum_mi[i] - cum_mi[start]) / span_mi if span_mi > 0 else (i - start) / max(1, end - start)
            cum_s[i] = base + seconds * frac
    # Guard against gaps between spans so time never decreases.
    for i in range(1, len(cum_s)):
        cum_s[i] = max(cum_s[i], cum_s[i - 1])
    return cum_mi, cum_s


_ROAD = re.compile(r"^(I|US|SR|CA|TX|FL|NY|PA|OH|IL|GA|NC|VA|WA|OR|AZ|CO|NM|UT|NV|ID|MT|WY|ND|SD|NE|KS|OK|MO|AR|LA|MS|AL|TN|KY|IN|MI|WI|MN|IA|SC|WV|MD|DE|NJ|CT|RI|MA|VT|NH|ME)[\s-]?(\d+[A-Z]?)\b")


def highway_miles(weighted_names: Counter) -> dict[str, float]:
    """Miles per numbered highway, with names normalised ('I 20 East' → 'I-20')."""
    totals: Counter = Counter()
    for name, miles in weighted_names.items():
        match = _ROAD.match(name.strip())
        if match:
            totals[f"{match.group(1)}-{match.group(2)}"] += miles
    return dict(totals)


def stitch(parts: list[ProviderRoute]) -> ProviderRoute:
    """Join consecutive legs (each starting where the previous ended) into one route."""
    coords = list(parts[0].coords)
    cum_mi = list(parts[0].cum_miles)
    cum_s = list(parts[0].cum_seconds)
    names: Counter = Counter(parts[0].highway_miles)
    for part in parts[1:]:
        mi0, s0 = cum_mi[-1], cum_s[-1]
        coords.extend(part.coords[1:])
        cum_mi.extend(mi0 + m for m in part.cum_miles[1:])
        cum_s.extend(s0 + t for t in part.cum_seconds[1:])
        names.update(part.highway_miles)
    return ProviderRoute(coords=coords, cum_miles=cum_mi, cum_seconds=cum_s, provider=parts[0].provider, highway_miles=dict(names))
