"""Optional "stress test" storm overlaid on the live forecast.

Real weather is often calm, which makes it hard to *see* the risk rules, load
rules and recommendation trade-offs at work. When the user enables the
simulation, a synthetic storm cell is blended into the real forecast:

* centred on the straight line between origin and destination (so the most
  direct route is hit hardest and detours less), drifting slowly north-east;
* peaking when the fastest truck is expected to reach it;
* wind and rain fall off smoothly with distance (Gaussian); where the real
  temperature is at or below freezing the precipitation falls as snow.

The overlay only ever *raises* values (max of real and storm), is fully
deterministic for a given set of parameters, and is clearly labelled in the UI.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from .geo import LatLon, bearing_deg, destination_point, haversine_mi

PEAK_WIND_MPH = 58.0
PEAK_RAIN_IN_HR = 0.75
SNOW_RATIO = 4.0  # inches of snow per inch of liquid (wet, heavy snow)
RADIUS_MI = 55.0  # Gaussian sigma
LIFETIME_H = 9.0  # Gaussian sigma of intensity in time
DRIFT_MPH = 12.0
DRIFT_BEARING = 60.0


@dataclass(frozen=True)
class StormScenario:
    lat: float
    lon: float
    peak_time: datetime

    def as_dict(self) -> dict:
        data = asdict(self)
        data["peak_time"] = self.peak_time.isoformat()
        data["kind"] = "storm"
        return data

    def centre_at(self, when: datetime) -> LatLon:
        hours = (when - self.peak_time).total_seconds() / 3600
        return destination_point((self.lat, self.lon), DRIFT_BEARING if hours >= 0 else DRIFT_BEARING + 180, abs(hours) * DRIFT_MPH)

    def intensity(self, lat: float, lon: float, when: datetime) -> float:
        hours = (when - self.peak_time).total_seconds() / 3600
        temporal = math.exp(-0.5 * (hours / LIFETIME_H) ** 2)
        if temporal < 0.01:
            return 0.0
        d = haversine_mi((lat, lon), self.centre_at(when))
        return temporal * math.exp(-0.5 * (d / RADIUS_MI) ** 2)

    def apply(self, lat: float, lon: float, when: datetime, values: dict) -> dict:
        k = self.intensity(lat, lon, when)
        if k < 0.02:
            return values
        out = dict(values)
        out["wind_speed_10m"] = max(values.get("wind_speed_10m") or 0.0, PEAK_WIND_MPH * k)
        out["wind_gusts_10m"] = max(values.get("wind_gusts_10m") or 0.0, PEAK_WIND_MPH * 1.35 * k)
        precip = PEAK_RAIN_IN_HR * k
        temp = values.get("temperature_2m")
        if temp is not None and temp <= 32:
            out["snowfall"] = max(values.get("snowfall") or 0.0, precip * SNOW_RATIO)
            out["weather_code"] = 75 if k > 0.5 else 73
        else:
            out["rain"] = max(values.get("rain") or 0.0, precip)
            out["weather_code"] = 95 if k > 0.5 else 63
        return out


def storm_for_trip(origin: LatLon, destination: LatLon, departure: datetime, fastest_elapsed_to_mid_s: float) -> StormScenario:
    """Place the storm 45% of the way along the trip so it meets the fastest truck."""
    distance = haversine_mi(origin, destination)
    centre = destination_point(origin, bearing_deg(origin, destination), distance * 0.45)
    return StormScenario(lat=round(centre[0], 4), lon=round(centre[1], 4), peak_time=departure + timedelta(seconds=fastest_elapsed_to_mid_s))
