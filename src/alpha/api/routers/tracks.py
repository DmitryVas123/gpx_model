"""Importing, listing, showing, editing, and deleting stored tracks."""

from typing import Any

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from alpha.api import schemas
from alpha.api.context import ContextDep, ParamsDep, WorkspaceDep
from alpha.api.errors import ERROR_RESPONSES, ApiError, invalid_params
from alpha.application.alternatives import compare_alternatives
from alpha.application.check import check_data
from alpha.application.climbs import climbs_of
from alpha.application.pacing import pacing_of
from alpha.application.paths import path_comparison, path_view
from alpha.application.plans import suggest_activities, suggest_plans
from alpha.application.same_line import same_line_of
from alpha.application.tracks import (
    delete_source_of_track,
    edit_track,
    geometry_of,
    import_file,
    list_tracks,
    profile_previews,
    show_track,
)
from alpha.domain.line_comparison import LineComparisonParams
from alpha.domain.pacing import PacingParams
from alpha.domain.paths import PathParams
from alpha.gpx.reader import DEFAULT_MAX_BYTES
from alpha.report import (
    activity_suggestions_report,
    alternatives_report,
    climbs_report,
    data_check_report,
    geometry_report,
    list_item_report,
    pacing_report,
    path_comparison_report,
    path_report,
    plan_suggestions_report,
    previews_report,
    record_report,
    same_line_report,
    stored_track_ref,
    stored_track_report,
)

router = APIRouter(tags=["tracks"])


@router.post(
    "/files",
    response_model=schemas.ImportResult,
    responses={**ERROR_RESPONSES, 201: {"model": schemas.ImportResult}},
    summary="Import a GPX or FIT file (raw body); idempotent by SHA-256",
)
async def upload(
    request: Request,
    response: Response,
    ws: WorkspaceDep,
    filename: str = "upload.gpx",
) -> dict[str, Any]:
    declared = request.headers.get("content-length")
    if (
        declared is not None
        and declared.isdigit()
        and int(declared) > DEFAULT_MAX_BYTES
    ):
        raise ApiError(413, "FILE_TOO_LARGE", f"limit is {DEFAULT_MAX_BYTES} bytes")
    data = await request.body()
    outcome = await run_in_threadpool(import_file, ws, filename, data)
    response.status_code = 201 if outcome.created else 200
    return {
        "created": outcome.created,
        "source_file": {
            "id": outcome.source.id,
            "sha256": outcome.source.sha256,
            "original_filename": outcome.source.original_filename,
            "size_bytes": outcome.source.size_bytes,
        },
        "tracks": [record_report(r) for r in outcome.tracks],
        "likely_duplicates": [
            {
                "track_id": d.track_id,
                "of_track_id": d.of_track_id,
                "start_difference_s": round(d.start_difference_s),
                "length_difference": round(d.length_difference, 4),
            }
            for d in outcome.likely_duplicates
        ],
    }


@router.get(
    "/tracks/{track_id}/plan-suggestions",
    response_model=schemas.PlanSuggestions,
    responses=ERROR_RESPONSES,
    summary="Planned routes this activity seems to have followed (nothing is linked)",
)
def plan_suggestions(track_id: int, ws: WorkspaceDep) -> dict[str, Any]:
    return plan_suggestions_report(suggest_plans(ws, track_id))


@router.get(
    "/tracks/{track_id}/activity-suggestions",
    response_model=schemas.ActivitySuggestions,
    responses=ERROR_RESPONSES,
    summary="Activities that seem to have followed this plan (nothing is linked)",
)
def activity_suggestions(track_id: int, ws: WorkspaceDep) -> dict[str, Any]:
    return activity_suggestions_report(suggest_activities(ws, track_id))


@router.get(
    "/tracks/{track_id}/pacing",
    response_model=schemas.Pacing,
    responses=ERROR_RESPONSES,
    summary="Pace by gradient band and along the way (ADR-033); descriptive",
)
def track_pacing(
    track_id: int, ws: WorkspaceDep, params: ParamsDep, parts: int = 3
) -> dict[str, Any]:
    try:
        pacing_params = PacingParams(parts=parts)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    return pacing_report(pacing_of(ws, track_id, params, pacing_params))


@router.get(
    "/tracks/{track_id}/same-line",
    response_model=schemas.SameLine,
    responses=ERROR_RESPONSES,
    summary="This activity and the walks of its line, stretch by stretch "
    "(ADR-034); descriptive",
)
def track_same_line(
    track_id: int, ws: WorkspaceDep, params: ParamsDep, stretches: int = 5
) -> dict[str, Any]:
    try:
        line_params = LineComparisonParams(stretches=stretches)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    return same_line_report(same_line_of(ws, track_id, params, line_params))


@router.get(
    "/tracks/{track_id}/climbs",
    response_model=schemas.Climbs,
    responses=ERROR_RESPONSES,
    summary="Each uphill climb and every walk up the same climb (ADR-040); descriptive",
)
def track_climbs(track_id: int, ws: WorkspaceDep, params: ParamsDep) -> dict[str, Any]:
    return climbs_report(climbs_of(ws, track_id, params))


