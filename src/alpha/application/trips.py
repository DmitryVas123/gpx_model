"""Trips of several days (Phase 17.3, ADR-042).

A trip is an ordered list of days; each day has a planned route, an
activity, or both, and an optional start time. Every day's plan is
estimated with the same assumptions (the DIN 33466 standard or the fitted
personal speeds) and on its own: tiredness or recovery from earlier days is
not modelled. The date of day n is the trip's first date plus n - 1.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from alpha.application.baseline import BaselineNotFittedError, PersonalAssumptions
from alpha.application.daylight import daylight_at_start
from alpha.application.scenarios import (
    ScenarioView,
    estimate_duration,
    estimate_personal,
)
from alpha.application.tracks import (
    DemProfileMissingError,
    InvalidEditError,
    Workspace,
    analysis_for,
    require_track,
)
from alpha.domain.analysis import AnalysisParams, TrackSummary
from alpha.domain.daylight import DaylightClock
from alpha.domain.scenarios import (
    DEFAULT_SPEED_MULTIPLIERS,
    DIN_33466_STANDARD,
    ScenarioInputError,
)
from alpha.domain.track import TrackKind
from alpha.modelling import BaselineParams
from alpha.persistence import Repository, TrackRecord, TripRecord

MAX_NAME_LENGTH = 200


class TripNotFoundError(Exception):
    def __init__(self, trip_id: int) -> None:
        super().__init__(f"no trip with id {trip_id}")
        self.trip_id = trip_id


class TripDayNotFoundError(Exception):
    def __init__(self, trip_id: int, position: int) -> None:
        super().__init__(f"trip {trip_id} has no day {position}")
        self.trip_id = trip_id
        self.position = position


@dataclass(frozen=True)
class TripDayView:
    position: int
    date: date | None  # the trip's first date + position - 1
    start_s: float | None  # seconds after local midnight
    plan: TrackRecord | None
    estimate: ScenarioView | None  # None without a plan or a usable profile
    estimate_problem: str | None  # why there is no estimate for a plan
    daylight: DaylightClock | None  # at the plan's start on the day's date
    activity: TrackRecord | None
    recorded: TrackSummary | None  # the activity's values
    recorded_problem: str | None
    follows_plan: bool  # the activity is linked to this day's plan
    # Recorded moving time minus the baseline estimate; None without both.
    recorded_minus_estimate_s: float | None = None


@dataclass(frozen=True)
class Total:
    """A sum over the days that have the value; ``days`` says how many."""

    value: float | None  # None: no day has it
    days: int


@dataclass(frozen=True)
class TripTotals:
    estimated_days: int
    distance_m: Total
    ascent_m: Total
    descent_m: Total
    moving_s: dict[str, float]  # by scenario label, over estimated_days
    duration_s: dict[str, float]
    recorded_days: int
    recorded_distance_m: Total
    recorded_ascent_m: Total
    recorded_descent_m: Total
    recorded_moving_s: Total
    recorded_elapsed_s: Total


def _total(values: Sequence[float | None]) -> Total:
    known = [v for v in values if v is not None]
    return Total(math.fsum(known) if known else None, len(known))


def trip_totals(days: Sequence[TripDayView]) -> TripTotals:
    estimates = [d.estimate.result for d in days if d.estimate is not None]
    labels = [s.label for s in estimates[0].scenarios] if estimates else []

    def by_label(duration: bool) -> dict[str, float]:
        return {
            label: math.fsum(
                (s.estimated_duration_s if duration else s.breakdown.moving_s)
                for r in estimates
                for s in r.scenarios
                if s.label == label
            )
            for label in labels
        }

    recorded = [d.recorded for d in days if d.recorded is not None]
    return TripTotals(
        estimated_days=len(estimates),
        distance_m=_total([r.inputs.distance_m for r in estimates]),
        ascent_m=_total([r.inputs.ascent_m for r in estimates]),
        descent_m=_total([r.inputs.descent_m for r in estimates]),
        moving_s=by_label(duration=False),
        duration_s=by_label(duration=True),
        recorded_days=len(recorded),
        recorded_distance_m=_total([r.distance_m for r in recorded]),
        recorded_ascent_m=_total([r.ascent_m for r in recorded]),
        recorded_descent_m=_total([r.descent_m for r in recorded]),
        recorded_moving_s=_total([r.moving_time_s for r in recorded]),
        recorded_elapsed_s=_total([r.elapsed_time_s for r in recorded]),
    )


@dataclass(frozen=True)
class TripView:
    trip: TripRecord
    days: tuple[TripDayView, ...]
    totals: TripTotals
    personal: PersonalAssumptions | None  # set with personal speeds
    params: AnalysisParams


def _trip(repo: Repository, trip_id: int) -> TripRecord:
    trip = repo.get_trip(trip_id)
    if trip is None:
        raise TripNotFoundError(trip_id)
    return trip


def _name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise InvalidEditError("a trip needs a name")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidEditError(f"a trip name has at most {MAX_NAME_LENGTH} characters")
    return cleaned


def _check_slot(repo: Repository, track_id: int | None, kind: TrackKind) -> None:
    if track_id is None:
        return
    record = require_track(repo, track_id)
    if record.kind is not kind:
        raise InvalidEditError(
            f"track {track_id} is {record.kind}, not {kind}; set its kind first "
            f"(alpha edit {track_id} --kind {kind})"
        )


def _check_start(start_s: float | None) -> None:
    if start_s is not None and not 0 <= start_s < 24 * 3600:
        raise InvalidEditError("a start time is within one day (00:00 to 23:59)")


def create_trip(ws: Workspace, name: str, first_date: date | None = None) -> TripRecord:
    with ws.db.transaction() as repo:
        trip_id = repo.create_trip(_name(name), first_date)
        return _trip(repo, trip_id)


def list_trips(ws: Workspace) -> list[TripRecord]:
    with ws.db.transaction() as repo:
        return repo.list_trips()


def get_trip(ws: Workspace, trip_id: int) -> TripRecord:
    with ws.db.transaction() as repo:
        return _trip(repo, trip_id)


def edit_trip(
    ws: Workspace,
    trip_id: int,
    *,
    name: str | None = None,
    first_date: date | None = None,
    clear_first_date: bool = False,
) -> TripRecord:
    with ws.db.transaction() as repo:
        _trip(repo, trip_id)
        repo.update_trip(
            trip_id,
            name=None if name is None else _name(name),
            first_date=first_date,
            clear_first_date=clear_first_date,
        )
        return _trip(repo, trip_id)


def delete_trip(ws: Workspace, trip_id: int) -> None:
    """The trip and its days; the tracks stay."""
    with ws.db.transaction() as repo:
        _trip(repo, trip_id)
        repo.delete_trip(trip_id)


def add_day(
    ws: Workspace,
    trip_id: int,
    *,
    planned_track_id: int | None = None,
    activity_track_id: int | None = None,
    start_s: float | None = None,
    position: int | None = None,
) -> TripRecord:
    """A day at ``position`` (default: at the end); later days move on."""
    if planned_track_id is None and activity_track_id is None:
        raise InvalidEditError("a day needs a planned route, an activity, or both")
    _check_start(start_s)
    with ws.db.transaction() as repo:
        _trip(repo, trip_id)
        _check_slot(repo, planned_track_id, TrackKind.PLANNED)
        _check_slot(repo, activity_track_id, TrackKind.ACTIVITY)
        repo.add_trip_day(
            trip_id, planned_track_id, activity_track_id, start_s, position
        )
        return _trip(repo, trip_id)


def _day_exists(trip: TripRecord, position: int) -> None:
    if not any(d.position == position for d in trip.days):
        raise TripDayNotFoundError(trip.id, position)


def edit_day(
    ws: Workspace,
    trip_id: int,
    position: int,
    *,
    planned_track_id: int | None = None,
    clear_plan: bool = False,
    activity_track_id: int | None = None,
    clear_activity: bool = False,
    start_s: float | None = None,
    clear_start: bool = False,
) -> TripRecord:
    _check_start(start_s)
    with ws.db.transaction() as repo:
        trip = _trip(repo, trip_id)
        _day_exists(trip, position)
        _check_slot(repo, planned_track_id, TrackKind.PLANNED)
        _check_slot(repo, activity_track_id, TrackKind.ACTIVITY)
        day = next(d for d in trip.days if d.position == position)
        plan = None if clear_plan else (planned_track_id or day.planned_track_id)
        activity = (
            None if clear_activity else (activity_track_id or day.activity_track_id)
        )
        if plan is None and activity is None:
            raise InvalidEditError(
                "a day needs a planned route, an activity, or both; remove the "
                "day instead"
            )
        repo.update_trip_day(
            trip_id,
            position,
            planned_track_id=planned_track_id,
            clear_plan=clear_plan,
            activity_track_id=activity_track_id,
            clear_activity=clear_activity,
            start_s=start_s,
            clear_start=clear_start,
        )
        return _trip(repo, trip_id)


def move_day(ws: Workspace, trip_id: int, position: int, to: int) -> TripRecord:
    with ws.db.transaction() as repo:
        trip = _trip(repo, trip_id)
        _day_exists(trip, position)
        if not 1 <= to <= len(trip.days):
            raise InvalidEditError(f"a day can move to 1 to {len(trip.days)}")
        repo.move_trip_day(trip_id, position, to)
        return _trip(repo, trip_id)


def remove_day(ws: Workspace, trip_id: int, position: int) -> TripRecord:
    with ws.db.transaction() as repo:
        trip = _trip(repo, trip_id)
        _day_exists(trip, position)
        repo.remove_trip_day(trip_id, position)
        return _trip(repo, trip_id)


def _difference(
    estimate: ScenarioView | None, recorded: TrackSummary | None
) -> float | None:
    if estimate is None or recorded is None or recorded.moving_time_s is None:
        return None
    for s in estimate.result.scenarios:
        if s.label == "baseline":
            return recorded.moving_time_s - s.breakdown.moving_s
    return None


def trip_view(
    ws: Workspace,
    trip_id: int,
    params: AnalysisParams | None = None,
    *,
    personal: bool = False,
    baseline_params: BaselineParams | None = None,
) -> TripView:
    """Every day with the same assumptions. With ``personal`` and no fitted
    speeds, raises ``BaselineNotFittedError`` (never the standard instead)."""
    p = params or AnalysisParams()
    trip = get_trip(ws, trip_id)
    with ws.db.transaction() as repo:
        records = {
            i: require_track(repo, i)
            for d in trip.days
            for i in (d.planned_track_id, d.activity_track_id)
            if i is not None
        }
    days: list[TripDayView] = []
    fitted: PersonalAssumptions | None = None
    for d in trip.days:
        day = (
            None
            if trip.first_date is None
            else trip.first_date + timedelta(days=d.position - 1)
        )
        plan = records.get(d.planned_track_id) if d.planned_track_id else None
        estimate, problem, light = None, None, None
        if plan is not None:
            try:
                if personal:
                    estimate = estimate_personal(ws, plan.id, p, baseline_params)
                    fitted = estimate.personal
                else:
                    estimate = estimate_duration(
                        ws, plan.id, DIN_33466_STANDARD, DEFAULT_SPEED_MULTIPLIERS, p
                    )
            except (DemProfileMissingError, ScenarioInputError) as exc:
                problem = str(exc)
            if day is not None:
                light = daylight_at_start(ws, plan.id, day)
        activity = records.get(d.activity_track_id) if d.activity_track_id else None
        recorded, recorded_problem = None, None
        if activity is not None:
            try:
                with ws.db.transaction() as repo:
                    recorded = analysis_for(repo, activity.id, p)[1].summary
            except DemProfileMissingError as exc:
                recorded_problem = str(exc)
        days.append(
            TripDayView(
                position=d.position,
                date=day,
                start_s=d.start_s,
                plan=plan,
                estimate=estimate,
                estimate_problem=problem,
                daylight=light,
                activity=activity,
                recorded=recorded,
                recorded_problem=recorded_problem,
                follows_plan=(
                    activity is not None
                    and plan is not None
                    and activity.planned_track_id == plan.id
                ),
                recorded_minus_estimate_s=_difference(estimate, recorded),
            )
        )
    return TripView(trip, tuple(days), trip_totals(days), fitted, p)


__all__ = [
    "BaselineNotFittedError",
    "Total",
    "TripDayNotFoundError",
    "TripDayView",
    "TripNotFoundError",
    "TripTotals",
    "TripView",
    "add_day",
    "create_trip",
    "delete_trip",
    "edit_day",
    "edit_trip",
    "get_trip",
    "list_trips",
    "move_day",
    "remove_day",
    "trip_totals",
    "trip_view",
]
