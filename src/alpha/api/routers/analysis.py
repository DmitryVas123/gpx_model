"""Comparisons, duration scenarios, and the personal speed baseline."""

from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from alpha.api import schemas
from alpha.api.context import (
    DEFAULT_EFFORT,
    ParamsDep,
    WorkspaceDep,
    baseline_params,
)
from alpha.api.errors import ERROR_RESPONSES, invalid_params
from alpha.api.reports import baseline_json, comparison_json, scenarios_json
from alpha.application.data_export import export_data
from alpha.application.export import export_plan
from alpha.application.progress import progress
from alpha.domain.progress import ProgressParams
from alpha.domain.scenarios import din_assumptions, parse_start_time
from alpha.report import data_export_files, data_export_zip, progress_report

router = APIRouter(tags=["analysis"])

EffortQuery = Annotated[
    str, Query(description="personal only: normal, hard, easy, or all")
]


@router.get(
    "/comparisons",
    response_model=schemas.Comparison,
    responses=ERROR_RESPONSES,
    summary="Compare track b against track a under one parameter set",
)
def comparison(a: int, b: int, ws: WorkspaceDep, params: ParamsDep) -> dict[str, Any]:
    return comparison_json(ws, a, b, params)


StartQuery = Annotated[
    str | None,
    Query(description="start time HH:MM: adds estimated clock times (Phase 15.8)"),
]


def _start(text: str | None) -> float | None:
    if text is None or text == "":
        return None
    try:
        return parse_start_time(text)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc


@router.get(
    "/tracks/{track_id}/scenarios",
    response_model=schemas.Scenarios,
    responses=ERROR_RESPONSES,
    summary="Estimated duration range (DIN 33466) next to observed times",
)
def scenarios(
    track_id: int,
    ws: WorkspaceDep,
    params: ParamsDep,
    horizontal_speed_km_h: float | None = None,
    ascent_rate_m_h: float | None = None,
    descent_rate_m_h: float | None = None,
    break_min: float = 0.0,
    delay_min: float = 0.0,
    speed_multiplier: Annotated[
        list[float] | None,
        Query(
            description="repeat for a range; default 1.2, 1, 0.8 (personal: "
            "your own 95 % range)"
        ),
    ] = None,
    assumptions_source: Annotated[
        Literal["standard", "personal"],
        Query(
            alias="assumptions",
            description="standard: DIN 33466 or the speeds given; personal: "
            "fitted from your activities (409 if not fitted yet)",
        ),
    ] = "standard",
    effort: EffortQuery = DEFAULT_EFFORT,
    start: StartQuery = None,
    date_: Annotated[
        date | None,
        Query(
            alias="date",
            description="YYYY-MM-DD for daylight at the start (Phase 15.9); "
            "default today when a start time is given",
        ),
    ] = None,
) -> dict[str, Any]:
    personal = assumptions_source == "personal"
    speeds = (horizontal_speed_km_h, ascent_rate_m_h, descent_rate_m_h)
    if personal and any(v is not None for v in speeds):
        raise invalid_params("personal assumptions use fitted speeds; omit the speeds")
    if speed_multiplier and any(k <= 0 for k in speed_multiplier):
        raise invalid_params("speed_multiplier values must be > 0")
    if break_min < 0 or delay_min < 0:
        raise invalid_params("breaks and delay must be >= 0")
    try:
        assumptions = (
            None
            if personal
            else din_assumptions(
                horizontal_speed_m_h=(
                    None
                    if horizontal_speed_km_h is None
                    else horizontal_speed_km_h * 1000
                ),
                ascent_rate_m_h=ascent_rate_m_h,
                descent_rate_m_h=descent_rate_m_h,
                break_s=break_min * 60,
                delay_s=delay_min * 60,
            )
        )
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    return scenarios_json(
        ws,
        track_id,
        params,
        assumptions=assumptions,
        baseline=baseline_params(effort),
        multipliers=tuple(speed_multiplier) if speed_multiplier else None,
        break_s=break_min * 60,
        delay_s=delay_min * 60,
        start_s=_start(start),
        day=date_,
    )


@router.get(
    "/tracks/{track_id}/export.gpx",
    responses={
        **ERROR_RESPONSES,
        200: {"content": {"application/gpx+xml": {}}, "description": "GPX 1.1"},
    },
    response_class=Response,
    summary="A planned route as GPX with estimated moving times as waypoints",
    description=(
        "Phase 14.5 (ADR-031): a download the user asked for on this computer. "
        "Like /geometry it contains coordinates; never logged. 409 for a track "
        "that is not a planned route, or personal speeds not fitted yet."
    ),
)
def export_gpx(
    track_id: int,
    ws: WorkspaceDep,
    params: ParamsDep,
    assumptions_source: Annotated[
        Literal["standard", "personal"],
        Query(alias="assumptions", description="standard: DIN 33466; personal: fitted"),
    ] = "standard",
    effort: EffortQuery = DEFAULT_EFFORT,
    start: StartQuery = None,
    break_min: float = 0.0,
) -> Response:
    if break_min < 0:
        raise invalid_params("breaks must be >= 0")
    result = export_plan(
        ws,
        track_id,
        params,
        personal=assumptions_source == "personal",
        baseline_params=baseline_params(effort),
        start_s=_start(start),
        break_s=break_min * 60,
    )
    suffix = "_personal" if assumptions_source == "personal" else ""
    return Response(
        result.gpx,
        media_type="application/gpx+xml",
        headers={
            "Content-Disposition": (
                f'attachment; filename="alpha_plan_{track_id}{suffix}_times.gpx"'
            )
        },
    )


@router.get(
    "/baseline",
    response_model=schemas.Baseline,
    responses=ERROR_RESPONSES,
    summary="Personal speeds fitted from your activities (two models)",
)
def baseline(
    ws: WorkspaceDep,
    params: ParamsDep,
    effort: Annotated[
        str, Query(description="normal (default), hard, easy, or all")
    ] = DEFAULT_EFFORT,
) -> dict[str, Any]:
    return baseline_json(ws, params, baseline_params(effort))


@router.get(
    "/export.zip",
    responses={
        **ERROR_RESPONSES,
        200: {"content": {"application/zip": {}}, "description": "ZIP"},
    },
    response_class=Response,
    summary="Every track's values (CSV) and reports (JSON) as one ZIP",
    description=(
        "Phase 17.2: a download the user asked for on this computer, like "
        "`alpha export-data`. No coordinates, places, or GPX text; tracks "
        "without the chosen elevation get a row with a note."
    ),
)
def export_zip(ws: WorkspaceDep, params: ParamsDep) -> Response:
    export = export_data(ws, params)
    now = datetime.now(UTC)
    folder = f"alpha_export_{now:%Y%m%d-%H%M}"
    files = data_export_files(export, now)
    return Response(
        data_export_zip(files, folder),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{folder}.zip"'},
    )


@router.get(
    "/progress",
    response_model=schemas.Progress,
    responses=ERROR_RESPONSES,
    summary="Your activities over time: speed factor, months, repeated routes, bests",
)
def progress_view(
    ws: WorkspaceDep,
    params: ParamsDep,
    effort: Annotated[
        str, Query(description="efforts of the fitted band: normal (default), ...")
    ] = DEFAULT_EFFORT,
    min_climb_gain_m: float = ProgressParams().min_climb_gain_m,
) -> dict[str, Any]:
    try:
        progress_params = ProgressParams(min_climb_gain_m=min_climb_gain_m)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    view = progress(ws, params, baseline_params(effort), progress_params)
    return progress_report(view)