@router.get(
    "/alternatives",
    response_model=schemas.Alternatives,
    responses=ERROR_RESPONSES,
    summary="Two to four tracks side by side (Phase 14.3); not ranked",
)
def alternatives(
    ids: str, context: ContextDep, ws: WorkspaceDep, params: ParamsDep
) -> dict[str, Any]:
    try:
        track_ids = [int(x) for x in ids.split(",") if x.strip()]
    except ValueError as exc:
        raise invalid_params("ids: comma-separated track IDs") from exc
    return alternatives_report(
        compare_alternatives(ws, context.base_dir, track_ids, params)
    )


@router.get(
    "/data-check",
    response_model=schemas.DataCheck,
    summary="What to check in the stored tracks (warnings, guesses, duplicates, "
    "activities not noted yet)",
)
def data_check(ws: WorkspaceDep) -> dict[str, Any]:
    return data_check_report(check_data(ws))


@router.get("/tracks", response_model=list[schemas.TrackListItem])
def tracks(ws: WorkspaceDep) -> list[dict[str, Any]]:
    return [
        list_item_report(i.record, i.summary, i.dem_datasets) for i in list_tracks(ws)
    ]


@router.get(
    "/tracks/{track_id}",
    response_model=schemas.TrackAnalysis,
    responses=ERROR_RESPONSES,
    summary="Full analysis of a stored track",
)
def track(track_id: int, ws: WorkspaceDep, params: ParamsDep) -> dict[str, Any]:
    return stored_track_report(show_track(ws, track_id, params))


@router.get(
    "/tracks/{track_id}/geometry",
    response_model=schemas.TrackGeometry,
    responses=ERROR_RESPONSES,
    summary="Simplified coordinates for the local map (ADR-022)",
    description=(
        "The only response with coordinates. For the page on this computer; "
        "never logged. tolerance_m: how far the drawn line may deviate."
    ),
)
def geometry(
    track_id: int,
    ws: WorkspaceDep,
    params: ParamsDep,
    tolerance_m: float = 2.0,
) -> dict[str, Any]:
    if not 0 <= tolerance_m <= 100:
        raise invalid_params("tolerance_m must be between 0 and 100")
    view = geometry_of(ws, track_id, params, tolerance_m)
    r = view.record
    return geometry_report(
        stored_track_ref(r.id, r.source_filename, r.planned_track_id), view.geometry
    )


@router.get(
    "/tracks/{track_id}/paths",
    response_model=schemas.TrackPaths,
    responses=ERROR_RESPONSES,
    summary="Path type and surface as mapped in OpenStreetMap (ADR-025)",
)
def paths(
    track_id: int,
    context: ContextDep,
    ws: WorkspaceDep,
    params: ParamsDep,
    max_distance_m: float = PathParams().max_distance_m,
) -> dict[str, Any]:
    try:
        path_params = PathParams(max_distance_m=max_distance_m)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    view = path_view(ws, context.base_dir, track_id, params, path_params)
    r = view.record
    return path_report(
        stored_track_ref(r.id, r.source_filename, r.planned_track_id), view
    )


@router.get(
    "/comparisons/paths",
    response_model=schemas.PathComparison,
    responses=ERROR_RESPONSES,
    summary="Path type and surface of track b against track a (ADR-025)",
)
def compare_paths(
    a: int,
    b: int,
    context: ContextDep,
    ws: WorkspaceDep,
    params: ParamsDep,
    max_distance_m: float = PathParams().max_distance_m,
) -> dict[str, Any]:
    try:
        path_params = PathParams(max_distance_m=max_distance_m)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    view = path_comparison(ws, context.base_dir, a, b, params, path_params)
    ra, rb = view.a.record, view.b.record
    return path_comparison_report(
        stored_track_ref(ra.id, ra.source_filename, ra.planned_track_id),
        stored_track_ref(rb.id, rb.source_filename, rb.planned_track_id),
        view,
    )


@router.patch(
    "/tracks/{track_id}",
    response_model=schemas.TrackRecord,
    responses=ERROR_RESPONSES,
    summary="Correct kind or elevation source, link to a plan, or set effort",
)
def edit(track_id: int, body: schemas.TrackEdit, ws: WorkspaceDep) -> dict[str, Any]:
    record = edit_track(
        ws,
        track_id,
        kind=body.kind,
        elevation_source=body.elevation_source,
        planned_track_id=body.planned_track_id,
        clear_planned_track=body.clear_planned_track,
        effort=body.effort,
        clear_effort=body.clear_effort,
        conditions=body.conditions,
        equipment=body.equipment,
        return_way=body.return_way,
        return_track_id=body.return_track_id,
        clear_return=body.clear_return,
    )
    return record_report(record)


@router.delete(
    "/tracks/{track_id}/source-file",
    response_model=schemas.Deletion,
    responses=ERROR_RESPONSES,
    summary="Delete the GPX file containing this track, with all its tracks",
)
def delete(track_id: int, ws: WorkspaceDep, dry_run: bool = False) -> dict[str, Any]:
    plan = delete_source_of_track(ws, track_id, confirm=not dry_run)
    return {
        "source_file_id": plan.source_file_id,
        "source_filename": plan.source_filename,
        "tracks": [record_report(r) for r in plan.tracks],
        "deleted": plan.deleted,
    }


@router.get(
    "/previews",
    response_model=schemas.Previews,
    responses=ERROR_RESPONSES,
    summary="Small elevation profiles of all tracks, for the track list",
)
def previews(ws: WorkspaceDep, params: ParamsDep, points: int = 40) -> dict[str, Any]:
    try:
        items = profile_previews(ws, params, points)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc
    return previews_report(items, points, params.elevation)
