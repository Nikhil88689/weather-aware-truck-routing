"""Weather heatmap over the trip corridor for hours 0–48 after departure.

The grid is regular in *Web-Mercator* space (equal steps in longitude and in
Mercator y). That lets the frontend paint one pixel per cell into a tiny canvas
and drape it on the map as an image: pixels line up exactly with the map, the GPU
interpolates between them for a smooth field, and scrubbing the hour slider only
repaints a few hundred pixels — no re-tessellation, no layout work.

Only cells within ``buffer_mi`` of any route are kept; spacing grows until the
corridor fits ``max_cells`` so that very long trips stay within API budgets.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

from .geo import LatLon, cumulative_miles, haversine_mi, inverse_mercator_y, mercator_y, resample
from .risk import Conditions, continuous_score
from .scenario import StormScenario
from .weather import Cell, OpenMeteoClient, floor_hour

HOURS = 50  # frames 0..49 from departure floored to the hour → covers departure + 48 h
DEFAULT_BUFFER_MI = 35.0
MAX_CELLS = 220  # with MAX_CHECKPOINT_CELLS, keeps plan + heatmap under the free-tier minute budget
MIN_STEP_DEG = 0.08


def corridor_grid(routes: Sequence[Sequence[LatLon]], buffer_mi: float = DEFAULT_BUFFER_MI, max_cells: int = MAX_CELLS) -> dict:
    lats = [p[0] for r in routes for p in r]
    lons = [p[1] for r in routes for p in r]
    mid_lat = (min(lats) + max(lats)) / 2
    pad_lat = buffer_mi / 69.0
    pad_lon = buffer_mi / (69.0 * max(0.2, math.cos(math.radians(mid_lat))))
    west, east = min(lons) - pad_lon, max(lons) + pad_lon
    y_south, y_north = mercator_y(min(lats) - pad_lat), mercator_y(max(lats) + pad_lat)

    # Densify the routes once; corridor membership is "within buffer of any sample".
    samples: list[LatLon] = []
    for route in routes:
        samples.extend(resample(route, cumulative_miles(route), step_mi=max(2.0, buffer_mi / 4)))

    # Start from a spacing that roughly hits the budget, then grow until it fits.
    corridor_area = sum(cumulative_miles(r)[-1] for r in routes) * 2 * buffer_mi
    step = max(MIN_STEP_DEG, math.sqrt(corridor_area / max_cells) / (69.0 * math.cos(math.radians(mid_lat))) * 0.7)
    while True:
        cells = _cells_in_corridor(samples, west, east, y_south, y_north, step, buffer_mi)
        if len(cells["cells"]) <= max_cells:
            return cells
        step *= 1.15


def _cells_in_corridor(samples, west, east, y_south, y_north, step, buffer_mi) -> dict:
    nx = max(2, math.ceil((east - west) / step))
    ny = max(2, math.ceil((y_north - y_south) / step))
    bucket_deg = max(step, buffer_mi / 50.0)
    buckets: dict[tuple[int, int], list[LatLon]] = {}
    for p in samples:
        buckets.setdefault((int(p[0] // bucket_deg), int(p[1] // bucket_deg)), []).append(p)
    reach = math.ceil(buffer_mi / 69.0 / bucket_deg) + 1

    cells = []
    for j in range(ny):  # j = 0 is the northern row (image row order)
        lat = inverse_mercator_y(y_north - (j + 0.5) * step)
        lon_reach = math.ceil(buffer_mi / (69.0 * max(0.2, math.cos(math.radians(lat)))) / bucket_deg) + 1
        for i in range(nx):
            lon = west + (i + 0.5) * step
            bi, bj = int(lat // bucket_deg), int(lon // bucket_deg)
            if _near(buckets, (lat, lon), bi, bj, reach, lon_reach, buffer_mi):
                cells.append({"i": i, "j": j, "lat": round(lat, 4), "lon": round(lon, 4)})
    return {
        "nx": nx,
        "ny": ny,
        "step_deg": step,
        "bounds": {
            "west": west,
            "east": west + nx * step,
            "north": inverse_mercator_y(y_north),
            "south": inverse_mercator_y(y_north - ny * step),
        },
        "cells": cells,
    }


def _near(buckets, point, bi, bj, reach, lon_reach, buffer_mi) -> bool:
    for di in range(-reach, reach + 1):
        for dj in range(-lon_reach, lon_reach + 1):
            for q in buckets.get((bi + di, bj + dj), ()):
                if haversine_mi(point, q) <= buffer_mi:
                    return True
    return False


def build_heatmap(
    routes: Sequence[Sequence[LatLon]],
    departure: datetime,
    load_lb: float,
    client: OpenMeteoClient | None = None,
    overlay: StormScenario | None = None,
) -> dict:
    client = client or OpenMeteoClient()
    grid = corridor_grid(routes)
    start = floor_hour(departure)
    hours = [start + timedelta(hours=h) for h in range(HOURS)]
    cell_keys: list[Cell] = [(c["lat"], c["lon"]) for c in grid["cells"]]
    values = client.hourly({cell: set(hours) for cell in cell_keys}, overlay)

    series: dict[str, list[list[float | None]]] = {"risk": [], "wind": [], "gust": [], "rain": [], "snow": []}
    for cell in cell_keys:
        rows = {name: [] for name in series}
        for hour in hours:
            v = values.get((cell, hour))
            if not v:
                for name in rows:
                    rows[name].append(None)
                continue
            wind = v.get("wind_speed_10m") or 0.0
            rain = (v.get("rain") or 0.0) + (v.get("showers") or 0.0)
            snow = v.get("snowfall") or 0.0
            rows["wind"].append(round(wind, 1))
            rows["gust"].append(round(v.get("wind_gusts_10m") or 0.0, 1))
            rows["rain"].append(round(rain, 3))
            rows["snow"].append(round(snow, 2))
            rows["risk"].append(round(continuous_score(Conditions(wind, rain, snow), load_lb), 2))
        for name in series:
            series[name].append(rows[name])

    return {
        "start": start.isoformat(),
        "hours": HOURS,
        "grid": {k: grid[k] for k in ("nx", "ny", "step_deg", "bounds")},
        "cells": [[c["i"], c["j"], c["lat"], c["lon"]] for c in grid["cells"]],
        "series": series,
    }
