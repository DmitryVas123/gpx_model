"""Weather of a past activity (Phase 12.3, ADR-029).

``weather_request`` says what a lookup would send, without contacting
anything. ``fetch_weather`` sends it (the caller decides that the user asked
for it) and stores the hourly values; ``stored_weather`` never touches the
network. The location sent is the centre of the track's bounding box,
snapped to a 0.1 degree grid; it is neither stored nor returned.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

import numpy as np

from alpha.application.tracks import Workspace, require_track
from alpha.domain.track import Track, TrackKind
from alpha.domain.weather import GRID_DEG, WeatherSummary, coarse_location, summarise
from alpha.persistence import Repository, TrackRecord, WeatherRecord
from alpha.weather import ATTRIBUTION, MODEL, ArchiveResult

# (lat, lon, first date, last date) -> archive answer. alpha.weather.fetch_hourly
# in production; tests pass a fake.
FetchWeather = Callable[[float, float, date, date], ArchiveResult]

SOURCE = "open-meteo"


class WeatherNotPossibleError(Exception):
    """The track has no time window (not an activity, or no timestamps)."""


@dataclass(frozen=True)
class WeatherRequest:
    """What a lookup sends, as shown to the user (no coordinates)."""

    track_id: int
    first_date: date  # UTC
    last_date: date
    grid_deg: float


@dataclass(frozen=True)
class WeatherView:
    record: TrackRecord
    request: WeatherRequest
    stored: WeatherRecord | None
    summary: WeatherSummary | None  # over the activity's window


def _window(record: TrackRecord, track: Track) -> tuple[float, float]:
    if record.kind is not TrackKind.ACTIVITY:
        raise WeatherNotPossibleError(
            f"track {record.id} is a {record.kind}: weather is looked up for "
            "recorded activities only"
        )
    times = track.time_utc_s[np.isfinite(track.time_utc_s)]
    if times.size == 0:
        raise WeatherNotPossibleError(f"track {record.id} has no timestamps")
    return float(times.min()), float(times.max())


def _centre(track: Track) -> tuple[float, float]:
    ok = np.isfinite(track.lat_deg) & np.isfinite(track.lon_deg)
    lat, lon = track.lat_deg[ok], track.lon_deg[ok]
    return (
        float(lat.min() + lat.max()) / 2,
        float(lon.min() + lon.max()) / 2,
    )


def _date(utc_s: float) -> date:
    return datetime.fromtimestamp(utc_s, UTC).date()


def _load(
    repo: Repository, track_id: int
) -> tuple[TrackRecord, Track, tuple[float, float]]:
    record = require_track(repo, track_id)
    track = repo.load_track(track_id)
    return record, track, _window(record, track)


def _view(
    record: TrackRecord, window: tuple[float, float], stored: WeatherRecord | None
) -> WeatherView:
    request = WeatherRequest(record.id, _date(window[0]), _date(window[1]), GRID_DEG)
    summary = None if stored is None else summarise(stored.hourly, *window)
    return WeatherView(record, request, stored, summary)


def weather_request(ws: Workspace, track_id: int) -> WeatherView:
    """The stored weather, if any, and what a lookup would send."""
    with ws.db.transaction() as repo:
        record, _, window = _load(repo, track_id)
        return _view(record, window, repo.get_weather(track_id))


stored_weather = weather_request  # reading never touches the network


def fetch_weather(
    ws: Workspace, track_id: int, fetch: FetchWeather, *, refresh: bool = False
) -> WeatherView:
    """Look the weather up and store it; a stored lookup is reused unless
    ``refresh``."""
    with ws.db.transaction() as repo:
        record, track, window = _load(repo, track_id)
        stored = repo.get_weather(track_id)
        if stored is not None and not refresh:
            return _view(record, window, stored)
        lat, lon = coarse_location(*_centre(track), GRID_DEG)
    result = fetch(lat, lon, _date(window[0]), _date(window[1]))  # outside the DB
    record_ = WeatherRecord(
        track_id=track_id,
        source=SOURCE,
        model=MODEL,
        grid_deg=GRID_DEG,
        cell_elevation_m=result.cell_elevation_m,
        attribution=ATTRIBUTION,
        hourly=result.hourly,
        retrieved_at_utc=datetime.now(UTC),
    )
    with ws.db.transaction() as repo:
        repo.save_weather(record_)
    return _view(record, window, record_)
