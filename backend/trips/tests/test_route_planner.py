from trips.services.route_planner import RoutePlanner, overlap_ratio

from .conftest import CHICAGO, DENVER, FakeProvider, bent_route, straight_route


def test_identical_routes_fully_overlap():
    r = straight_route(CHICAGO, DENVER)
    assert overlap_ratio(r, r) == 1.0


def test_far_apart_routes_do_not_overlap():
    a = straight_route(CHICAGO, DENVER)
    b = bent_route(CHICAGO, DENVER, (44.0, -96.0))
    assert overlap_ratio(b, a) < 0.2


def test_tops_up_to_three_with_detours():
    primary = FakeProvider([straight_route(CHICAGO, DENVER)])
    routes = RoutePlanner(primary=primary, fallback=FakeProvider([], fail=True)).find_routes(CHICAGO, DENVER, 70_000)
    assert len(routes) == 3
    assert routes == sorted(routes, key=lambda r: r.duration_s)
    for i, a in enumerate(routes):
        for b in routes[i + 1 :]:
            assert overlap_ratio(b, a) <= 0.8


def test_duplicate_alternatives_are_dropped():
    base = straight_route(CHICAGO, DENVER)
    dup = straight_route(CHICAGO, DENVER, mph=59)
    primary = FakeProvider([base, dup])
    routes = RoutePlanner(primary=primary, fallback=FakeProvider([], fail=True)).find_routes(CHICAGO, DENVER, 70_000)
    assert sum(1 for r in routes if overlap_ratio(r, base) > 0.8) == 1


def test_falls_back_when_primary_is_down():
    fallback = FakeProvider([straight_route(CHICAGO, DENVER, provider="osrm")])
    routes = RoutePlanner(primary=FakeProvider([], fail=True), fallback=fallback).find_routes(CHICAGO, DENVER, 70_000)
    assert routes and fallback.calls


def test_results_are_cached():
    primary = FakeProvider([straight_route(CHICAGO, DENVER)])
    planner = RoutePlanner(primary=primary, fallback=FakeProvider([], fail=True))
    planner.find_routes(CHICAGO, DENVER, 70_000)
    n = len(primary.calls)
    planner.find_routes(CHICAGO, DENVER, 70_000)
    assert len(primary.calls) == n


def test_gross_weight_is_passed_to_router():
    primary = FakeProvider([straight_route(CHICAGO, DENVER)] * 1)
    RoutePlanner(primary=primary, fallback=FakeProvider([], fail=True)).find_routes(CHICAGO, DENVER, 77_000)
    assert primary.calls[0][1] == 77_000
