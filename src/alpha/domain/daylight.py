"""Sunrise, sunset, and civil twilight for a place and a date (Phase 15.9,
ADR-037).

The NOAA solar-position approximation (equation of time and declination
from the fractional year), refined once at each event's own time; within
about a minute of published tables at mid latitudes. The horizon is at sea
level with standard refraction (zenith 90.833 degrees; civil twilight 96
degrees): mountains around a valley can hide the sun earlier, and a summit
sees it later. Pure: stdlib math only, no time zones (UTC in, UTC out).
"""

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

SUNRISE_ZENITH_DEG = 90.833  # refraction and the sun's radius
CIVIL_ZENITH_DEG = 96.0


@dataclass(frozen=True)
class Daylight:
    """Times of one date in UTC; None when the event does not happen that
    day (``polar`` says which: midnight sun or polar night)."""

    day: date
    civil_dawn: datetime | None
    sunrise: datetime | None
    sunset: datetime | None
    civil_dusk: datetime | None
    polar: str | None = None  # "day" (sun never sets) | "night" (never rises)


def _sun(day: date, minutes_utc: float) -> tuple[float, float]:
    """Equation of time (minutes) and declination (radians)."""
    n = day.timetuple().tm_yday
    year_days = (
        366 if day.year % 4 == 0 and (day.year % 100 or day.year % 400 == 0) else 365
    )
    g = 2 * math.pi / year_days * (n - 1 + (minutes_utc / 60 - 12) / 24)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(g)
        - 0.032077 * math.sin(g)
        - 0.014615 * math.cos(2 * g)
        - 0.040849 * math.sin(2 * g)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(g)
        + 0.070257 * math.sin(g)
        - 0.006758 * math.cos(2 * g)
        + 0.000907 * math.sin(2 * g)
        - 0.002697 * math.cos(3 * g)
        + 0.00148 * math.sin(3 * g)
    )
    return eqtime, decl


def _event(
    day: date, lat_deg: float, lon_deg: float, zenith_deg: float, rising: bool
) -> tuple[float | None, str | None]:
    """Minutes after 00:00 UTC of ``day``, or (None, "day"/"night")."""
    minutes = 720.0 - 4 * lon_deg  # start at solar noon
    lat = math.radians(lat_deg)
    for _ in range(3):
        eqtime, decl = _sun(day, minutes)
        cos_ha = math.cos(math.radians(zenith_deg)) / (
            math.cos(lat) * math.cos(decl)
        ) - math.tan(lat) * math.tan(decl)
        if cos_ha < -1:
            return None, "day"  # the sun stays above this zenith
        if cos_ha > 1:
            return None, "night"  # the sun stays below it
        ha = math.degrees(math.acos(cos_ha))
        minutes = 720.0 - 4 * (lon_deg + (ha if rising else -ha)) - eqtime
    return minutes, None


def daylight(day: date, lat_deg: float, lon_deg: float) -> Daylight:
    if not -90 <= lat_deg <= 90 or not -180 <= lon_deg <= 180:
        raise ValueError("latitude or longitude out of range")
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)

    def at(zenith: float, rising: bool) -> tuple[datetime | None, str | None]:
        minutes, polar = _event(day, lat_deg, lon_deg, zenith, rising)
        return (
            None if minutes is None else midnight + timedelta(minutes=minutes)
        ), polar

    sunrise, polar = at(SUNRISE_ZENITH_DEG, True)
    sunset, _ = at(SUNRISE_ZENITH_DEG, False)
    dawn, _ = at(CIVIL_ZENITH_DEG, True)
    dusk, _ = at(CIVIL_ZENITH_DEG, False)
    return Daylight(day, dawn, sunrise, sunset, dusk, polar)


@dataclass(frozen=True)
class DaylightClock:
    """The same events as seconds after local midnight of the date (the
    application converts with a time zone; the domain has none)."""

    day: date
    utc_offset_s: float  # of the zone used, on that date
    civil_dawn_s: float | None
    sunrise_s: float | None
    sunset_s: float | None
    civil_dusk_s: float | None
    polar: str | None


def on_clock(d: Daylight, utc_offset_s: float) -> DaylightClock:
    midnight = datetime(d.day.year, d.day.month, d.day.day, tzinfo=UTC)

    def local(t: datetime | None) -> float | None:
        if t is None:
            return None
        return (t - midnight).total_seconds() + utc_offset_s

    return DaylightClock(
        d.day,
        utc_offset_s,
        local(d.civil_dawn),
        local(d.sunrise),
        local(d.sunset),
        local(d.civil_dusk),
        d.polar,
    )


def light_at(c: DaylightClock, seconds: float) -> str:
    """ "day", "dusk" (sunset to civil dusk), "dawn" (civil dawn to sunrise),
    or "dark" at a clock time in seconds after midnight of the date. Times
    on the next day use the same daylight (it changes by minutes a day)."""
    if c.polar == "day":
        return "day"
    if c.polar == "night" or c.sunrise_s is None or c.sunset_s is None:
        return "dark"
    t = seconds % 86_400.0
    if c.sunrise_s <= t <= c.sunset_s:
        return "day"
    if t > c.sunset_s:
        return "dusk" if c.civil_dusk_s is None or t <= c.civil_dusk_s else "dark"
    return "dawn" if c.civil_dawn_s is None or t >= c.civil_dawn_s else "dark"
