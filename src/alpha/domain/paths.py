"""What the path is made of, as mapped in OpenStreetMap (Phase 10, ADR-025).

Each profile bin is matched to the nearest mapped way within
``PathParams.max_distance_m`` of its midpoint, in local metres. A bin is:

-   ``matched``: a way is near enough; its ``highway``, ``surface``, and
    ``tracktype`` tags are taken as mapped;
-   ``unmatched``: the OSM data covers the place but no way is near enough
    (off-trail, or a path missing from OSM);
-   ``not_covered``: the place is outside the OSM regions that were read.

Only path type and surface are read. Difficulty tags (``sac_scale``,
``trail_visibility``) are deliberately not: ALPHA does not rate routes.
These values are descriptive and never change an estimate.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from alpha.domain.geodesy import EARTH_RADIUS_M
from alpha.domain.profile import ProfileBin, cumulative_distance_m
from alpha.domain.track import FloatArray, IntArray, Track

# OSM highway values -> the categories ALPHA reports (anything else: "other").
CATEGORIES: dict[str, str] = {
    "path": "path",
    "footway": "path",
    "bridleway": "path",
    "steps": "steps",
    "track": "track",
    "cycleway": "cycleway",
    "pedestrian": "road",
    "living_street": "road",
    "residential": "road",
    "service": "road",
    "unclassified": "road",
    "tertiary": "road",
    "tertiary_link": "road",
    "secondary": "road",
    "secondary_link": "road",
    "primary": "road",
    "primary_link": "road",
    "trunk": "road",
    "road": "road",
}
PAVED = {
    "paved",
    "asphalt",
    "concrete",
    "concrete:plates",
    "concrete:lanes",
    "paving_stones",
    "sett",
    "cobblestone",
    "unhewn_cobblestone",
    "metal",
    "wood",
}
UNPAVED = {
    "unpaved",
    "compacted",
    "fine_gravel",
    "gravel",
    "pebblestone",
    "rock",
    "ground",
    "dirt",
    "earth",
    "grass",
    "grass_paver",
    "mud",
    "sand",
    "scree",
    "woodchips",
    "snow",
    "ice",
}


@dataclass(frozen=True)
class PathParams:
    """Tunable values of the path report (not part of an analysis's hash:
    the report is separate, like the drift check)."""

    max_distance_m: float = 15.0  # GPS error plus mapping error

    def __post_init__(self) -> None:
        if not 0 < self.max_distance_m <= 200:
            raise ValueError("max_distance_m must be in (0, 200]")


@dataclass(frozen=True)
class PathNetwork:
    """Way segments as columns (degrees) and the tags of each way."""

    lon1: FloatArray
    lat1: FloatArray
    lon2: FloatArray
    lat2: FloatArray
    way: IntArray  # index into the tag tuples, per segment
    highway: tuple[str, ...]
    surface: tuple[str | None, ...]
    tracktype: tuple[str | None, ...]
    # Areas the data covers: polygons as (lon, lat) rings; the first ring of
    # each polygon is its outline, further rings are holes.
    coverage: tuple[tuple[FloatArray, ...], ...] = field(default=())


@dataclass(frozen=True)
class BinPath:
    start_distance_m: float
    end_distance_m: float
    status: str  # matched | unmatched | not_covered
    highway: str | None = None
    surface: str | None = None
    tracktype: str | None = None
    offset_m: float | None = None  # distance from the bin midpoint to the way

    @property
    def length_m(self) -> float:
        return self.end_distance_m - self.start_distance_m

    @property
    def category(self) -> str | None:
        if self.highway is None:
            return None
        return CATEGORIES.get(self.highway, "other")


@dataclass(frozen=True)
class PathSummary:
    total_m: float
    matched_m: float
    unmatched_m: float
    not_covered_m: float
    by_category_m: dict[str, float]
    by_surface_group_m: dict[str, float]  # paved | unpaved | unknown
    by_surface_m: dict[str, float]  # raw surface tag as mapped ("none" absent)


def surface_group(surface: str | None) -> str:
    if surface in PAVED:
        return "paved"
    if surface in UNPAVED:
        return "unpaved"
    return "unknown"


def _ring_contains(lon: FloatArray, lat: FloatArray, ring: FloatArray) -> np.ndarray:
    """Even-odd rule for many points against one ring of shape (n, 2)."""
    inside = np.zeros(len(lon), dtype=bool)
    x1, y1 = ring[:, 0], ring[:, 1]
    x2, y2 = np.roll(x1, -1), np.roll(y1, -1)
    for a, b, c, d in zip(x1, y1, x2, y2, strict=True):
        if b == d:
            continue
        crosses = (b > lat) != (d > lat)
        x_at = (c - a) * (lat - b) / (d - b) + a
        inside ^= crosses & (lon < x_at)
    return inside


def covered(
    lon: FloatArray, lat: FloatArray, coverage: tuple[tuple[FloatArray, ...], ...]
) -> np.ndarray:
    """Points inside any coverage polygon (outside its holes)."""
    result = np.zeros(len(lon), dtype=bool)
    for polygon in coverage:
        if not polygon:
            continue
        inside = _ring_contains(lon, lat, polygon[0])
        for hole in polygon[1:]:
            inside &= ~_ring_contains(lon, lat, hole)
        result |= inside
    return result


def _positions(
    track: Track, distances: FloatArray, min_step_m: float
) -> tuple[FloatArray, FloatArray]:
    """Lon/lat at distances along the profile axis (linear between points)."""
    axis = cumulative_distance_m(track, min_step_m)
    order = np.unique(axis, return_index=True)[1]
    lon = np.interp(distances, axis[order], track.lon_deg[order])
    lat = np.interp(distances, axis[order], track.lat_deg[order])
    return lon, lat


def match_bins(
    track: Track,
    bins: tuple[ProfileBin, ...],
    network: PathNetwork,
    params: PathParams | None = None,
    min_step_m: float = 0.0,
) -> tuple[BinPath, ...]:
    """The nearest mapped way for each profile bin (see the module doc)."""
    p = params or PathParams()
    if not bins or track.point_count < 2:
        return ()
    mids = np.array([(b.start_distance_m + b.end_distance_m) / 2 for b in bins])
    lon, lat = _positions(track, mids, min_step_m)
    inside = (
        covered(lon, lat, network.coverage)
        if network.coverage
        else np.ones(len(lon), dtype=bool)
    )

    lat0 = math.radians(float(np.mean(lat)))
    lon0 = float(np.mean(lon))
    kx = EARTH_RADIUS_M * math.cos(lat0) * math.pi / 180
    ky = EARTH_RADIUS_M * math.pi / 180
    px, py = (lon - lon0) * kx, lat * ky
    ax, ay = (network.lon1 - lon0) * kx, network.lat1 * ky
    bx, by = (network.lon2 - lon0) * kx, network.lat2 * ky
    # Only segments near the track can match.
    margin = p.max_distance_m
    near = (
        (np.maximum(ax, bx) >= px.min() - margin)
        & (np.minimum(ax, bx) <= px.max() + margin)
        & (np.maximum(ay, by) >= py.min() - margin)
        & (np.minimum(ay, by) <= py.max() + margin)
    )
    ax, ay, bx, by, way = ax[near], ay[near], bx[near], by[near], network.way[near]

    out = []
    for k, b in enumerate(bins):
        if not inside[k]:
            out.append(BinPath(b.start_distance_m, b.end_distance_m, "not_covered"))
            continue
        best = math.inf
        best_way = -1
        if len(ax):
            dx, dy = bx - ax, by - ay
            length2 = dx * dx + dy * dy
            t = np.where(
                length2 > 0,
                ((px[k] - ax) * dx + (py[k] - ay) * dy)
                / np.where(length2 > 0, length2, 1),
                0.0,
            )
            t = np.clip(t, 0.0, 1.0)
            d = np.hypot(ax + t * dx - px[k], ay + t * dy - py[k])
            i = int(np.argmin(d))
            best, best_way = float(d[i]), int(way[i])
        if best <= p.max_distance_m:
            out.append(
                BinPath(
                    b.start_distance_m,
                    b.end_distance_m,
                    "matched",
                    network.highway[best_way],
                    network.surface[best_way],
                    network.tracktype[best_way],
                    best,
                )
            )
        else:
            out.append(BinPath(b.start_distance_m, b.end_distance_m, "unmatched"))
    return tuple(out)


def summarize(
    bins: tuple[BinPath, ...], start_m: float = 0.0, end_m: float = math.inf
) -> PathSummary:
    """Distances (m) by status, category, and surface for the part of the
    track between ``start_m`` and ``end_m`` (bins split proportionally)."""
    totals = {"matched": 0.0, "unmatched": 0.0, "not_covered": 0.0}
    category: dict[str, float] = {}
    group: dict[str, float] = {}
    surface: dict[str, float] = {}
    for b in bins:
        part = max(0.0, min(b.end_distance_m, end_m) - max(b.start_distance_m, start_m))
        if part <= 0:
            continue
        totals[b.status] += part
        if b.status == "matched":
            c = b.category or "other"
            category[c] = category.get(c, 0.0) + part
            g = surface_group(b.surface)
            group[g] = group.get(g, 0.0) + part
            s = b.surface or "none"
            surface[s] = surface.get(s, 0.0) + part
    return PathSummary(
        sum(totals.values()),
        totals["matched"],
        totals["unmatched"],
        totals["not_covered"],
        dict(sorted(category.items(), key=lambda kv: -kv[1])),
        dict(sorted(group.items(), key=lambda kv: -kv[1])),
        dict(sorted(surface.items(), key=lambda kv: -kv[1])),
    )


@dataclass(frozen=True)
class PathDifference:
    """Distance of one path type or surface group on A and on B."""

    key: str
    a_m: float
    b_m: float

    @property
    def delta_m(self) -> float:
        return self.b_m - self.a_m


@dataclass(frozen=True)
class PathComparison:
    """B against A, both matched against the same OSM data."""

    a: PathSummary
    b: PathSummary
    by_category: tuple[PathDifference, ...]
    by_surface_group: tuple[PathDifference, ...]


def _differences(
    a: dict[str, float], b: dict[str, float]
) -> tuple[PathDifference, ...]:
    rows = [PathDifference(k, a.get(k, 0.0), b.get(k, 0.0)) for k in set(a) | set(b)]
    return tuple(sorted(rows, key=lambda r: (-max(r.a_m, r.b_m), r.key)))


def compare_paths(a: PathSummary, b: PathSummary) -> PathComparison:
    """Path types and surface groups of B against A, largest first.

    A type that does not occur on one track's matched bins counts 0 m there.
    Parts that are unmatched or outside the data stay in ``a`` and ``b``
    (``unmatched_m``, ``not_covered_m``), so a reader can see when a 0 m
    only means "not covered"."""
    return PathComparison(
        a,
        b,
        _differences(a.by_category_m, b.by_category_m),
        _differences(a.by_surface_group_m, b.by_surface_group_m),
    )
