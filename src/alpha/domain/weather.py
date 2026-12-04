"""Weather of a past activity from a reanalysis archive (Phase 12.3, ADR-029).

Pure: the coarse location sent to the archive, and a summary of the hourly
values over the activity's time window. The values describe a grid cell of
about 11 km at the cell's own elevation, not the trail: they are estimates.

Hours follow the archive's convention: a value at hour ``t`` (UTC) is the
instant value at ``t`` (temperature, wind) or the sum over the preceding
hour ``(t - 1 h, t]`` (precipitation, snowfall).
"""

import itertools
import math
from dataclasses import dataclass

# The location sent to the archive is snapped to this grid (degrees): about
# 11 km, the resolution of ERA5-Land, so a finer location adds no weather
# detail but reveals more of the route (ADR-029).
GRID_DEG = 0.1
HOUR_S = 3600
# An hour with at least this much precipitation counts as a wet hour.
WET_HOUR_MM = 0.1


def coarse_location(
    lat_deg: float, lon_deg: float, grid_deg: float = GRID_DEG
) -> tuple[float, float]:
    """The centre of the grid cell that contains the point, rounded so no
    finer digits survive (e.g. 47.3 and 11.2)."""
    if not (math.isfinite(lat_deg) and math.isfinite(lon_deg)):
        raise ValueError("the location must be finite")
    if not grid_deg > 0:
        raise ValueError("grid_deg must be > 0")
    digits = max(0, -math.floor(math.log10(grid_deg)))

    def snap(v: float) -> float:
        return round(round(v / grid_deg) * grid_deg, digits) + 0.0  # no -0.0

    lat = min(90.0, max(-90.0, snap(lat_deg)))
    lon = snap(lon_deg)
    if lon > 180.0:
        lon -= 360.0
    if lon <= -180.0:
        lon += 360.0
    return lat, round(lon, digits) + 0.0


@dataclass(frozen=True)
class HourlyWeather:
    """Hourly values from the archive; ``None`` where it has none."""

    time_utc_s: tuple[int, ...]
    temperature_c: tuple[float | None, ...]
    precipitation_mm: tuple[float | None, ...]  # sum of the preceding hour
    snowfall_cm: tuple[float | None, ...]  # sum of the preceding hour
    wind_speed_m_s: tuple[float | None, ...]  # 10 m above ground
    wind_gusts_m_s: tuple[float | None, ...]

    def __post_init__(self) -> None:
        n = len(self.time_utc_s)
        for name in (
            "temperature_c",
            "precipitation_mm",
            "snowfall_cm",
            "wind_speed_m_s",
            "wind_gusts_m_s",
        ):
            if len(getattr(self, name)) != n:
                raise ValueError(f"{name} has a different length than time_utc_s")
        if any(b <= a for a, b in itertools.pairwise(self.time_utc_s)):
            raise ValueError("hours must be strictly increasing")


@dataclass(frozen=True)
class WeatherSummary:
    """Over the activity's window. A value is ``None`` when any hour it
    needs is missing (unknown, not zero)."""

    start_utc_s: float
    end_utc_s: float
    hours: int  # hours with an instant value inside the window
    temperature_min_c: float | None
    temperature_max_c: float | None
    temperature_mean_c: float | None
    precipitation_mm: float | None
    wet_hours: int | None  # hours with >= WET_HOUR_MM
    snowfall_cm: float | None
    wind_max_m_s: float | None
    gusts_max_m_s: float | None


def _instant_hours(h: HourlyWeather, start: float, end: float) -> list[int]:
    """Hours from the one at or before the start to the one at or after the
    end, so a short activity still has values on both sides."""
    first = math.floor(start / HOUR_S) * HOUR_S
    last = math.ceil(end / HOUR_S) * HOUR_S
    return [i for i, t in enumerate(h.time_utc_s) if first <= t <= last]


def _sum_hours(h: HourlyWeather, start: float, end: float) -> list[int]:
    """Hours whose preceding-hour interval (t - 1 h, t] overlaps the window."""
    return [
        i
        for i, t in enumerate(h.time_utc_s)
        if t > start and t - HOUR_S < max(end, start + 1)
    ]


def _known(values: list[float | None]) -> list[float] | None:
    if not values or any(v is None for v in values):
        return None
    return [v for v in values if v is not None]


def summarise(h: HourlyWeather, start_utc_s: float, end_utc_s: float) -> WeatherSummary:
    if not end_utc_s >= start_utc_s:
        raise ValueError("the window must not end before it starts")
    inst = _instant_hours(h, start_utc_s, end_utc_s)
    sums = _sum_hours(h, start_utc_s, end_utc_s)
    temps = _known([h.temperature_c[i] for i in inst])
    wind = _known([h.wind_speed_m_s[i] for i in inst])
    gusts = _known([h.wind_gusts_m_s[i] for i in inst])
    rain = _known([h.precipitation_mm[i] for i in sums])
    snow = _known([h.snowfall_cm[i] for i in sums])
    return WeatherSummary(
        start_utc_s=start_utc_s,
        end_utc_s=end_utc_s,
        hours=len(inst),
        temperature_min_c=min(temps) if temps else None,
        temperature_max_c=max(temps) if temps else None,
        temperature_mean_c=sum(temps) / len(temps) if temps else None,
        precipitation_mm=sum(rain) if rain is not None else None,
        wet_hours=sum(1 for v in rain if v >= WET_HOUR_MM)
        if rain is not None
        else None,
        snowfall_cm=sum(snow) if snow is not None else None,
        wind_max_m_s=max(wind) if wind else None,
        gusts_max_m_s=max(gusts) if gusts else None,
    )
