"""Which stored plan did an activity follow? (Phase 13.3) And which
activities followed a plan? (Phase 15.4, the same question from the plan.)

Every planned route (or activity) is compared with the line
(``domain.overlap``); those that both follow each other enough are
suggested, best first. Nothing is linked here: the user confirms a
suggestion (``edit_track``). Only IDs, names, dates, and shares leave this
module, never coordinates (ADR-022).
"""

from dataclasses import dataclass
from datetime import datetime

from alpha.application.tracks import InvalidEditError, Workspace, require_track
from alpha.domain.overlap import OverlapParams, overlap, same_direction
from alpha.domain.track import TrackKind

MAX_SUGGESTIONS = 3


@dataclass(frozen=True)
class PlanSuggestion:
    plan_id: int
    name: str | None
    activity_on_plan: float  # share of the activity within reach of the plan
    plan_walked: float  # share of the plan within reach of the activity
    linked: bool  # already the activity's plan


@dataclass(frozen=True)
class PlanSuggestions:
    track_id: int
    linked_plan_id: int | None
    plans_compared: int
    suggestions: tuple[PlanSuggestion, ...]  # best first
    params: OverlapParams


def suggest_plans(
    ws: Workspace, track_id: int, params: OverlapParams | None = None
) -> PlanSuggestions:
    p = params or OverlapParams()
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        if record.kind is not TrackKind.ACTIVITY:
            raise InvalidEditError(
                f"track {track_id} is a {record.kind}: plans are suggested for "
                "activities"
            )
        activity = repo.load_track(track_id)
        plans = [r for r in repo.list_tracks() if r.kind is TrackKind.PLANNED]
        found: list[PlanSuggestion] = []
        for plan in plans:
            o = overlap(activity, repo.load_track(plan.id), p)
            if o.score >= p.min_share:
                found.append(
                    PlanSuggestion(
                        plan.id,
                        plan.name,
                        o.a_on_b,
                        o.b_on_a,
                        plan.id == record.planned_track_id,
                    )
                )
    found.sort(key=lambda s: (-min(s.activity_on_plan, s.plan_walked), s.plan_id))
    return PlanSuggestions(
        track_id,
        record.planned_track_id,
        len(plans),
        tuple(found[:MAX_SUGGESTIONS]),
        p,
    )


@dataclass(frozen=True)
class ActivitySuggestion:
    track_id: int
    name: str | None
    started_at_utc: datetime | None
    activity_on_plan: float  # share of the activity within reach of the plan
    plan_walked: float  # share of the plan within reach of the activity
    linked_plan_id: int | None  # the plan it is linked to now, if any
    # Walked the plan's way (True), the other way round (False), or unclear
    # (an out-and-back): as the same-line groups (ADR-032).
    same_direction: bool | None = None


@dataclass(frozen=True)
class ActivitySuggestions:
    plan_id: int
    activities_compared: int
    suggestions: tuple[ActivitySuggestion, ...]  # best first, then by date
    params: OverlapParams


def suggest_activities(
    ws: Workspace, plan_id: int, params: OverlapParams | None = None
) -> ActivitySuggestions:
    """Every stored activity that follows the plan, and that the plan follows,
    by at least ``min_share``: linked to it, to another plan, or to none.
    All of them (a plan can be walked many times), best first."""
    p = params or OverlapParams()
    with ws.db.transaction() as repo:
        record = require_track(repo, plan_id)
        if record.kind is not TrackKind.PLANNED:
            raise InvalidEditError(
                f"track {plan_id} is a {record.kind}: activities are suggested "
                "for planned routes"
            )
        plan = repo.load_track(plan_id)
        activities = [r for r in repo.list_tracks() if r.kind is TrackKind.ACTIVITY]
        found: list[ActivitySuggestion] = []
        for activity in activities:
            line = repo.load_track(activity.id)
            o = overlap(line, plan, p)
            if o.score >= p.min_share:
                found.append(
                    ActivitySuggestion(
                        activity.id,
                        activity.name,
                        activity.started_at_utc,
                        o.a_on_b,
                        o.b_on_a,
                        activity.planned_track_id,
                        same_direction(line, plan, p),
                    )
                )
    found.sort(
        key=lambda s: (
            -round(min(s.activity_on_plan, s.plan_walked), 3),
            s.started_at_utc is None,
            s.started_at_utc.timestamp() if s.started_at_utc else 0.0,
            s.track_id,
        )
    )
    return ActivitySuggestions(plan_id, len(activities), tuple(found), p)
