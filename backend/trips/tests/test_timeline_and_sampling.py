from datetime import timedelta

import pytest

from trips.services.hos import Timeline
from trips.services.sampling import build_checkpoints, checkpoint_miles

from .conftest import CHICAGO, DENVER, straight_route

HOUR = 3600


def test_short_trip_has_no_stops():
    t = Timeline(7 * HOUR)
    assert t.stops == [] and t.total_elapsed_s == 7 * HOUR


def test_break_after_eight_hours():
    t = Timeline(10 * HOUR)
    assert [s.kind for s in t.stops] == ["break"]
    assert t.elapsed_at(8 * HOUR) == 8 * HOUR  # arrives at the break point before taking it
    assert t.elapsed_at(9 * HOUR) == 9.5 * HOUR
    assert t.total_elapsed_s == 10.5 * HOUR


def test_rest_after_eleven_hours_and_cycle_repeats():
    t = Timeline(25 * HOUR)
    assert [(s.kind, s.at_drive_s / HOUR) for s in t.stops] == [("break", 8), ("rest", 11), ("break", 19), ("rest", 22)]
    assert t.rest_s == 2 * 0.5 * HOUR + 2 * 10 * HOUR


def test_hos_can_be_disabled():
    t = Timeline(25 * HOUR, apply_hos=False)
    assert t.stops == [] and t.total_elapsed_s == 25 * HOUR


def test_stop_exactly_at_arrival_is_not_scheduled():
    assert Timeline(8 * HOUR).stops == []
    assert [s.kind for s in Timeline(11 * HOUR).stops] == ["break"]


@pytest.mark.parametrize("total, interval, expected", [(100, 25, [0, 25, 50, 75, 100]), (60, 25, [0, 25, 50, 60]), (50.4, 25, [0, 25, 50.4]), (8, 10, [0, 8])])
def test_checkpoint_miles(total, interval, expected):
    assert checkpoint_miles(total, interval) == pytest.approx(expected)


@pytest.mark.parametrize("interval", [10, 25, 50])
def test_checkpoints_cover_whole_route_and_etas_increase(interval, departure):
    route = straight_route(CHICAGO, DENVER, mph=60)
    cps = build_checkpoints(route, interval, departure, Timeline(route.duration_s))
    assert cps[0].covers_from_mi == 0 and cps[-1].covers_to_mi == pytest.approx(route.distance_mi)
    assert sum(c.covered_mi for c in cps) == pytest.approx(route.distance_mi)
    assert all(b.eta >= a.eta for a, b in zip(cps, cps[1:]))
    assert all(b.mile - a.mile <= interval + 1e-9 for a, b in zip(cps, cps[1:]))


def test_eta_matches_speed_and_includes_rest(departure):
    route = straight_route(CHICAGO, DENVER, mph=60)  # ~ 920 mi → 15+ h of driving
    cps = build_checkpoints(route, 50, departure, Timeline(route.duration_s))
    at_100 = next(c for c in cps if c.mile == 100)
    assert at_100.eta - departure == pytest.approx(timedelta(hours=100 / 60), abs=timedelta(seconds=1))
    at_700 = next(c for c in cps if c.mile == 700)  # 11.67 h driving → past the 30-min break and 10-h rest
    assert at_700.eta - departure == pytest.approx(timedelta(hours=700 / 60 + 10.5), abs=timedelta(seconds=1))
