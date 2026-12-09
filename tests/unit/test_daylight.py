"""Sunrise, sunset, and civil twilight (Phase 15.9). Expected values from
published almanac tables, to the minute (the method is within about one
minute at mid latitudes)."""

from datetime import UTC, date, datetime

import pytest

from alpha.domain.daylight import daylight, light_at, on_clock


def minutes(t: datetime | None) -> float:
    assert t is not None
    return t.hour * 60 + t.minute + t.second / 60


@pytest.mark.parametrize(
    ("day", "lat", "lon", "sunrise_utc", "sunset_utc"),
    [
        # Greenwich, winter solstice 2024: 08:04 and 15:53 GMT.
        (date(2024, 12, 21), 51.4769, -0.0005, "08:04", "15:53"),
        # Munich, summer solstice 2024: 05:12 and 21:17 CEST.
        (date(2024, 6, 21), 48.137, 11.575, "03:12", "19:17"),
    ],
)
def test_known_places(
    day: date, lat: float, lon: float, sunrise_utc: str, sunset_utc: str
) -> None:
    d = daylight(day, lat, lon)
    for got, want in ((d.sunrise, sunrise_utc), (d.sunset, sunset_utc)):
        h, m = map(int, want.split(":"))
        assert minutes(got) == pytest.approx(h * 60 + m, abs=2)
    assert d.civil_dawn is not None and d.civil_dusk is not None
    assert d.civil_dawn < d.sunrise < d.sunset < d.civil_dusk  # type: ignore[operator]
    assert d.polar is None


def test_polar_day_and_night() -> None:
    night = daylight(date(2024, 12, 21), 69.65, 18.96)
    assert night.polar == "night" and night.sunrise is None
    assert night.civil_dusk is not None  # twilight at noon still happens
    day = daylight(date(2024, 6, 21), 69.65, 18.96)
    assert day.polar == "day" and day.sunset is None
    with pytest.raises(ValueError):
        daylight(date(2024, 6, 21), 91, 0)


def test_local_clock_and_light() -> None:
    d = daylight(date(2024, 12, 21), 51.4769, -0.0005)
    c = on_clock(d, 3600)  # an hour east of UTC
    assert c.sunrise_s is not None and d.sunrise is not None
    midnight = datetime(2024, 12, 21, tzinfo=UTC)
    assert c.sunrise_s == pytest.approx((d.sunrise - midnight).total_seconds() + 3600)
    assert c.sunset_s is not None and c.civil_dusk_s is not None
    assert c.civil_dawn_s is not None
    assert light_at(c, 12 * 3600) == "day"
    assert light_at(c, c.sunset_s + 60) == "dusk"
    assert light_at(c, c.civil_dusk_s + 60) == "dark"
    assert light_at(c, c.sunrise_s - 60) == "dawn"
    assert light_at(c, c.civil_dawn_s - 60) == "dark"
    assert light_at(c, 86_400 + 12 * 3600) == "day"  # the next day
    polar = on_clock(daylight(date(2024, 6, 21), 69.65, 18.96), 7200)
    assert light_at(polar, 3600) == "day"
