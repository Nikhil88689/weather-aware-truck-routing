"""Place weather checkpoints every N miles and compute the truck's ETA at each one."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .geo import LatLon, interpolate_along, interpolate_series
from .hos import Timeline
from .providers import ProviderRoute

ALLOWED_INTERVALS_MI = (10, 25, 50)


@dataclass
class Checkpoint:
    index: int
    mile: float
    point: LatLon
    eta: datetime
    elapsed_s: float
    # The stretch of road this checkpoint's weather is taken to represent: halfway
    # to the previous checkpoint and halfway to the next one. Coverages tile the
    # whole route exactly, so "miles at risk level X" sums to the route length.
    covers_from_mi: float
    covers_to_mi: float

    @property
    def covered_mi(self) -> float:
        return self.covers_to_mi - self.covers_from_mi


def checkpoint_miles(total_mi: float, interval_mi: float) -> list[float]:
    """0, N, 2N, … plus the destination. A final stub shorter than a mile is merged into the destination."""
    miles: list[float] = []
    m = 0.0
    while m < total_mi:
        miles.append(m)
        m += interval_mi
    if miles and total_mi - miles[-1] < 1.0 and len(miles) > 1:
        miles.pop()
    miles.append(total_mi)
    return miles


def build_checkpoints(route: ProviderRoute, interval_mi: float, departure: datetime, timeline: Timeline) -> list[Checkpoint]:
    miles = checkpoint_miles(route.distance_mi, interval_mi)
    checkpoints: list[Checkpoint] = []
    for idx, mile in enumerate(miles):
        point, _ = interpolate_along(route.coords, route.cum_miles, mile)
        drive_s = interpolate_series(route.cum_miles, route.cum_seconds, mile)
        elapsed = timeline.elapsed_at(drive_s)
        lo = 0.0 if idx == 0 else (miles[idx - 1] + mile) / 2
        hi = route.distance_mi if idx == len(miles) - 1 else (mile + miles[idx + 1]) / 2
        checkpoints.append(
            Checkpoint(
                index=idx,
                mile=mile,
                point=point,
                eta=departure + timedelta(seconds=elapsed),
                elapsed_s=elapsed,
                covers_from_mi=lo,
                covers_to_mi=hi,
            )
        )
    return checkpoints
