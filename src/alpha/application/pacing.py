"""Where an activity's time went (Phase 15.2, ADR-033): pace by gradient band
and along the way, from the stored track and its cached analysis. Nothing
here is stored; only times, distances, and shares leave this module, never
coordinates (ADR-022).
"""

from dataclasses import dataclass

from alpha.application.tracks import Workspace, show_track
from alpha.domain.analysis import Analysis, AnalysisParams
from alpha.domain.pacing import Pacing, PacingParams, pacing
from alpha.domain.track import TrackKind
from alpha.persistence import DemProfileRecord, TrackRecord


@dataclass(frozen=True)
class PacingView:
    record: TrackRecord
    analysis: Analysis
    pacing: Pacing | None
    unknown_reason: str | None  # why pacing is None
    dem: DemProfileRecord | None  # provenance when DEM elevation was used
    params: PacingParams


def pacing_of(
    ws: Workspace,
    track_id: int,
    params: AnalysisParams | None = None,
    pacing_params: PacingParams | None = None,
) -> PacingView:
    pp = pacing_params or PacingParams()
    view = show_track(ws, track_id, params)
    result = pacing(view.track, view.analysis, pp)
    reason = None
    if result is None:
        reason = (
            "a planned route has no recorded time"
            if view.record.kind is TrackKind.PLANNED
            else "no usable timestamps (missing or running backwards)"
        )
    return PacingView(view.record, view.analysis, result, reason, view.dem, pp)
