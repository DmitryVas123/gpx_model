"""Path type and surface from OpenStreetMap (Phase 10, ADR-025).

``offline_osm_plan`` uses no network. ``fetch_osm`` (only on explicit
request) reads the Geofabrik index, picks the smallest regions covering the
areas around the tracks (or the regions the user names), refuses above a
size limit, downloads and verifies them, and builds a small cache of the
mapped ways near the tracks. ``path_view`` and ``path_comparison`` then
work offline.

The OSM data is shared by all profiles, like terrain tiles and the basemap.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alpha.application.basemap import track_boxes
from alpha.application.tracks import Workspace, analysis_for, require_track
from alpha.basemap import Box
from alpha.domain.analysis import AnalysisParams
from alpha.domain.climbs import ClimbSection
from alpha.domain.paths import (
    BinPath,
    PathComparison,
    PathNetwork,
    PathParams,
    PathSummary,
    compare_paths,
    match_bins,
    summarize,
)
from alpha.osm import (
    Region,
    covering,
    has_cache,
    load,
    read_ways,
    regions_from_index,
    save,
)
from alpha.persistence import TrackRecord

OSM_DIR = "osm"
FILES_DIR = "files"
MARGIN_M = 500.0  # ways kept around each track
ATTRIBUTION = "© OpenStreetMap contributors (ODbL), via Geofabrik"


class OsmDataMissingError(Exception):
    """No OSM path data yet: run 'alpha get-osm'."""


@dataclass(frozen=True)
class OfflineOsmPlan:
    boxes: tuple[Box, ...]
    track_count: int


@dataclass(frozen=True)
class OsmResult:
    regions: tuple[Region, ...]
    sizes: tuple[int, ...]  # bytes, per region
    downloaded: bool  # False: refused (too large)
    ways: int = 0
    segments: int = 0


@dataclass(frozen=True)
class PathView:
    record: TrackRecord
    bins: tuple[BinPath, ...]
    total: PathSummary
    sections: tuple[tuple[ClimbSection, PathSummary], ...]
    source: dict[str, Any]  # regions and dates of the OSM data
    params: PathParams


@dataclass(frozen=True)
class PathComparisonView:
    a: PathView
    b: PathView
    comparison: PathComparison


def osm_dir(base: Path) -> Path:
    return base / OSM_DIR


def osm_data_available(base: Path) -> bool:
    """Path data is stored (``alpha get-osm --yes`` ran); nothing is loaded."""
    return has_cache(osm_dir(base))


def offline_osm_plan(base: Path) -> OfflineOsmPlan:
    boxes, count = track_boxes(base, MARGIN_M, snap_zoom=None)
    return OfflineOsmPlan(tuple(boxes), count)


def fetch_osm(
    base: Path,
    plan: OfflineOsmPlan,
    index: Callable[[], dict[str, Any]],
    size: Callable[[str], int],
    download: Callable[[str, Path], tuple[Path, str]],
    max_bytes: int,
    region_ids: tuple[str, ...] = (),
    on_plan: Callable[[OsmResult], None] | None = None,
) -> OsmResult:
    """Network: choose regions, check sizes, download, build the cache."""
    if not plan.boxes:
        raise ValueError("no stored tracks: import some before getting OSM data")
    regions = regions_from_index(index())
    if region_ids:
        by_id = {r.id: r for r in regions}
        unknown = [r for r in region_ids if r not in by_id]
        if unknown:
            raise ValueError(f"unknown Geofabrik region(s): {', '.join(unknown)}")
        chosen = tuple(by_id[r] for r in region_ids)
    else:
        chosen = tuple(covering(regions, list(plan.boxes)))
    sizes = tuple(size(r.pbf_url) for r in chosen)
    planned = OsmResult(chosen, sizes, downloaded=False)
    if on_plan is not None:
        on_plan(planned)
    if sum(sizes) > max_bytes:
        return planned
    files = osm_dir(base) / FILES_DIR
    paths, sums = [], []
    for region in chosen:
        path, md5 = download(region.pbf_url, files)
        paths.append(path)
        sums.append(md5)
    network = read_ways(paths, list(plan.boxes))
    network = PathNetwork(
        network.lon1,
        network.lat1,
        network.lon2,
        network.lat2,
        network.way,
        network.highway,
        network.surface,
        network.tracktype,
        tuple(polygon for r in chosen for polygon in r.polygons),
    )
    info = {
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "regions": [
            {"id": r.id, "name": r.name, "md5": m}
            for r, m in zip(chosen, sums, strict=True)
        ],
        "areas": len(plan.boxes),
        "margin_m": MARGIN_M,
        "attribution": ATTRIBUTION,
    }
    save(network, osm_dir(base), info)
    return OsmResult(
        chosen,
        sizes,
        downloaded=True,
        ways=len(network.highway),
        segments=len(network.way),
    )


def path_view(
    ws: Workspace,
    base: Path,
    track_id: int,
    params: AnalysisParams | None = None,
    path_params: PathParams | None = None,
) -> PathView:
    """Path type and surface along a stored track, from the local cache."""
    network, source = _cached(base)
    return _view(ws, network, source, track_id, params, path_params)


def path_comparison(
    ws: Workspace,
    base: Path,
    a: int,
    b: int,
    params: AnalysisParams | None = None,
    path_params: PathParams | None = None,
) -> PathComparisonView:
    """Path type and surface of track B against track A (e.g. plan and
    activity), both matched against the same local cache."""
    network, source = _cached(base)
    va = _view(ws, network, source, a, params, path_params)
    vb = _view(ws, network, source, b, params, path_params)
    return PathComparisonView(va, vb, compare_paths(va.total, vb.total))


def _cached(base: Path) -> tuple[PathNetwork, dict[str, Any]]:
    cached = load(osm_dir(base))
    if cached is None:
        raise OsmDataMissingError("no OSM path data yet; run 'alpha get-osm'")
    return cached


def _view(
    ws: Workspace,
    network: PathNetwork,
    source: dict[str, Any],
    track_id: int,
    params: AnalysisParams | None,
    path_params: PathParams | None,
) -> PathView:
    p = params or AnalysisParams()
    pp = path_params or PathParams()
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        track, analysis = analysis_for(repo, track_id, p)
    bins = match_bins(track, analysis.profile, network, pp, p.distance_min_step_m)
    sections = tuple(
        (c, summarize(bins, c.start_distance_m, c.end_distance_m))
        for c in analysis.climbs
    )
    return PathView(record, bins, summarize(bins), sections, source, pp)
