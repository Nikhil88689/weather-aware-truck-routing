"""Hourly forecasts from Open-Meteo, sampled at the moment the truck is at each point.

Efficiency:
* points are snapped to a small grid and de-duplicated across routes;
* every (grid cell, UTC hour) value is cached, so re-planning or changing the
  sampling interval re-uses forecasts already downloaded;
* uncached cells are fetched in multi-location batches whose time window is kept
  narrow by grouping cells with similar ETAs, and batches run concurrently.

Time semantics (Open-Meteo hourly data):
* wind is instantaneous at the hour mark → linearly interpolated between hours;
* rain/showers/snowfall are totals for the *preceding* hour → the rate at time t
  is the bucket that contains t, i.e. the value labelled ceil(t).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .http import UpstreamError, get_json
from .scenario import StormScenario

log = logging.getLogger(__name__)

HOURLY_VARS = (
    "temperature_2m",
    "rain",
    "showers",
    "snowfall",
    "wind_speed_10m",
    "wind_gusts_10m",
    "weather_code",
    "visibility",
)
BATCH_SIZE = 50
MAX_WORKERS = 4
FORECAST_HORIZON = timedelta(days=15)
BASE_SNAP_DEG = 0.05  # ~3.5 mi, about the resolution of the HRRR/GFS blend Open-Meteo serves
# Open-Meteo's free tier allows ~600 locations/minute. A plan plus its heatmap must fit,
# so checkpoints get this many cells and the grid coarsens on very long, finely-sampled trips.
MAX_CHECKPOINT_CELLS = 350

Cell = tuple[float, float]


def snap(lat: float, lon: float, step: float = BASE_SNAP_DEG) -> Cell:
    """Snap to a regular grid so nearby points (and overlapping routes) share one forecast."""
    return round(round(lat / step) * step, 4), round(round(lon / step) * step, 4)


def adaptive_step(points: Sequence[tuple[float, float]], max_cells: int) -> float:
    """Smallest grid step (from BASE_SNAP_DEG up) that keeps the unique cell count within budget."""
    step = BASE_SNAP_DEG
    while len({snap(lat, lon, step) for lat, lon in points}) > max_cells and step < 1.0:
        step = round(step * 1.25, 4)
    return step


def floor_hour(t: datetime) -> datetime:
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _hour_key(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:00")


def _cache_key(cell: Cell, hour: datetime) -> str:
    return f"wx:{cell[0]:.4f}:{cell[1]:.4f}:{_hour_key(hour)}"


@dataclass
class WeatherSample:
    temperature_f: float | None
    wind_mph: float
    gust_mph: float | None
    rain_in_hr: float  # rain + convective showers
    snow_in_hr: float
    weather_code: int | None
    visibility_mi: float | None

    @property
    def description(self) -> str:
        return describe_weather_code(self.weather_code)

    def as_dict(self) -> dict:
        return {
            "temperature_f": _r(self.temperature_f, 0),
            "wind_mph": _r(self.wind_mph, 1),
            "gust_mph": _r(self.gust_mph, 1),
            "rain_in_hr": _r(self.rain_in_hr, 3),
            "snow_in_hr": _r(self.snow_in_hr, 2),
            "weather_code": self.weather_code,
            "visibility_mi": _r(self.visibility_mi, 1),
            "description": self.description,
        }


def _r(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


class OpenMeteoClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.base_url = base_url or settings.OPEN_METEO_URL
        self.api_key = api_key if api_key is not None else settings.OPEN_METEO_API_KEY
        self.last_grid_step_deg = BASE_SNAP_DEG

    # ------------------------------------------------------------------ public
    def samples_at(
        self,
        points: Sequence[tuple[float, float, datetime]],
        max_cells: int = MAX_CHECKPOINT_CELLS,
        overlay: StormScenario | None = None,
    ) -> list[WeatherSample | None]:
        """Weather at each (lat, lon, time). ``None`` where no forecast exists (beyond horizon)."""
        now = datetime.now(timezone.utc)
        step = adaptive_step([(lat, lon) for lat, lon, _ in points], max_cells)
        self.last_grid_step_deg = step
        needs: dict[Cell, set[datetime]] = defaultdict(set)
        plans: list[tuple[Cell, datetime, datetime, float] | None] = []
        for lat, lon, when in points:
            if when > now + FORECAST_HORIZON:
                plans.append(None)
                continue
            cell = snap(lat, lon, step)
            h0 = floor_hour(when)
            h1 = h0 + timedelta(hours=1)
            frac = (when - h0).total_seconds() / 3600
            needs[cell].update((h0, h1))
            plans.append((cell, h0, h1, frac))

        values = self.hourly(needs, overlay)
        out: list[WeatherSample | None] = []
        for plan in plans:
            if plan is None:
                out.append(None)
                continue
            cell, h0, h1, frac = plan
            a, b = values.get((cell, h0)), values.get((cell, h1))
            out.append(_blend(a, b, frac) if a and b else None)
        return out

    def hourly(self, needs: dict[Cell, set[datetime]], overlay: StormScenario | None = None) -> dict[tuple[Cell, datetime], dict]:
        """Hourly values for every requested (cell, hour), from cache or Open-Meteo.

        ``overlay`` (the optional simulated storm) is applied after caching, so the cache
        only ever holds real forecasts.
        """
        wanted = {(cell, hour): _cache_key(cell, hour) for cell, hours in needs.items() for hour in hours}
        hits = cache.get_many(list(wanted.values()))
        result = {pair: hits[key] for pair, key in wanted.items() if key in hits}

        missing: dict[Cell, list[datetime]] = defaultdict(list)
        for (cell, hour), key in wanted.items():
            if key not in hits:
                missing[cell].append(hour)
        if missing:
            fetched = self._fetch(missing)
            result.update({pair: vals for pair, vals in fetched.items() if pair in wanted})
        if overlay:
            result = {(cell, hour): overlay.apply(cell[0], cell[1], hour, vals) for (cell, hour), vals in result.items()}
        return result

    # ----------------------------------------------------------------- fetching
    def _fetch(self, missing: dict[Cell, list[datetime]]) -> dict[tuple[Cell, datetime], dict]:
        # Group cells with similar times so each request asks for a short window.
        ordered = sorted(missing.items(), key=lambda kv: min(kv[1]))
        batches = [ordered[i : i + BATCH_SIZE] for i in range(0, len(ordered), BATCH_SIZE)]
        results: dict[tuple[Cell, datetime], dict] = {}
        errors: list[UpstreamError] = []

        def run(batch):
            try:
                return self._fetch_batch(batch)
            except UpstreamError as exc:
                errors.append(exc)
                return {}

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for part in pool.map(run, batches):
                results.update(part)
        if errors and not results:
            raise errors[0]
        if errors:
            log.warning("%d of %d weather batches failed: %s", len(errors), len(batches), errors[0])
        cache.set_many({_cache_key(cell, hour): vals for (cell, hour), vals in results.items()}, settings.WEATHER_CACHE_SECONDS)
        return results

    def _fetch_batch(self, batch: list[tuple[Cell, list[datetime]]]) -> dict[tuple[Cell, datetime], dict]:
        start = min(min(hours) for _, hours in batch)
        end = max(max(hours) for _, hours in batch)
        params = {
            "latitude": ",".join(f"{cell[0]:.4f}" for cell, _ in batch),
            "longitude": ",".join(f"{cell[1]:.4f}" for cell, _ in batch),
            "hourly": ",".join(HOURLY_VARS),
            "start_hour": start.strftime("%Y-%m-%dT%H:%M"),
            "end_hour": end.strftime("%Y-%m-%dT%H:%M"),
            "timezone": "GMT",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
        }
        if self.api_key:
            params["apikey"] = self.api_key
        body = get_json("Open-Meteo weather", self.base_url, params=params)
        locations = body if isinstance(body, list) else [body]
        if len(locations) != len(batch):
            raise UpstreamError("Open-Meteo weather", "unexpected response shape")
        out: dict[tuple[Cell, datetime], dict] = {}
        for (cell, _), loc in zip(batch, locations):
            hourly = loc.get("hourly") or {}
            for i, stamp in enumerate(hourly.get("time", [])):
                hour = datetime.strptime(stamp, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
                out[(cell, hour)] = {var: (hourly.get(var) or [None] * (i + 1))[i] for var in HOURLY_VARS}
        return out


def _blend(a: dict, b: dict, frac: float) -> WeatherSample:
    """Combine the hour before (a) and after (b) the ETA, honouring each variable's semantics."""

    def lerp(var: str) -> float | None:
        va, vb = a.get(var), b.get(var)
        if va is None or vb is None:
            return va if vb is None else vb
        return va + (vb - va) * frac

    # Precipitation bucket containing t: label h1 unless t sits exactly on h0.
    bucket = a if frac == 0 else b
    rain = (bucket.get("rain") or 0.0) + (bucket.get("showers") or 0.0)
    code = bucket.get("weather_code")
    visibility_ft = lerp("visibility")
    return WeatherSample(
        temperature_f=lerp("temperature_2m"),
        wind_mph=lerp("wind_speed_10m") or 0.0,
        gust_mph=lerp("wind_gusts_10m"),
        rain_in_hr=rain,
        snow_in_hr=bucket.get("snowfall") or 0.0,
        weather_code=int(code) if code is not None else None,
        visibility_mi=None if visibility_ft is None else visibility_ft / 5280,
    )


# WMO weather interpretation codes (https://open-meteo.com/en/docs)
_WMO = {
    0: "Clear",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Freezing fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers",
    81: "Heavy showers",
    82: "Violent showers",
    85: "Snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm, hail",
    99: "Severe thunderstorm, hail",
}


def describe_weather_code(code: int | None) -> str:
    return "Unknown" if code is None else _WMO.get(code, "Unknown")


def hours_between(start: datetime, count: int) -> list[datetime]:
    base = floor_hour(start)
    return [base + timedelta(hours=h) for h in range(count)]
