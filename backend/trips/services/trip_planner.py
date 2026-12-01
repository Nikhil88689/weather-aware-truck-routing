"""End-to-end trip planning: routes → ETAs → weather → risk → recommendation."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

from .geo import LatLon, interpolate_along, interpolate_series, simplify_indices
from .hos import Timeline
from .providers import ProviderRoute
from .recommendation import RouteScore, explain, rank
from .risk import Conditions, RiskAssessment, RiskLevel, assess
from .route_planner import RoutePlanner
from .scenario import storm_for_trip
from .sampling import Checkpoint, build_checkpoints
from .weather import OpenMeteoClient, WeatherSample

TRACTOR_TRAILER_TARE_LB = 35_000  # typical empty tractor + 53' dry van; gross = tare + load
SIMPLIFY_TOLERANCE_DEG = 0.0004  # ~40 m: invisible at route-overview zooms, ~5x smaller payload
ROUTE_IDS = ("A", "B", "C")


@dataclass(frozen=True)
class TripRequest:
    origin: LatLon
    destination: LatLon
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int
    apply_hos: bool = True
    simulate_storm: bool = False
    origin_name: str = ""
    destination_name: str = ""


class TripPlanner:
    def __init__(self, route_planner: RoutePlanner | None = None, weather: OpenMeteoClient | None = None):
        self.route_planner = route_planner or RoutePlanner()
        self.weather = weather or OpenMeteoClient()

    def plan(self, req: TripRequest) -> dict:
        provider_routes = self.route_planner.find_routes(req.origin, req.destination, TRACTOR_TRAILER_TARE_LB + req.load_lb)

        timelines = [Timeline(r.duration_s, apply_hos=req.apply_hos) for r in provider_routes]
        checkpoints = [build_checkpoints(r, req.interval_mi, req.departure, t) for r, t in zip(provider_routes, timelines)]

        storm = None
        if req.simulate_storm:
            fastest, timeline = min(zip(provider_routes, timelines), key=lambda rt: rt[1].total_elapsed_s)
            to_mid = interpolate_series(fastest.cum_miles, fastest.cum_seconds, fastest.distance_mi * 0.45)
            storm = storm_for_trip(req.origin, req.destination, req.departure, timeline.elapsed_at(to_mid))

        # One batched weather lookup for every checkpoint on every route.
        flat = [cp for cps in checkpoints for cp in cps]
        samples = self.weather.samples_at([(cp.point[0], cp.point[1], cp.eta) for cp in flat], overlay=storm)
        sample_iter = iter(samples)

        labels = route_labels(provider_routes)
        routes_out, scores = [], []
        for route_id, route, timeline, cps, label in zip(ROUTE_IDS, provider_routes, timelines, checkpoints, labels):
            route_samples = [next(sample_iter) for _ in cps]
            assessments = [assess(Conditions(s.wind_mph, s.rain_in_hr, s.snow_in_hr), req.load_lb) if s else None for s in route_samples]
            score = _score(route_id, route, timeline, cps, assessments)
            scores.append(score)
            routes_out.append(_serialize_route(route_id, label, route, timeline, cps, route_samples, assessments, score, req))

        ranked = rank(scores)
        recommendation = explain(ranked)
        for position, score in enumerate(ranked, start=1):
            next(r for r in routes_out if r["id"] == score.route_id)["summary"]["rank"] = position

        notes = []
        if storm:
            notes.append("Stress test: a simulated storm is blended into the live forecast. Turn it off for real-world planning.")
        if any(r.provider != "valhalla" for r in provider_routes):
            notes.append("Some routes came from the OSRM fallback (car network with truck speed caps); truck-specific restrictions were not applied to them.")
        grid_mi = self.weather.last_grid_step_deg * 69
        if grid_mi > 5:
            notes.append(f"Long trip: forecasts were taken from a ~{grid_mi:.0f}-mile weather grid to stay within the weather provider's rate limits (each checkpoint still uses its own ETA).")
        if any(s is None for s in samples):
            notes.append("Part of the trip is beyond the forecast horizon; those miles are shown as 'No data' and excluded from risk averages.")

        return {
            "request": {
                "origin": {"lat": req.origin[0], "lon": req.origin[1], "name": req.origin_name},
                "destination": {"lat": req.destination[0], "lon": req.destination[1], "name": req.destination_name},
                "departure": req.departure.isoformat(),
                "load_lb": req.load_lb,
                "interval_mi": req.interval_mi,
                "apply_hos": req.apply_hos,
                "simulate_storm": req.simulate_storm,
            },
            "scenario": storm.as_dict() if storm else None,
            "recommendation": recommendation,
            "routes": routes_out,
            "notes": notes,
        }


# ---------------------------------------------------------------------------
SIGNIFICANT_HIGHWAY_MI = 25.0


def route_labels(routes: list[ProviderRoute]) -> list[str]:
    """'via I-80 · I-88': the main highway plus, when possible, one no other option uses."""
    labels = []
    for i, route in enumerate(routes):
        ranked = [h for h in route.highways if route.highway_miles[h] >= SIGNIFICANT_HIGHWAY_MI]
        if not ranked:
            labels.append("")
            continue
        others = [o for j, o in enumerate(routes) if j != i]
        unique = sorted(
            (h for h in ranked if all(o.highway_miles.get(h, 0.0) < SIGNIFICANT_HIGHWAY_MI for o in others)),
            key=lambda h: -route.highway_miles[h],
        )
        parts = [ranked[0]]
        if unique and unique[0] != ranked[0]:
            parts.append(unique[0])
        elif len(ranked) > 1:
            parts.append(ranked[1])
        labels.append("via " + " · ".join(parts))
    return labels


def _score(route_id: str, route: ProviderRoute, timeline: Timeline, cps: list[Checkpoint], assessments: list[RiskAssessment | None]) -> RouteScore:
    score = RouteScore(route_id=route_id, name=f"Route {route_id}", duration_s=timeline.total_elapsed_s, distance_mi=route.distance_mi)
    for cp, a in zip(cps, assessments):
        if a is None:
            score.unknown_mi += cp.covered_mi
        else:
            score.miles_by_level[a.level] = score.miles_by_level.get(a.level, 0.0) + cp.covered_mi
    return score


def _serialize_route(route_id, label: str, route: ProviderRoute, timeline: Timeline, cps, samples, assessments, score: RouteScore, req: TripRequest) -> dict:
    keep = simplify_indices(route.coords, SIMPLIFY_TOLERANCE_DEG)
    kept_coords = [route.coords[i] for i in keep]
    kept_miles = [route.cum_miles[i] for i in keep]

    stops = []
    for stop in timeline.stops:
        mile = interpolate_series(route.cum_seconds, route.cum_miles, stop.at_drive_s)
        point, _ = interpolate_along(route.coords, route.cum_miles, mile)
        stops.append(
            {
                "kind": stop.kind,
                "label": stop.label,
                "mile": round(mile, 1),
                "lat": round(point[0], 5),
                "lon": round(point[1], 5),
                "start": (req.departure + timedelta(seconds=stop.offset_s)).isoformat(),
                "end": (req.departure + timedelta(seconds=stop.offset_s + stop.duration_s)).isoformat(),
                "duration_s": stop.duration_s,
                "_offset": stop.offset_s,
            }
        )

    # Path with elapsed seconds per vertex; stops appear as two vertices (arrive, depart)
    # so the frontend can place the truck at any time with one binary search.
    path = [[round(lon, 5), round(lat, 5), round(timeline.elapsed_at(route.cum_seconds[i]))] for i, (lat, lon) in zip(keep, kept_coords)]
    for s in stops:
        at = s.pop("_offset")
        insert_at = bisect_right([p[2] for p in path], at)
        path[insert_at:insert_at] = [[s["lon"], s["lat"], round(at)], [s["lon"], s["lat"], round(at + s["duration_s"])]]

    checkpoints_out = []
    for cp, sample, a in zip(cps, samples, assessments):
        checkpoints_out.append(
            {
                "index": cp.index,
                "mile": round(cp.mile, 1),
                "lat": round(cp.point[0], 5),
                "lon": round(cp.point[1], 5),
                "eta": cp.eta.isoformat(),
                "elapsed_s": round(cp.elapsed_s),
                "covers": [round(cp.covers_from_mi, 1), round(cp.covers_to_mi, 1)],
                "weather": sample.as_dict() if sample else None,
                "risk": a.as_dict() if a else None,
            }
        )

    levels = {lvl.key: round(score.miles_by_level.get(lvl, 0.0), 1) for lvl in RiskLevel}
    return {
        "id": route_id,
        "name": f"Route {route_id}",
        "via": label,
        "provider": route.provider,
        "distance_mi": round(route.distance_mi, 1),
        "drive_s": round(timeline.total_drive_s),
        "rest_s": round(timeline.rest_s),
        "total_s": round(timeline.total_elapsed_s),
        "departure": req.departure.isoformat(),
        "arrival": (req.departure + timedelta(seconds=timeline.total_elapsed_s)).isoformat(),
        "path": path,
        "risk_segments": _risk_segments(kept_coords, kept_miles, cps, assessments),
        "checkpoints": checkpoints_out,
        "stops": stops,
        "summary": {
            "miles_by_level": levels,
            "unknown_mi": round(score.unknown_mi, 1),
            "no_travel_mi": round(score.no_travel_mi, 1),
            "severe_mi": round(score.severe_mi, 1),
            "high_mi": round(score.high_mi, 1),
            "avg_risk": round(score.avg_risk, 3),
            "max_level": score.max_level.key,
            "checkpoint_count": len(cps),
            "rank": None,
        },
    }


def _risk_segments(coords: list[LatLon], miles: list[float], cps: list[Checkpoint], assessments) -> list[dict]:
    """Route pieces coloured by risk; consecutive checkpoints at the same level are merged."""
    runs: list[list] = []  # [level_key, from_mi, to_mi]
    for cp, a in zip(cps, assessments):
        key = a.level.key if a else "unknown"
        if runs and runs[-1][0] == key:
            runs[-1][2] = cp.covers_to_mi
        else:
            runs.append([key, cp.covers_from_mi, cp.covers_to_mi])

    segments = []
    for key, lo, hi in runs:
        start, _ = interpolate_along(coords, miles, lo)
        end, _ = interpolate_along(coords, miles, hi)
        inner = coords[bisect_right(miles, lo) : bisect_left(miles, hi)]
        line = [start, *inner, end]
        segments.append(
            {"level": key, "from_mi": round(lo, 1), "to_mi": round(hi, 1), "coords": [[round(p[1], 5), round(p[0], 5)] for p in line]}
        )
    return segments
