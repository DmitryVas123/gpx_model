"""Daylight at the start of a route for a date (Phase 15.9, ADR-037).

The start point is read here and used for the calculation only; it never
leaves this module. Times are converted with this computer's time zone for
that date (summer time included), unless a zone is given (tests).
"""

from datetime import date, datetime, tzinfo

from alpha.application.tracks import Workspace, require_track, route_track
from alpha.domain.daylight import DaylightClock, daylight, on_clock


def utc_offset_s(day: date, tz: tzinfo | None = None) -> float:
    """Offset of ``tz`` (default: this computer's zone) at noon of ``day``."""
    noon = datetime(day.year, day.month, day.day, 12)
    local = noon.replace(tzinfo=tz) if tz is not None else noon.astimezone()
    offset = local.utcoffset()
    return 0.0 if offset is None else offset.total_seconds()


def daylight_at_start(
    ws: Workspace, track_id: int, day: date | None = None, tz: tzinfo | None = None
) -> DaylightClock | None:
    """Sunrise, sunset, and civil twilight at the route's first point; None
    for a track without points. ``day`` defaults to today (local)."""
    when = day or datetime.now().astimezone(tz).date()
    with ws.db.transaction() as repo:
        require_track(repo, track_id)
        track = route_track(repo, track_id)
    if track.point_count == 0:
        return None
    d = daylight(when, float(track.lat_deg[0]), float(track.lon_deg[0]))
    return on_clock(d, utc_offset_s(when, tz))
