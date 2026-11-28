"""Offline basemap around the stored tracks (Phase 9, ADR-023).

The map file is shared by all profiles, like terrain tiles, so it covers the
tracks of every profile. Boxes are snapped to whole tiles of a coarse zoom
before anything is requested: that, not the track, is what the server can
learn.

``offline_plan`` uses no network. ``fetch_basemap`` (only on explicit
request) picks a Protomaps build, reads the index to learn the exact size,
refuses if it is above the limit, and downloads.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from alpha.application.profiles import list_profiles
from alpha.application.tracks import Workspace
from alpha.basemap import (
    Box,
    ExtractError,
    ExtractPlan,
    GetBytes,
    expand,
    merge,
    plan,
    snap,
    wanted_tiles,
    write,
)

MAP_DIR = "map"
BASEMAP_FILE = "basemap.pmtiles"
INFO_FILE = "basemap.json"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL), Protomaps"
SNAP_ZOOM = 12  # boxes grow to whole zoom-12 tiles (about 10 x 7 km here)


@dataclass(frozen=True)
class OfflinePlan:
    boxes: tuple[Box, ...]
    track_count: int
    margin_m: float
    max_zoom: int
    tile_count: int  # an upper bound: tiles absent from the archive are skipped


@dataclass(frozen=True)
class BasemapResult:
    build: str
    version: str
    extract: ExtractPlan
    path: Path | None  # None: refused (too large)


def map_dir(base: Path) -> Path:
    return base / MAP_DIR


def basemap_info(base: Path) -> dict[str, object] | None:
    """What ``basemap.json`` records about the current file, if any."""
    info = map_dir(base) / INFO_FILE
    if not (map_dir(base) / BASEMAP_FILE).is_file():
        return None
    if not info.is_file():
        return {}
    data = json.loads(info.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def track_boxes(
    base: Path, margin_m: float, snap_zoom: int | None = SNAP_ZOOM
) -> tuple[list[Box], int]:
    """Merged boxes around every track of every profile (shared data such as
    the basemap and OSM paths covers all of them), and the track count.
    With ``snap_zoom`` the boxes grow to whole tiles of that zoom first."""
    boxes: list[Box] = []
    for profile in list_profiles(base):
        if not (profile.data_dir / "alpha.db").is_file():
            continue
        ws = Workspace(profile.data_dir, synthetic=profile.synthetic)
        try:
            with ws.db.transaction() as repo:
                for record in repo.list_tracks():
                    t = repo.load_track(record.id)
                    if t.point_count == 0:
                        continue
                    box = expand(
                        Box(
                            float(np.min(t.lon_deg)),
                            float(np.min(t.lat_deg)),
                            float(np.max(t.lon_deg)),
                            float(np.max(t.lat_deg)),
                        ),
                        margin_m,
                    )
                    boxes.append(box if snap_zoom is None else snap(box, snap_zoom))
        finally:
            ws.close()
    return merge(boxes), len(boxes)


def offline_plan(
    base: Path, margin_m: float = 3000.0, max_zoom: int = 15
) -> OfflinePlan:
    """Merged, snapped boxes around every track of every profile."""
    if not 0 <= margin_m <= 50_000 or not 0 <= max_zoom <= 15:
        raise ValueError("margin must be 0-50 km and max zoom 0-15")
    boxes, count = track_boxes(base, margin_m)
    merged = tuple(boxes)
    return OfflinePlan(
        merged,
        count,
        margin_m,
        max_zoom,
        len(wanted_tiles(merged, 0, max_zoom)) if merged else 0,
    )


def fetch_basemap(
    base: Path,
    offline: OfflinePlan,
    today: date,
    latest: Callable[[date], tuple[str, str]],
    source_for: Callable[[str], GetBytes],
    max_bytes: int,
    on_plan: Callable[[BasemapResult], None] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> BasemapResult:
    """Network: pick a build, read its index, download if within ``max_bytes``.
    The old file stays in place until the new one is complete."""
    if not offline.boxes:
        raise ExtractError("no stored tracks: import some before getting a map")
    build, version = latest(today)
    source = source_for(build)
    extract = plan(source, offline.boxes, offline.max_zoom)
    planned = BasemapResult(build, version, extract, None)
    if on_plan is not None:
        on_plan(planned)
    if extract.tile_bytes > max_bytes:
        return planned
    out = map_dir(base) / BASEMAP_FILE
    tiles = write(source, extract, out, progress)
    info = {
        "build": build,
        "basemap_version": version,
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tiles": tiles,
        "zooms": [extract.min_zoom, extract.max_zoom],
        "areas": len(extract.boxes),
        "attribution": ATTRIBUTION,
    }
    (map_dir(base) / INFO_FILE).write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return BasemapResult(build, version, extract, out)
