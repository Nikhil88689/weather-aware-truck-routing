"""Small, dependency-free geometry helpers. Coordinates are (lat, lon) tuples in degrees."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_mi(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def decode_polyline(encoded: str, precision: int = 5) -> list[LatLon]:
    """Decode a Google-style encoded polyline (Valhalla uses precision 6)."""
    coords: list[LatLon] = []
    index = lat = lon = 0
    factor = 10**precision
    length = len(encoded)
    while index < length:
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        coords.append((lat / factor, lon / factor))
    return coords


def cumulative_miles(coords: Sequence[LatLon]) -> list[float]:
    total = 0.0
    out = [0.0]
    for i in range(1, len(coords)):
        total += haversine_mi(coords[i - 1], coords[i])
        out.append(total)
    return out


def interpolate_along(coords: Sequence[LatLon], cum: Sequence[float], target_mi: float) -> tuple[LatLon, int]:
    """Point at ``target_mi`` along the line, and the index of the segment it lies on."""
    if target_mi <= 0:
        return coords[0], 0
    if target_mi >= cum[-1]:
        return coords[-1], len(coords) - 2
    i = bisect_right(cum, target_mi) - 1
    seg = cum[i + 1] - cum[i]
    t = 0.0 if seg == 0 else (target_mi - cum[i]) / seg
    a, b = coords[i], coords[i + 1]
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), i


def interpolate_series(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Piecewise-linear lookup of y at x (xs ascending)."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x) - 1
    span = xs[i + 1] - xs[i]
    t = 0.0 if span == 0 else (x - xs[i]) / span
    return ys[i] + (ys[i + 1] - ys[i]) * t


def bearing_deg(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def destination_point(origin: LatLon, bearing: float, distance_mi: float) -> LatLon:
    lat1, lon1 = math.radians(origin[0]), math.radians(origin[1])
    brg = math.radians(bearing)
    d = distance_mi / EARTH_RADIUS_MI
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(brg))
    lon2 = lon1 + math.atan2(math.sin(brg) * math.sin(d) * math.cos(lat1), math.cos(d) - math.sin(lat1) * math.sin(lat2))
    return math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180


def simplify(coords: Sequence[LatLon], tolerance_deg: float) -> list[LatLon]:
    """Iterative Douglas–Peucker; keeps payloads small without visibly changing the line."""
    return [coords[i] for i in simplify_indices(coords, tolerance_deg)]


def simplify_indices(coords: Sequence[LatLon], tolerance_deg: float) -> list[int]:
    """Indices of the vertices Douglas–Peucker keeps (so callers can keep per-vertex data)."""
    n = len(coords)
    if n < 3:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol_sq = tolerance_deg * tolerance_deg
    while stack:
        start, end = stack.pop()
        ax, ay = coords[start][1], coords[start][0]
        bx, by = coords[end][1], coords[end][0]
        dx, dy = bx - ax, by - ay
        seg_sq = dx * dx + dy * dy
        max_d, index = -1.0, -1
        for i in range(start + 1, end):
            px, py = coords[i][1], coords[i][0]
            if seg_sq == 0:
                d = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_sq))
                d = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d > max_d:
                max_d, index = d, i
        if max_d > tol_sq and index > 0:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [i for i, k in enumerate(keep) if k]


def resample(coords: Sequence[LatLon], cum: Sequence[float], step_mi: float) -> list[LatLon]:
    """Evenly spaced points every ``step_mi`` along the line (always includes both ends)."""
    total = cum[-1]
    if total == 0:
        return [coords[0]]
    count = max(1, math.ceil(total / step_mi))
    return [interpolate_along(coords, cum, total * k / count)[0] for k in range(count + 1)]


def mercator_y(lat: float) -> float:
    """Web-Mercator y expressed in 'degrees', so a step in y equals a step in longitude on screen."""
    lat = max(-85.0, min(85.0, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def inverse_mercator_y(y: float) -> float:
    return math.degrees(2 * math.atan(math.exp(math.radians(y))) - math.pi / 2)
