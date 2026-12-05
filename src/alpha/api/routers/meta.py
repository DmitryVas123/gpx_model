"""The local page, the health check, local profiles (ADR-021), and the
offline basemap (ADR-022)."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import FileResponse

from alpha import __version__
from alpha.api import schemas
from alpha.api.context import ContextDep
from alpha.api.errors import ERROR_RESPONSES, ApiError
from alpha.application.basemap import ATTRIBUTION, BASEMAP_FILE, basemap_info, map_dir
from alpha.application.paths import osm_data_available
from alpha.application.profiles import list_profiles
from alpha.report import profiles_report

STATIC = Path(__file__).resolve().parents[1] / "static"

router = APIRouter()


@router.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", media_type="text/html")


@router.get("/health", tags=["meta"], response_model=schemas.Health)
def health(context: ContextDep) -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "profile": context.profile.name,
        "synthetic_data": context.profile.synthetic,
        "osm_data": osm_data_available(context.base_dir),
    }


@router.get("/profiles", tags=["meta"], response_model=schemas.Profiles)
def profiles(context: ContextDep) -> dict[str, Any]:
    return profiles_report(list_profiles(context.base_dir), context.profile)


@router.put(
    "/profile",
    tags=["meta"],
    response_model=schemas.Profiles,
    responses=ERROR_RESPONSES,
    summary="Switch the active local profile (create profiles with the CLI)",
)
def select_profile(
    selection: schemas.ProfileSelection, context: ContextDep
) -> dict[str, Any]:
    context.switch_profile(selection.name)
    return profiles_report(list_profiles(context.base_dir), context.profile)


def _basemap(context: ContextDep) -> Path:
    # Shared by all profiles, like the terrain tiles: it holds no personal data.
    return map_dir(context.base_dir) / BASEMAP_FILE


@router.get("/map/info", tags=["meta"], response_model=schemas.MapInfo)
def map_info(context: ContextDep) -> dict[str, Any]:
    info = basemap_info(context.base_dir)
    build = None if info is None else info.get("build")
    return {
        "basemap": info is not None,
        "attribution": ATTRIBUTION,
        "build": build if isinstance(build, str) else None,
    }


@router.get("/map/basemap.pmtiles", include_in_schema=False)
def basemap(context: ContextDep) -> FileResponse:
    """The offline basemap, read by the page with HTTP range requests."""
    path = _basemap(context)
    if not path.is_file():
        raise ApiError(
            404, "BASEMAP_MISSING", "no offline basemap; see 'alpha get-map'"
        )
    return FileResponse(path, media_type="application/octet-stream")
