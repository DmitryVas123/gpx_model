"""A planned route as GPX with estimated times as waypoints (Phase 14.5,
ADR-031).

The waypoints are the timeline's points (Phase 14.1) after the start: the
top of each climb, the bottom of each descent, the highest point, and the
end (with a way back, Phase 15: the turnaround, and "Back at the start" on
the whole track as walked). Each is named with the baseline moving time
from the start, rounded to 5 minutes ("Top of climb 2, about 2:40 h"); its
description has the faster-slower range and the assumptions. The file
carries the route's coordinates: it is written only when the user asks for
it, and its content is never logged or printed.
"""

from dataclasses import dataclass

from alpha.application.scenarios import (
    ScenarioView,
    estimate_duration,
    estimate_personal,
)
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    require_track,
    route_track,
)
from alpha.domain.analysis import AnalysisParams
from alpha.domain.geometry import positions_at
from alpha.domain.scenarios import TimelinePoint, din_assumptions
from alpha.domain.track import TrackKind
from alpha.gpx.writer import Waypoint, write_gpx
from alpha.modelling import BaselineParams
from alpha.persistence import TrackRecord

_LABELS = {
    "top": "Top of climb",
    "bottom": "Bottom of descent",
    "highest": "Highest point",
    "turnaround": "Turnaround",
    "end": "End",
    "back": "Back at the start",
}


@dataclass(frozen=True)
class PlanExport:
    record: TrackRecord
    gpx: bytes
    waypoints: tuple[Waypoint, ...]  # for a summary; never print their coordinates
    assumptions: str  # "DIN 33466 standard" or "personal speeds (fitted)"


def _hm(seconds: float, step_min: int = 1) -> str:
    minutes = round(seconds / 60 / step_min) * step_min
    return f"{minutes // 60}:{minutes % 60:02d} h"


def _names(points: tuple[TimelinePoint, ...]) -> list[str]:
    counts: dict[str, int] = {}
    names = []
    for p in points:
        counts[p.kind] = counts.get(p.kind, 0) + 1
        label = _LABELS.get(p.kind, p.kind)
        names.append(
            f"{label} {counts[p.kind]}" if p.kind in ("top", "bottom") else label
        )
    return names


def export_plan(
    ws: Workspace,
    track_id: int,
    params: AnalysisParams | None = None,
    personal: bool = False,
    baseline_params: BaselineParams | None = None,
) -> PlanExport:
    """GPX bytes of a planned route with timeline waypoints. Raises
    ``InvalidEditError`` for a track that is not a planned route or has no
    timeline, and ``BaselineNotFittedError`` for personal speeds that are
    not fitted (never a silent fallback to DIN)."""
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        if record.kind is not TrackKind.PLANNED:
            raise InvalidEditError(
                f"track {track_id} is not a planned route; only plans are "
                "exported with estimated times"
            )
        track = route_track(repo, track_id)  # with the way back (Phase 15)
    view: ScenarioView = (
        estimate_personal(ws, track_id, p, baseline_params)
        if personal
        else estimate_duration(ws, track_id, din_assumptions(), params=p)
    )
    result = view.result
    points = result.timeline[1:]  # the start needs no time
    if not points:
        raise InvalidEditError(
            f"track {track_id} has no complete elevation profile, so no timeline"
        )
    labels = [s.label for s in result.scenarios]
    base = labels.index("baseline") if "baseline" in labels else 0
    source = "personal speeds (fitted)" if personal else "DIN 33466 standard"
    places = positions_at(
        track, tuple(pt.distance_m for pt in points), p.distance_min_step_m
    )
    waypoints = []
    for name, pt, place in zip(_names(points), points, places, strict=True):
        t = pt.moving_s
        elevation = "" if pt.elevation_m is None else f", {round(pt.elevation_m)} m"
        waypoints.append(
            Waypoint(
                place.lat_deg,
                place.lon_deg,
                None if place.ele_m is None else round(place.ele_m, 1),
                f"{name}, about {_hm(t[base], 5)}",
                f"Estimated moving time from the start: {_hm(t[base])} "
                f"(range {_hm(min(t))} to {_hm(max(t))}), {source}, breaks "
                f"not included. km {pt.distance_m / 1000:.1f}{elevation}. "
                "An estimate, not a schedule.",
            )
        )
    gpx = write_gpx(
        track,
        tuple(waypoints),
        name=record.name,
        description=(
            "Exported by ALPHA: the planned route with estimated moving times "
            f"({source}) as waypoints. Estimates, not a schedule; ALPHA does "
            "not assess conditions, difficulty, or safety."
        ),
    )
    return PlanExport(record, gpx, tuple(waypoints), source)
