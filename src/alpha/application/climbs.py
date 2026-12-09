"""Every time a climb was walked up (Phase 16.3, ADR-040).

``climbs_of``: for each uphill climb section of one track (an activity or a
plan), the climb sections of the stored activities that are the same climb
by shape, with their times. The climbs walked more than once over all
activities are part of Progress (``application.progress``).

Activities far from the track are skipped on their stored positions before
any analysis is loaded. Only track IDs, climb indices, distances along a
track, and times leave this module, never coordinates (ADR-022). Nothing is
stored.
"""

from dataclasses import dataclass

import numpy as np

from alpha.application.progress import LeftOut, attempts_by_date
from alpha.application.tracks import (
    DemProfileMissingError,
    Workspace,
    analysis_for,
    dem_profile_for,
    require_track,
)
from alpha.domain.analysis import Analysis, AnalysisParams
from alpha.domain.climb_performance import ClimbAttempt, climb_attempt
from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.geodesy import EARTH_RADIUS_M
from alpha.domain.route_groups import RouteGroupParams
from alpha.domain.same_climb import (
    ClimbRef,
    climb_line,
    climbs_like,
    uphill_lines,
)
from alpha.domain.track import Track, TrackKind
from alpha.persistence import DemProfileRecord, TrackRecord


@dataclass(frozen=True)
class ClimbWalks:
    index: int  # the climb's index in the reference's analysis
    climb: ClimbSection
    attempts: tuple[ClimbAttempt, ...]  # the reference's first, the rest by date


@dataclass(frozen=True)
class ClimbsView:
    record: TrackRecord  # the reference
    analysis: Analysis
    climbs: tuple[ClimbWalks, ...]  # its uphill climb sections
    records: dict[int, TrackRecord]  # every track of an attempt, by ID
    left_out: tuple[LeftOut, ...]  # activities near it that could not be used
    activities_compared: int  # other activities whose position was checked
    dem: DemProfileRecord | None
    params: RouteGroupParams


def _near(a: Track, b: Track, reach_m: float) -> bool:
    """Do the boxes of the two tracks come within ``reach_m``? (cheap)"""
    if a.point_count == 0 or b.point_count == 0:
        return False
    lat = float(np.radians(max(abs(a.lat_deg).max(), abs(b.lat_deg).max())))
    dy = float(np.degrees(reach_m / EARTH_RADIUS_M))
    dx = dy / max(float(np.cos(lat)), 1e-6)
    return not (
        a.lat_deg.min() - dy > b.lat_deg.max()
        or b.lat_deg.min() - dy > a.lat_deg.max()
        or a.lon_deg.min() - dx > b.lon_deg.max()
        or b.lon_deg.min() - dx > a.lon_deg.max()
    )


def climbs_of(
    ws: Workspace,
    track_id: int,
    params: AnalysisParams | None = None,
    group_params: RouteGroupParams | None = None,
) -> ClimbsView:
    p = params or AnalysisParams()
    gp = group_params or RouteGroupParams()
    left_out: list[LeftOut] = []
    records: dict[int, TrackRecord] = {}
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        records[track_id] = record
        track, analysis = analysis_for(repo, track_id, p)
        dem = dem_profile_for(repo, track_id, p)
        others = [
            r
            for r in repo.list_tracks()
            if r.kind is TrackKind.ACTIVITY and r.id != track_id
        ]
        walked: dict[int, tuple[Track, Analysis]] = {}
        if record.kind is TrackKind.ACTIVITY:
            walked[track_id] = (track, analysis)  # a climb walked twice (a lap)
        for other in others:
            line = repo.load_track(other.id)
            if not _near(track, line, gp.max_distance_m):
                continue
            if not other.has_timestamps:
                left_out.append(LeftOut(other.id, other.name, "no timestamps"))
                continue
            try:
                walked[other.id] = analysis_for(repo, other.id, p)
            except DemProfileMissingError as exc:
                left_out.append(
                    LeftOut(
                        other.id,
                        other.name,
                        f"no {exc.dataset_id} elevation stored (alpha enrich)",
                    )
                )
                continue
            records[other.id] = other

    lines = [
        line
        for i, (t, a) in walked.items()
        for line in uphill_lines(i, t, a.climbs, p.distance_min_step_m)
    ]
    out: list[ClimbWalks] = []
    for k, c in enumerate(analysis.climbs):
        if c.direction is not Direction.UP:
            continue
        own = climb_line(track, c, p.distance_min_step_m)
        candidates = [(r, x) for r, x in lines if r != ClimbRef(track_id, k)]
        found = [
            climb_attempt(r.track_id, *walked[r.track_id], r.climb_index, score)
            for r, score in climbs_like(own, candidates, gp)
        ]
        out.append(
            ClimbWalks(
                k,
                c,
                (
                    climb_attempt(track_id, track, analysis, k),
                    *attempts_by_date(found, records),
                ),
            )
        )
    used = {a.track_id for w in out for a in w.attempts}
    return ClimbsView(
        record,
        analysis,
        tuple(out),
        {i: r for i, r in records.items() if i in used or i == track_id},
        tuple(left_out),
        len(others),
        dem,
        gp,
    )
