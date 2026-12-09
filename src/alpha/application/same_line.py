"""Walks of the same line, side by side (Phase 15.3, ADR-034): one activity
and the stored activities that follow its line, stretch by stretch.

Members are found on the stored lines (positions only); analyses are loaded
for the members alone. Only distances along the line, shares, and times
leave this module, never coordinates (ADR-022). Nothing is stored.
"""

from dataclasses import dataclass

from alpha.application.progress import LeftOut
from alpha.application.tracks import (
    DemProfileMissingError,
    Workspace,
    analysis_for,
    dem_profile_for,
    require_track,
)
from alpha.domain.analysis import Analysis, AnalysisParams
from alpha.domain.line_comparison import (
    LineComparison,
    LineComparisonParams,
    Recording,
    compare_line,
)
from alpha.domain.route_groups import followers
from alpha.domain.track import TrackKind
from alpha.persistence import DemProfileRecord, TrackRecord


@dataclass(frozen=True)
class SameLineView:
    record: TrackRecord  # the reference
    analysis: Analysis
    comparison: LineComparison | None
    unknown_reason: str | None  # why there is no comparison
    walks: dict[int, TrackRecord]  # every walk of the comparison, by ID
    left_out: tuple[LeftOut, ...]  # followers that could not be compared
    activities_compared: int  # other activities whose line was checked
    dem: DemProfileRecord | None  # provenance when DEM elevation was used
    params: LineComparisonParams


def _date_key(r: TrackRecord) -> tuple[bool, float, int]:
    started = r.started_at_utc
    return started is None, started.timestamp() if started else 0.0, r.id


def same_line_of(
    ws: Workspace,
    track_id: int,
    params: AnalysisParams | None = None,
    line_params: LineComparisonParams | None = None,
) -> SameLineView:
    p = params or AnalysisParams()
    lp = line_params or LineComparisonParams()
    left_out: list[LeftOut] = []
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        track, analysis = analysis_for(repo, track_id, p)
        dem = dem_profile_for(repo, track_id, p)
        others = [
            r
            for r in repo.list_tracks()
            if r.kind is TrackKind.ACTIVITY and r.id != track_id
        ]

        def view(
            comparison: LineComparison | None,
            reason: str | None,
            walks: dict[int, TrackRecord],
        ) -> SameLineView:
            return SameLineView(
                record,
                analysis,
                comparison,
                reason,
                walks,
                tuple(left_out),
                len(others),
                dem,
                lp,
            )

        if record.kind is not TrackKind.ACTIVITY:
            return view(None, "a planned route has no recorded time", {})
        lines = [(track_id, track)] + [(r.id, repo.load_track(r.id)) for r in others]
        scores = dict(followers(track_id, lines, lp.route_group_params))
        by_id = {r.id: r for r in others}
        recordings: list[Recording] = []
        for other in sorted((by_id[i] for i in scores), key=_date_key):
            if not other.has_timestamps:
                left_out.append(LeftOut(other.id, other.name, "no timestamps"))
                continue
            try:
                line, other_analysis = analysis_for(repo, other.id, p)
            except DemProfileMissingError as exc:
                left_out.append(
                    LeftOut(
                        other.id,
                        other.name,
                        f"no {exc.dataset_id} elevation stored (alpha enrich)",
                    )
                )
                continue
            recordings.append(
                Recording(other.id, line, other_analysis, scores[other.id])
            )

    comparison = compare_line(Recording(track_id, track, analysis, 1.0), recordings, lp)
    if comparison is None:
        return view(None, "no usable timestamps (missing or running backwards)", {})
    compared = {w.track_id for w in comparison.walks}
    for r in recordings:
        if r.track_id not in compared:
            left_out.append(
                LeftOut(
                    r.track_id,
                    by_id[r.track_id].name,
                    "no usable timestamps (missing or running backwards)",
                )
            )
    walks = {i: by_id[i] for i in compared if i != track_id}
    walks[track_id] = record
    reason = None if len(comparison.walks) > 1 else "no other activity follows its line"
    return view(comparison, reason, walks)
