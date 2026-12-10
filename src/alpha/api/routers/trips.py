"""Trips of several days (Phase 17.3, ADR-042)."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from alpha.api import schemas
from alpha.api.context import (
    DEFAULT_EFFORT,
    ParamsDep,
    WorkspaceDep,
    baseline_params,
)
from alpha.api.errors import ERROR_RESPONSES, invalid_params
from alpha.application.trips import (
    add_day,
    create_trip,
    delete_trip,
    edit_day,
    edit_trip,
    list_trips,
    move_day,
    remove_day,
    trip_view,
)
from alpha.domain.scenarios import parse_start_time
from alpha.report import trip_ref, trip_report, trips_report

router = APIRouter(tags=["trips"])

EffortQuery = Annotated[
    str, Query(description="personal only: normal, hard, easy, or all")
]


def _start(text: str | None) -> float | None:
    if text is None or text == "":
        return None
    try:
        return parse_start_time(text)
    except ValueError as exc:
        raise invalid_params(str(exc)) from exc


@router.get(
    "/trips",
    response_model=schemas.TripList,
    responses=ERROR_RESPONSES,
    summary="Every trip with the tracks of its days",
)
def trips(ws: WorkspaceDep) -> dict[str, Any]:
    return trips_report(list_trips(ws))


@router.post(
    "/trips",
    status_code=201,
    response_model=schemas.TripRef,
    responses=ERROR_RESPONSES,
    summary="A new trip without days",
)
def create(body: schemas.TripCreate, ws: WorkspaceDep) -> dict[str, Any]:
    return trip_ref(create_trip(ws, body.name, body.first_date))


@router.get(
    "/trips/{trip_id}",
    response_model=schemas.Trip,
    responses=ERROR_RESPONSES,
    summary="Every day of a trip and the totals, estimated with the same speeds",
    description=(
        "assumptions=standard (DIN 33466) or personal (fitted; 409 if none is "
        "fitted, never the standard instead). Each day is estimated on its own."
    ),
)
def show(
    trip_id: int,
    ws: WorkspaceDep,
    params: ParamsDep,
    assumptions_source: Annotated[
        str,
        Query(alias="assumptions", pattern="^(standard|personal)$"),
    ] = "standard",
    effort: EffortQuery = DEFAULT_EFFORT,
) -> dict[str, Any]:
    view = trip_view(
        ws,
        trip_id,
        params,
        personal=assumptions_source == "personal",
        baseline_params=baseline_params(effort),
    )
    return trip_report(view)


@router.patch(
    "/trips/{trip_id}",
    response_model=schemas.TripRef,
    responses=ERROR_RESPONSES,
    summary="Rename a trip or set its first date",
)
def edit(trip_id: int, body: schemas.TripEdit, ws: WorkspaceDep) -> dict[str, Any]:
    return trip_ref(
        edit_trip(
            ws,
            trip_id,
            name=body.name,
            first_date=body.first_date,
            clear_first_date=body.clear_first_date,
        )
    )


@router.delete(
    "/trips/{trip_id}",
    response_model=schemas.TripDeletion,
    responses=ERROR_RESPONSES,
    summary="Delete a trip and its days; the tracks stay",
)
def delete(trip_id: int, ws: WorkspaceDep) -> dict[str, Any]:
    delete_trip(ws, trip_id)
    return {"trip_id": trip_id, "deleted": True}


@router.post(
    "/trips/{trip_id}/days",
    status_code=201,
    response_model=schemas.TripListItem,
    responses=ERROR_RESPONSES,
    summary="Add a day: a planned route, an activity, or both",
)
def add(trip_id: int, body: schemas.TripDayCreate, ws: WorkspaceDep) -> dict[str, Any]:
    trip = add_day(
        ws,
        trip_id,
        planned_track_id=body.planned_track_id,
        activity_track_id=body.activity_track_id,
        start_s=_start(body.start_time),
        position=body.position,
    )
    return trips_report([trip])["trips"][0]  # type: ignore[no-any-return]


@router.patch(
    "/trips/{trip_id}/days/{position}",
    response_model=schemas.TripListItem,
    responses=ERROR_RESPONSES,
    summary="Change one day",
)
def edit_one_day(
    trip_id: int, position: int, body: schemas.TripDayEdit, ws: WorkspaceDep
) -> dict[str, Any]:
    trip = edit_day(
        ws,
        trip_id,
        position,
        planned_track_id=body.planned_track_id,
        clear_plan=body.clear_plan,
        activity_track_id=body.activity_track_id,
        clear_activity=body.clear_activity,
        start_s=_start(body.start_time),
        clear_start=body.clear_start,
    )
    return trips_report([trip])["trips"][0]  # type: ignore[no-any-return]


@router.post(
    "/trips/{trip_id}/days/{position}/move",
    response_model=schemas.TripListItem,
    responses=ERROR_RESPONSES,
    summary="Move a day to another position",
)
def move(
    trip_id: int, position: int, ws: WorkspaceDep, to: Annotated[int, Query()]
) -> dict[str, Any]:
    trip = move_day(ws, trip_id, position, to)
    return trips_report([trip])["trips"][0]  # type: ignore[no-any-return]


@router.delete(
    "/trips/{trip_id}/days/{position}",
    response_model=schemas.TripListItem,
    responses=ERROR_RESPONSES,
    summary="Remove a day; its tracks stay",
)
def remove(trip_id: int, position: int, ws: WorkspaceDep) -> dict[str, Any]:
    trip = remove_day(ws, trip_id, position)
    return trips_report([trip])["trips"][0]  # type: ignore[no-any-return]
