"""Duration scenarios for stored tracks, shown next to observed times.

Scenarios are recomputed on demand and not stored: they are deterministic
given the analysis, the method, and the assumptions (ADR-005).
"""

import dataclasses
from dataclasses import dataclass
from enum import StrEnum

from alpha.application.baseline import (
    BaselineNotFittedError,
    PersonalAssumptions,
    personal_assumptions,
    personal_baseline,
)
from alpha.application.tracks import (
    Workspace,
    analysis_for,
    dem_profile_for,
    require_track,
    timeline_marks,
)
from alpha.domain.analysis import Analysis, AnalysisParams
from alpha.domain.scenarios import (
    DEFAULT_SPEED_MULTIPLIERS,
    DIN_33466_STANDARD,
    DinAssumptions,
    ScenarioResult,
    implied_speed_multiplier,
    run_scenarios,
    scenario_inputs,
)
from alpha.domain.track import TrackKind
from alpha.modelling import BaselineParams, extrapolation
from alpha.persistence import DemProfileRecord, TrackRecord


class ObservedRelation(StrEnum):
    SAME_TRACK = "same track"  # the estimated track is itself an activity
    LINKED_ACTIVITY = "linked activity"  # an activity that followed this plan


@dataclass(frozen=True)
class ObservedTime:
    """Recorded times of an activity: observed timestamps, calculated metrics."""

    track_id: int
    name: str | None
    relation: ObservedRelation
    moving_time_s: float | None
    elapsed_time_s: float | None
    # Speed multiplier at which the method, applied to this activity's own
    # distance and ascent, matches its moving time. A single reference point,
    # not a personal model.
    implied_speed_multiplier: float | None


@dataclass(frozen=True)
class ScenarioView:
    record: TrackRecord
    result: ScenarioResult
    observed: tuple[ObservedTime, ...]
    dem: DemProfileRecord | None  # provenance when DEM elevation was used
    personal: PersonalAssumptions | None = None  # set for fitted assumptions


def estimate_duration(
    ws: Workspace,
    track_id: int,
    assumptions: DinAssumptions,
    speed_multipliers: tuple[float, ...] = DEFAULT_SPEED_MULTIPLIERS,
    params: AnalysisParams | None = None,
    extra_notes: tuple[str, ...] = (),
) -> ScenarioView:
    """Raises ``ScenarioInputError`` when the track has no usable elevation."""
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        _, analysis = analysis_for(repo, track_id, p)
        dem = dem_profile_for(repo, track_id, p)
        result = run_scenarios(
            analysis,
            assumptions,
            speed_multipliers,
            extra_notes=extra_notes,
            timeline_marks=timeline_marks(repo, record, p),
        )

        sources: list[tuple[TrackRecord, ObservedRelation]] = []
        if record.kind is TrackKind.ACTIVITY:
            sources.append((record, ObservedRelation.SAME_TRACK))
        sources += [
            (other, ObservedRelation.LINKED_ACTIVITY)
            for other in repo.list_tracks()
            if other.planned_track_id == track_id
        ]
        observed = []
        for other, relation in sources:
            summary = analysis_for(repo, other.id, p)[1].summary
            # Use the activity's own distance and ascent: a linked activity
            # may have taken a different path than the plan.
            implied = None
            if summary.moving_time_s is not None and summary.ascent_m is not None:
                implied = implied_speed_multiplier(
                    scenario_inputs(summary), assumptions, summary.moving_time_s
                )
            observed.append(
                ObservedTime(
                    track_id=other.id,
                    name=other.name,
                    relation=relation,
                    moving_time_s=summary.moving_time_s,
                    elapsed_time_s=summary.elapsed_time_s,
                    implied_speed_multiplier=implied,
                )
            )
    return ScenarioView(record, result, tuple(observed), dem)


