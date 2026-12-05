"""Planned routes side by side (Phase 14.3).

Two to four tracks, usually alternative plans for one day, in one table:
size, steepness, the largest climb, estimated moving time (DIN 33466 and,
when fitted, personal speeds), and the path types when OpenStreetMap data
is stored. Nothing is ranked: which route suits is the user's decision.
"""

from dataclasses import dataclass
from pathlib import Path

from alpha.application.baseline import (
    BaselineNotFittedError,
    personal_assumptions,
    personal_baseline,
)
from alpha.application.paths import osm_data_available, path_view
from alpha.application.scenarios import PlanTime, plan_time
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    analysis_for,
    require_track,
)
from alpha.domain.analysis import AnalysisParams
from alpha.domain.climbs import Direction
from alpha.domain.paths import PathSummary
from alpha.domain.scenarios import DEFAULT_SPEED_MULTIPLIERS, DIN_33466_STANDARD
from alpha.modelling import BaselineParams
from alpha.persistence import TrackRecord

STEEP_BANDS = ("< -25", "25..40", ">= 40")  # steeper than 25 %, up or down
MAX_ALTERNATIVES = 4


@dataclass(frozen=True)
class Alternative:
    record: TrackRecord
    distance_m: float
    ascent_m: float | None
    descent_m: float | None
    max_elevation_m: float | None
    steep_m: float  # distance steeper than 25 % up or down
    climbs: int  # uphill climb sections
    largest_climb_m: float | None
    estimates: tuple[PlanTime, ...]  # DIN standard, then personal if fitted
    paths: PathSummary | None  # None without OpenStreetMap data


@dataclass(frozen=True)
class Alternatives:
    items: tuple[Alternative, ...]  # in the order asked
    osm_available: bool


def compare_alternatives(
    ws: Workspace,
    base: Path,
    track_ids: list[int],
    params: AnalysisParams | None = None,
    baseline_params: BaselineParams | None = None,
) -> Alternatives:
    ids = list(dict.fromkeys(track_ids))
    if not 2 <= len(ids) <= MAX_ALTERNATIVES:
        raise InvalidEditError(
            f"choose 2 to {MAX_ALTERNATIVES} different tracks to put side by side"
        )
    p = params or AnalysisParams()
    try:
        personal = personal_assumptions(personal_baseline(ws, p, baseline_params))
    except BaselineNotFittedError:
        personal = None
    osm = osm_data_available(base)
    items = []
    for track_id in ids:
        with ws.db.transaction() as repo:
            record = require_track(repo, track_id)
            _, analysis = analysis_for(repo, track_id, p)
        s = analysis.summary
        estimates: list[PlanTime] = []
        if s.ascent_m is not None:
            estimates.append(
                plan_time(analysis, DIN_33466_STANDARD, DEFAULT_SPEED_MULTIPLIERS)
            )
            if personal is not None:
                estimates.append(
                    plan_time(
                        analysis, personal.assumptions, personal.range_multipliers
                    )
                )
        ups = [c for c in analysis.climbs if c.direction is Direction.UP]
        items.append(
            Alternative(
                record=record,
                distance_m=s.distance_m,
                ascent_m=s.ascent_m,
                descent_m=s.descent_m,
                max_elevation_m=s.max_elevation_m,
                steep_m=sum(
                    m
                    for band, m in analysis.gradient_distribution.items()
                    if band in STEEP_BANDS
                ),
                climbs=len(ups),
                largest_climb_m=max((c.elevation_change_m for c in ups), default=None),
                estimates=tuple(estimates),
                paths=path_view(ws, base, track_id, p).total if osm else None,
            )
        )
    return Alternatives(tuple(items), osm)
