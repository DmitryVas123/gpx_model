"""Which stored plan did an activity follow? (Phase 13.3)

Every planned route is compared with the activity's line (``domain.overlap``);
plans that both follow each other enough are suggested, best first. Nothing
is linked here: the user confirms a suggestion (``edit_track``). Only IDs,
names, and shares leave this module, never coordinates (ADR-022).
"""

from dataclasses import dataclass

from alpha.application.tracks import InvalidEditError, Workspace, require_track
from alpha.domain.overlap import OverlapParams, overlap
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
