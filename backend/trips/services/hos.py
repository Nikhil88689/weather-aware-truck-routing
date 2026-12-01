"""Hours-of-Service aware trip timeline.

A truck cannot drive a 20-hour route in 20 hours. Checkpoint ETAs drive the
weather lookup, so on multi-day trips they must include mandatory rest, or the
weather is sampled at the wrong time. FMCSA property-carrying rules used:

* 30-minute break after 8 cumulative hours of driving;
* 10 consecutive hours off duty after 11 hours of driving.

(With driving-only duty the 14-hour window is never the binding limit:
8h + 0.5h + 3h = 11.5h on duty.) Rest stops are placed at the exact drive-time
limit; a real driver would pick the nearest truck stop.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

BREAK_AFTER_DRIVE_S = 8 * 3600
BREAK_S = 30 * 60
SHIFT_DRIVE_S = 11 * 3600
REST_S = 10 * 3600


@dataclass(frozen=True)
class Stop:
    kind: str  # "break" | "rest"
    at_drive_s: float  # cumulative driving time when the stop begins
    duration_s: float
    offset_s: float  # time elapsed since departure when the stop begins

    @property
    def label(self) -> str:
        return "30-min break" if self.kind == "break" else "10-hr rest"


class Timeline:
    """Maps cumulative *driving* seconds to elapsed seconds since departure."""

    def __init__(self, total_drive_s: float, apply_hos: bool = True):
        self.total_drive_s = total_drive_s
        self.stops: list[Stop] = self._plan_stops(total_drive_s) if apply_hos else []
        self._stop_starts = [s.at_drive_s for s in self.stops]
        self._cum_pause = []
        acc = 0.0
        for s in self.stops:
            acc += s.duration_s
            self._cum_pause.append(acc)

    @staticmethod
    def _plan_stops(total_drive_s: float) -> list[Stop]:
        stops: list[Stop] = []
        paused = 0.0
        shift_start = 0.0
        while True:
            brk = shift_start + BREAK_AFTER_DRIVE_S
            rest = shift_start + SHIFT_DRIVE_S
            if brk >= total_drive_s:
                break
            stops.append(Stop("break", brk, BREAK_S, brk + paused))
            paused += BREAK_S
            if rest >= total_drive_s:
                break
            stops.append(Stop("rest", rest, REST_S, rest + paused))
            paused += REST_S
            shift_start = rest
        return stops

    def elapsed_at(self, drive_s: float) -> float:
        """Elapsed seconds when the truck has driven ``drive_s`` (arrival before any stop at that point)."""
        count = bisect_left(self._stop_starts, drive_s)
        return drive_s + (self._cum_pause[count - 1] if count else 0.0)

    @property
    def total_elapsed_s(self) -> float:
        return self.elapsed_at(self.total_drive_s)

    @property
    def rest_s(self) -> float:
        return self.total_elapsed_s - self.total_drive_s