def estimate_personal(
    ws: Workspace,
    track_id: int,
    params: AnalysisParams | None = None,
    baseline_params: BaselineParams | None = None,
    break_s: float = 0.0,
    delay_s: float = 0.0,
    speed_multipliers: tuple[float, ...] | None = None,
) -> ScenarioView:
    """Scenarios with fitted personal speeds (ADR-019). The baseline is fitted
    with the same analysis params (the same elevation series) as the estimate.
    Raises ``BaselineNotFittedError`` instead of falling back to a preset."""
    p = params or AnalysisParams()
    fit = personal_baseline(ws, p, baseline_params)
    personal = personal_assumptions(fit)
    assumptions = dataclasses.replace(
        personal.assumptions, break_s=break_s, delay_s=delay_s
    )
    notes = [
        f"Personal speeds: model '{personal.model}', fitted on "
        f"{personal.n_activities} activities on {personal.n_routes} routes "
        f"(effort '{personal.effort}'); leave-one-route-out error median "
        f"{personal.median_abs_error:.0%}."
    ]
    if personal.synthetic_data:
        notes.append(
            "Fitted on generated test hikes (synthetic profile): these speeds "
            "describe no real person."
        )
    if speed_multipliers is not None and len(speed_multipliers) > 1:
        notes.append(
            f"The range ({min(speed_multipliers):.3g}x to "
            f"{max(speed_multipliers):.3g}x your speed) shows sensitivity to pace "
            "only, not to delays or conditions."
        )
    if speed_multipliers is None:
        notes.append(
            "The faster/slower range is your own variation between hikes (95 %, "
            "one new hike), not a fixed percentage."
        )
    if track_id in personal.fitted_track_ids:
        notes.append(
            "This activity is part of the fit, so its observed time is not an "
            "independent check of the estimate."
        )
    view = estimate_duration(
        ws,
        track_id,
        assumptions,
        speed_multipliers or personal.range_multipliers,
        p,
        extra_notes=tuple(notes),
    )
    # Unlike the fitted routes? Errors are largest there (ADR-024).
    i = view.result.inputs
    bp = baseline_params or BaselineParams()
    check = extrapolation(i.distance_m, i.ascent_m, i.descent_m, fit.split, bp)
    personal = dataclasses.replace(personal, extrapolation=check)
    warnings = []
    if check is not None and check.steeper_than_fitted:
        warnings.append(
            "This route is steeper than every route the speeds were fitted on "
            f"(climbing share {check.route_ratio:.2f} against at most "
            f"{check.max_fitted_ratio:.2f}): the estimate extrapolates, and "
            "errors are largest there."
        )
    if check is not None and check.longer_than_fitted:
        warnings.append(
            "This route is more than "
            f"{check.length_factor:g} times as long as the longest fitted route "
            "(at the reference speeds): a slower pace late in long hikes is not "
            "in the model."
        )
    if warnings:
        result = dataclasses.replace(
            view.result,
            uncertainty_notes=(*view.result.uncertainty_notes, *warnings),
        )
        view = dataclasses.replace(view, result=result)
    return dataclasses.replace(view, personal=personal)


# --- plan against activity (Phase 14.2) ---------------------------------------------


@dataclass(frozen=True)
class PlanTime:
    source: str  # "preset" (DIN 33466 standard) or "fitted" (personal speeds)
    label: str
    moving_s: float  # baseline estimate for the plan
    range_s: tuple[float, float]  # faster, slower scenario


@dataclass(frozen=True)
class PlanAgainstActivity:
    """When a planned route is compared with an activity: the plan's
    estimated moving time next to the activity's recorded one."""

    plan_id: int
    activity_id: int
    recorded_moving_s: float | None
    recorded_elapsed_s: float | None
    estimates: tuple[PlanTime, ...]  # DIN standard, then personal if fitted


def plan_against_activity(
    ws: Workspace,
    a: int,
    b: int,
    params: AnalysisParams | None = None,
    baseline_params: BaselineParams | None = None,
) -> PlanAgainstActivity | None:
    """None unless exactly one of the two is a planned route and the other an
    activity. Estimates without breaks: the recorded moving time excludes
    stops as well."""
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        records = {i: require_track(repo, i) for i in (a, b)}
        kinds = {i: r.kind for i, r in records.items()}
        plans = [i for i in (a, b) if kinds[i] is TrackKind.PLANNED]
        acts = [i for i in (a, b) if kinds[i] is TrackKind.ACTIVITY]
        if len(plans) != 1 or len(acts) != 1:
            return None
        plan_id, activity_id = plans[0], acts[0]
        _, plan_analysis = analysis_for(repo, plan_id, p)
        _, act_analysis = analysis_for(repo, activity_id, p)
    if plan_analysis.summary.ascent_m is None:
        return None  # no usable elevation: no estimate
    estimates = [
        plan_time(plan_analysis, DIN_33466_STANDARD, DEFAULT_SPEED_MULTIPLIERS)
    ]
    try:
        personal = personal_assumptions(personal_baseline(ws, p, baseline_params))
    except BaselineNotFittedError:
        personal = None
    if personal is not None:
        estimates.append(
            plan_time(plan_analysis, personal.assumptions, personal.range_multipliers)
        )
    s = act_analysis.summary
    return PlanAgainstActivity(
        plan_id,
        activity_id,
        s.moving_time_s,
        s.elapsed_time_s,
        tuple(estimates),
    )


def plan_time(
    analysis: Analysis, assumptions: DinAssumptions, multipliers: tuple[float, ...]
) -> PlanTime:
    result = run_scenarios(analysis, assumptions, multipliers)
    by_label = {x.label: x.breakdown.moving_s for x in result.scenarios}
    return PlanTime(
        str(assumptions.source),
        assumptions.label or str(assumptions.source),
        by_label["baseline"],
        (by_label["faster"], by_label["slower"]),
    )
