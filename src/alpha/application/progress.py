"""Progress over the stored activities (Phase 11.3, ADR-026).

One point per activity of the types the personal speed models use, with its
observed speed factor against the DIN 33466 standard, and the fitted model
for the band. Every activity that is left out is reported with the reason.
Nothing here claims a trend: the points are shown, not interpreted.

Repeated routes come two ways: activities linked to the same plan (the
route grouping of the personal models), and activities that follow the same
line by shape (Phase 15.1, ADR-032), which is descriptive only. Climbs
walked more than once are found by shape too (Phase 16.3, ADR-040).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from alpha.application.baseline import BaselineView, personal_baseline
from alpha.application.tracks import DemProfileMissingError, Workspace, analysis_for
from alpha.domain.analysis import Analysis, AnalysisParams
from alpha.domain.climb_performance import ClimbAttempt, climb_attempt
from alpha.domain.progress import (
    ActivityPoint,
    Best,
    ProgressParams,
    RepeatedRoute,
    Volume,
    climb_rates,
    monthly_volume,
    personal_bests,
    repeated_routes,
    yearly_volume,
)
from alpha.domain.route_groups import RouteGroup, RouteGroupParams, route_groups
from alpha.domain.same_climb import same_climbs, uphill_lines
from alpha.domain.scenarios import implied_speed_multiplier, scenario_inputs
from alpha.domain.track import Track, TrackKind
from alpha.modelling import BaselineParams
from alpha.persistence import TrackRecord


@dataclass(frozen=True)
class LeftOut:
    track_id: int
    name: str | None
    reason: str


@dataclass(frozen=True)
class RepeatedClimb:
    attempts: tuple[ClimbAttempt, ...]  # by date
    min_score: float  # the weakest match between two walks


def _date_key(r: TrackRecord) -> tuple[bool, float, int]:
    started = r.started_at_utc
    return started is None, started.timestamp() if started else 0.0, r.id


def attempts_by_date(
    attempts: Sequence[ClimbAttempt], records: dict[int, TrackRecord]
) -> tuple[ClimbAttempt, ...]:
    return tuple(
        sorted(attempts, key=lambda a: (*_date_key(records[a.track_id]), a.climb_index))
    )


def repeated_climbs(
    walked: dict[int, tuple[Track, Analysis]],
    records: dict[int, TrackRecord],
    min_step_m: float,
    params: RouteGroupParams | None = None,
) -> tuple[RepeatedClimb, ...]:
    """Climbs walked more than once among ``walked`` activities (with
    timestamps), in the order of their first walk."""
    lines = [
        line
        for i, (t, a) in walked.items()
        if records[i].has_timestamps
        for line in uphill_lines(i, t, a.climbs, min_step_m)
    ]
    out: list[RepeatedClimb] = []
    for g in same_climbs(lines, params):
        attempts = [
            climb_attempt(m.track_id, *walked[m.track_id], m.climb_index)
            for m in g.members
        ]
        out.append(RepeatedClimb(attempts_by_date(attempts, records), g.min_score))
    out.sort(key=lambda g: _date_key(records[g.attempts[0].track_id]))
    return tuple(out)


@dataclass(frozen=True)
class ProgressView:
    points: tuple[ActivityPoint, ...]  # by date, undated last
    months: tuple[Volume, ...]
    years: tuple[Volume, ...]
    bests: tuple[Best, ...]
    repeated: tuple[RepeatedRoute, ...]  # by linked plan
    same_line: tuple[RouteGroup, ...]  # by shape; members by date
    climbs: tuple[RepeatedClimb, ...]  # walked more than once (Phase 16.3)
    left_out: tuple[LeftOut, ...]
    baseline: BaselineView  # the fitted personal model (for the band)
    params: ProgressParams
    route_group_params: RouteGroupParams


def progress(
    ws: Workspace,
    params: AnalysisParams | None = None,
    baseline_params: BaselineParams | None = None,
    progress_params: ProgressParams | None = None,
    route_group_params: RouteGroupParams | None = None,
) -> ProgressView:
    p = params or AnalysisParams()
    pp = progress_params or ProgressParams()
    rp = route_group_params or RouteGroupParams()
    baseline = personal_baseline(ws, p, baseline_params)
    bp = baseline.baseline_params  # with the synthetic type in a synthetic profile
    in_fit = {s.sample.track_id for s in baseline.fit.samples}
    points: list[ActivityPoint] = []
    left_out: list[LeftOut] = []
    lines: dict[int, Track] = {}
    walked: dict[int, tuple[Track, Analysis]] = {}
    records: dict[int, TrackRecord] = {}
    with ws.db.transaction() as repo:
        for record in repo.list_tracks():
            if record.kind is not TrackKind.ACTIVITY:
                continue  # planned routes and unknowns are not activities
            if record.activity_type not in bp.activity_types:
                left_out.append(
                    LeftOut(
                        record.id,
                        record.name,
                        f"activity type {record.activity_type or 'unknown'} "
                        f"(used: {', '.join(bp.activity_types)})",
                    )
                )
                continue
            try:
                line, analysis = analysis_for(repo, record.id, p)
            except DemProfileMissingError as exc:
                left_out.append(
                    LeftOut(
                        record.id,
                        record.name,
                        f"no {exc.dataset_id} elevation stored (alpha enrich)",
                    )
                )
                continue
            lines[record.id] = line
            walked[record.id] = (line, analysis)
            records[record.id] = record
            s = analysis.summary
            factor = None
            if (
                s.moving_time_s is not None
                and s.ascent_m is not None
                and s.descent_m is not None
            ):
                factor = implied_speed_multiplier(
                    scenario_inputs(s), bp.reference, s.moving_time_s
                )
            points.append(
                ActivityPoint(
                    track_id=record.id,
                    name=record.name,
                    started_at_utc=record.started_at_utc,
                    effort=record.effort,
                    route=record.planned_track_id or record.id,
                    distance_m=s.distance_m,
                    ascent_m=s.ascent_m,
                    moving_time_s=s.moving_time_s,
                    max_elevation_m=s.max_elevation_m,
                    speed_factor=factor,
                    in_fit=record.id in in_fit,
                    climbs=climb_rates(analysis.profile, analysis.climbs),
                    season=record.season,
                    conditions=record.conditions,
                    equipment=record.equipment,
                )
            )
    points.sort(
        key=lambda a: (
            a.started_at_utc is None,
            a.started_at_utc.timestamp() if a.started_at_utc else 0.0,
            a.track_id,
        )
    )
    return ProgressView(
        tuple(points),
        monthly_volume(points),
        yearly_volume(points),
        personal_bests(points, pp),
        repeated_routes(points),
        route_groups([(a.track_id, lines[a.track_id]) for a in points], rp),
        repeated_climbs(walked, records, p.distance_min_step_m, rp),
        tuple(left_out),
        baseline,
        pp,
        rp,
    )
