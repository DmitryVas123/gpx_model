"""Open-Meteo historical weather API over HTTPS (ADR-029).

Only ``archive-api.open-meteo.com`` is contacted. The request carries a
location on the 0.1 degree grid (``domain.weather.coarse_location`` is
applied here again, whatever the caller passes), the UTC dates of the
activity, and the names of the hourly variables: no track, no name, no
key. Open-Meteo keeps web server logs, which may contain the request's
coordinates, for 90 days (its terms, read 2026-12-05).
"""

import json
import math
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode, urlsplit

from alpha.domain.weather import GRID_DEG, HourlyWeather, coarse_location

HOST = "archive-api.open-meteo.com"
URL = f"https://{HOST}/v1/archive"
MODEL = "best_match"  # ERA5, ERA5-Land, and ECMWF IFS, combined by Open-Meteo
SOURCE_URL = "https://open-meteo.com/"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = (
    "Weather data by Open-Meteo.com (CC BY 4.0), from the Copernicus Climate "
    "Change Service (ERA5, ERA5-Land) and ECMWF IFS; summarised by ALPHA."
)
HEADERS = {"User-Agent": "ALPHA-weather/1.0"}  # generic; nothing personal
TIMEOUT_S = 60.0
MAX_BYTES = 5_000_000
VARIABLES = {  # Open-Meteo name -> HourlyWeather field
    "temperature_2m": "temperature_c",
    "precipitation": "precipitation_mm",
    "snowfall": "snowfall_cm",
    "wind_speed_10m": "wind_speed_m_s",
    "wind_gusts_10m": "wind_gusts_m_s",
}
MAX_DAYS = 7  # one activity; a longer window is a mistake, not a request


class WeatherDownloadError(Exception):
    """The archive could not be reached or answered something unexpected."""


@dataclass(frozen=True)
class ArchiveResult:
    hourly: HourlyWeather
    cell_elevation_m: float | None  # elevation of the grid cell (90 m DEM)


Opener = Callable[[urllib.request.Request], Any]


def _default_open(request: urllib.request.Request) -> Any:
    return urllib.request.urlopen(request, timeout=TIMEOUT_S)


def request_url(lat_deg: float, lon_deg: float, start: date, end: date) -> str:
    """The exact URL that is sent: coarse location, dates, variables."""
    if end < start or (end - start).days >= MAX_DAYS:
        raise ValueError(f"the dates must cover 1 to {MAX_DAYS} days")
    lat, lon = coarse_location(lat_deg, lon_deg, GRID_DEG)
    query = urlencode(
        {
            "latitude": f"{lat:.1f}",
            "longitude": f"{lon:.1f}",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "hourly": ",".join(VARIABLES),
            "models": MODEL,
            "wind_speed_unit": "ms",
            "timezone": "GMT",
            "timeformat": "unixtime",
        }
    )
    return f"{URL}?{query}"


def fetch_hourly(
    lat_deg: float,
    lon_deg: float,
    start: date,
    end: date,
    opener: Opener | None = None,
) -> ArchiveResult:
    url = request_url(lat_deg, lon_deg, start, end)
    open_ = opener or _default_open  # looked up here, so tests can patch it
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != HOST:  # pragma: no cover
        raise WeatherDownloadError(f"refusing to contact {parts.hostname!r}")
    request = urllib.request.Request(url, headers=HEADERS)
    try:
        with open_(request) as response:
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise WeatherDownloadError(
            f"the weather archive answered HTTP {exc.code}"
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise WeatherDownloadError(f"cannot reach the weather archive: {exc}") from None
    if len(raw) > MAX_BYTES:
        raise WeatherDownloadError("the weather archive's answer is too large")
    try:
        data = json.loads(raw)
    except ValueError:
        raise WeatherDownloadError("the weather archive's answer is not JSON") from None
    return parse(data)


def _number(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise WeatherDownloadError(f"unexpected value {v!r} in the weather archive")
    return float(v)


def parse(data: Any) -> ArchiveResult:
    """Only the hourly arrays and the cell elevation are kept; the cell's
    coordinates in the answer are dropped."""
    if not isinstance(data, dict) or not isinstance(data.get("hourly"), dict):
        raise WeatherDownloadError("the weather archive's answer has no hourly data")
    hourly = data["hourly"]
    times = hourly.get("time")
    if not isinstance(times, list) or not all(
        isinstance(t, int) and not isinstance(t, bool) for t in times
    ):
        raise WeatherDownloadError("the weather archive's hours are not timestamps")
    columns: dict[str, tuple[float | None, ...]] = {}
    for name, field in VARIABLES.items():
        values = hourly.get(name)
        if not isinstance(values, list) or len(values) != len(times):
            raise WeatherDownloadError(f"the weather archive has no {name} values")
        columns[field] = tuple(_number(v) for v in values)
    try:
        weather = HourlyWeather(time_utc_s=tuple(times), **columns)
    except ValueError as exc:
        raise WeatherDownloadError(f"unexpected hours: {exc}") from None
    return ArchiveResult(weather, _number(data.get("elevation")))
