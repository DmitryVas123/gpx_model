"""Weather of a past activity (ADR-029): the coarse location, the summary
over the activity's window, and the archive adapter (no network)."""

import io
import json
import urllib.error
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from alpha.domain.weather import HourlyWeather, coarse_location, summarise
from alpha.weather import WeatherDownloadError, fetch_hourly
from alpha.weather.openmeteo import parse, request_url

H = 3600
T0 = 1_780_300_800  # 2026-06-01 08:00 UTC, on the hour


def hourly(n: int = 6, **overrides: Any) -> HourlyWeather:
    columns: dict[str, Any] = {
        "time_utc_s": tuple(T0 + i * H for i in range(n)),
        "temperature_c": tuple(10.0 + i for i in range(n)),
        "precipitation_mm": tuple(0.0 if i % 2 else 0.4 for i in range(n)),
        "snowfall_cm": (0.0,) * n,
        "wind_speed_m_s": tuple(2.0 + i for i in range(n)),
        "wind_gusts_m_s": tuple(5.0 + i for i in range(n)),
    }
    columns.update(overrides)
    return HourlyWeather(**columns)


@pytest.mark.parametrize(
    ("lat", "lon", "expected"),
    [
        (47.4271, 11.2649, (47.4, 11.3)),
        (47.45, 11.25, (47.4, 11.2)),  # half-way (binary floats): either cell
        (-33.8688, 151.2093, (-33.9, 151.2)),
        (0.04, -0.04, (0.0, 0.0)),  # no -0.0
        (10.0, 179.97, (10.0, 180.0)),
        (10.0, -179.97, (10.0, 180.0)),  # -180 is the same meridian
    ],
)
def test_coarse_location_snaps_to_the_grid(
    lat: float, lon: float, expected: tuple[float, float]
) -> None:
    got = coarse_location(lat, lon)
    assert got == pytest.approx(expected)
    assert all(len(repr(v).split(".")[1]) <= 1 for v in got)  # no finer digits


def test_coarse_location_rejects_missing_values() -> None:
    with pytest.raises(ValueError):
        coarse_location(float("nan"), 11.0)


def test_summary_over_the_window_by_hand() -> None:
    # 08:30 to 10:15: instant values at 08, 09, 10, 11 h (the hours around);
    # sums of the hours ending 09, 10, 11 (they overlap the window).
    s = summarise(hourly(), T0 + 1800, T0 + 2 * H + 900)
    assert s.hours == 4
    assert (s.temperature_min_c, s.temperature_max_c) == (10.0, 13.0)
    assert s.temperature_mean_c == pytest.approx(11.5)
    assert s.precipitation_mm == pytest.approx(0.0 + 0.4 + 0.0)  # i = 1, 2, 3
    assert s.wet_hours == 1
    assert s.snowfall_cm == 0.0
    assert (s.wind_max_m_s, s.gusts_max_m_s) == (5.0, 8.0)


def test_missing_hours_make_a_value_unknown_not_zero() -> None:
    gaps = hourly(precipitation_mm=(0.4, None, 0.0, 0.4, 0.0, 0.4))
    s = summarise(gaps, T0 + 1800, T0 + 2 * H + 900)
    assert s.precipitation_mm is None and s.wet_hours is None
    assert s.temperature_max_c == 13.0  # other values stay known
    outside = summarise(hourly(), T0 + 20 * H, T0 + 21 * H)
    assert outside.hours == 0 and outside.temperature_max_c is None


def test_hours_must_line_up() -> None:
    with pytest.raises(ValueError, match="length"):
        hourly(temperature_c=(1.0,))
    with pytest.raises(ValueError, match="increasing"):
        hourly(n=2, time_utc_s=(T0 + H, T0))


def test_the_request_carries_only_the_coarse_location_and_dates() -> None:
    url = request_url(47.427113, 11.264987, date(2026, 6, 1), date(2026, 6, 1))
    parts = urlsplit(url)
    assert parts.scheme == "https" and parts.hostname == "archive-api.open-meteo.com"
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert (q["latitude"], q["longitude"]) == ("47.4", "11.3")
    assert (q["start_date"], q["end_date"]) == ("2026-06-01", "2026-06-01")
    assert set(q) == {
        "latitude",
        "longitude",
        "start_date",
        "end_date",
        "hourly",
        "models",
        "wind_speed_unit",
        "timezone",
        "timeformat",
    }
    assert "427" not in url and "265" not in url
    with pytest.raises(ValueError, match="days"):
        request_url(47.4, 11.3, date(2026, 6, 1), date(2026, 6, 30))


def archive_answer(n: int = 3) -> dict[str, Any]:
    return {
        "latitude": 47.4,
        "longitude": 11.3,
        "elevation": 1210.0,
        "hourly": {
            "time": [T0 + i * H for i in range(n)],
            "temperature_2m": [12.5, None, 14.0][:n],
            "precipitation": [0.0, 0.2, 1.1][:n],
            "snowfall": [0.0, 0.0, 0.0][:n],
            "wind_speed_10m": [3.1, 4.0, 2.2][:n],
            "wind_gusts_10m": [7.0, 9.5, 6.1][:n],
        },
    }


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def test_fetch_parses_the_answer_and_drops_the_cell_coordinates() -> None:
    seen: list[str] = []

    def opener(request: Any) -> FakeResponse:
        seen.append(request.full_url)
        assert "ALPHA" in request.get_header("User-agent")
        return FakeResponse(json.dumps(archive_answer()).encode())

    result = fetch_hourly(47.43, 11.26, date(2026, 6, 1), date(2026, 6, 1), opener)
    assert len(seen) == 1 and "latitude=47.4" in seen[0]
    assert result.cell_elevation_m == 1210.0
    assert result.hourly.temperature_c == (12.5, None, 14.0)
    assert result.hourly.precipitation_mm == (0.0, 0.2, 1.1)
    assert not hasattr(result, "latitude")


@pytest.mark.parametrize(
    "answer",
    [
        [],
        {"hourly": None},
        {"hourly": {"time": ["2026-06-01T08:00"]}},
        {**archive_answer(), "hourly": {**archive_answer()["hourly"], "snowfall": [0]}},
        {
            **archive_answer(),
            "hourly": {**archive_answer()["hourly"], "temperature_2m": ["hot", 1, 2]},
        },
    ],
)
def test_unexpected_answers_are_errors(answer: Any) -> None:
    with pytest.raises(WeatherDownloadError):
        parse(answer)


def test_network_errors_are_reported() -> None:
    def down(request: Any) -> FakeResponse:
        raise urllib.error.URLError("no route")

    def refused(request: Any) -> FakeResponse:
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many", {}, None)  # type: ignore[arg-type]

    with pytest.raises(WeatherDownloadError, match="cannot reach"):
        fetch_hourly(47.4, 11.3, date(2026, 6, 1), date(2026, 6, 1), down)
    with pytest.raises(WeatherDownloadError, match="HTTP 429"):
        fetch_hourly(47.4, 11.3, date(2026, 6, 1), date(2026, 6, 1), refused)
