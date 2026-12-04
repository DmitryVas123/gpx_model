"""Weather of a past activity (Phase 12.3, ADR-029). Reading is offline;
POST contacts the Open-Meteo archive, which the page does only after the
user confirmed what is sent."""

from typing import Any

from fastapi import APIRouter

from alpha.api import schemas
from alpha.api.context import WorkspaceDep
from alpha.api.errors import ERROR_RESPONSES
from alpha.application.weather import fetch_weather, stored_weather
from alpha.report import weather_report
from alpha.weather import fetch_hourly

router = APIRouter(tags=["weather"])


@router.get(
    "/tracks/{track_id}/weather",
    response_model=schemas.Weather,
    responses=ERROR_RESPONSES,
    summary="Stored weather of an activity and what a lookup would send (offline)",
)
def weather(track_id: int, ws: WorkspaceDep) -> dict[str, Any]:
    return weather_report(stored_weather(ws, track_id))


@router.post(
    "/tracks/{track_id}/weather",
    response_model=schemas.Weather,
    responses=ERROR_RESPONSES,
    summary="Look up the activity's weather in the Open-Meteo archive and store it",
    description=(
        "Sends a location snapped to a 0.1 degree grid (about 11 km) and the "
        "activity's UTC dates to archive-api.open-meteo.com; never the track. "
        "A stored lookup is reused unless refresh=true."
    ),
)
def look_up(track_id: int, ws: WorkspaceDep, refresh: bool = False) -> dict[str, Any]:
    return weather_report(fetch_weather(ws, track_id, fetch_hourly, refresh=refresh))
