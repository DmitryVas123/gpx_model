"""Track geometry for drawing on a map (Phase 9, ADR-022).

The path is simplified per source segment with Douglas-Peucker in local
metres: a point is kept if leaving it out would move the drawn line by more
than ``tolerance_m``. Every kept point carries the distance along the track
from the profile axis (jitter-filtered, ADR-010), so a position on the map
and a position on the elevation profile refer to the same place.

This is for display only. It never changes an analysis, and its points
appear in no report except the geometry report for the local page
(DATA_MODEL.md §6.2).
"""

from dataclasses import dataclass

import numpy as np

from alpha.domain.geodesy import local_xyz_m
from alpha.domain.profile import cumulative_distance_m
from alpha.domain.track import FloatArray, IntArray, Track


@dataclass(frozen=True)
class GeometryPart:
    """One source segment, simplified. Equal-length columns."""

    lat_deg: FloatArray
    lon_deg: FloatArray
    distance_m: FloatArray  # along the profile axis


@dataclass(frozen=True)
class TrackGeometry:
    parts: tuple[GeometryPart, ...]
    tolerance_m: float
    point_count_raw: int

    @property
    def point_count(self) -> int:
        return sum(len(p.lat_deg) for p in self.parts)


def track_geometry(
    track: Track, tolerance_m: float = 2.0, min_step_m: float = 0.0
) -> TrackGeometry:
    """Simplified geometry. ``min_step_m`` must be the analysis's
    ``distance_min_step_m`` so the distances match its profile."""
    if not tolerance_m >= 0:
        raise ValueError("tolerance_m must be >= 0")
    if track.point_count == 0:
        return TrackGeometry((), tolerance_m, 0)
    distance = cumulative_distance_m(track, min_step_m)
    x, y, _ = local_xyz_m(track)
    parts = []
    for segment in np.unique(track.source_segment):
        idx = np.flatnonzero(track.source_segment == segment)
        keep = idx[_douglas_peucker(x[idx], y[idx], tolerance_m)]
        parts.append(
            GeometryPart(
                np.asarray(track.lat_deg[keep]),
                np.asarray(track.lon_deg[keep]),
                np.asarray(distance[keep]),
            )
        )
    return TrackGeometry(tuple(parts), tolerance_m, track.point_count)


def _douglas_peucker(x: FloatArray, y: FloatArray, tolerance_m: float) -> IntArray:
    """Indices of the points to keep (always the first and the last)."""
    n = len(x)
    if n <= 2:
        return np.arange(n, dtype=np.int32)
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        start, end = stack.pop()
        if end - start < 2:
            continue
        dx, dy = x[end] - x[start], y[end] - y[start]
        px, py = x[start + 1 : end] - x[start], y[start + 1 : end] - y[start]
        length = np.hypot(dx, dy)
        # A loop back to its start: the distance to that point instead.
        offset = np.hypot(px, py) if length == 0 else np.abs(dx * py - dy * px) / length
        i = int(np.argmax(offset))
        if offset[i] > tolerance_m:
            mid = start + 1 + i
            keep[mid] = True
            stack += [(start, mid), (mid, end)]
    return np.flatnonzero(keep).astype(np.int32)


@dataclass(frozen=True)
class RoutePosition:
    """A place on the track at a distance along the profile axis."""

    distance_m: float
    lat_deg: float
    lon_deg: float
    ele_m: float | None  # recorded elevation there; None when missing


def positions_at(
    track: Track, distances_m: tuple[float, ...], min_step_m: float = 0.0
) -> tuple[RoutePosition, ...]:
    """Positions at distances along the profile axis (Phase 14.5).

    ``min_step_m`` must be the analysis's ``distance_min_step_m``, so a
    distance of the profile and the timeline finds the same place. Between
    two points the position is interpolated linearly (steps are metres
    long). Distances outside the track are clamped to its ends; a step never
    spans two source segments, because no distance accrues across them.
    """
    if track.point_count == 0:
        return ()
    distance = cumulative_distance_m(track, min_step_m)
    total = float(distance[-1])
    out = []
    for d in distances_m:
        target = min(max(float(d), 0.0), total)
        i = int(np.searchsorted(distance, target, side="left"))
        if i == 0:
            j, f = 0, 0.0
        else:
            j = i - 1
            span = float(distance[i] - distance[j])
            f = (target - float(distance[j])) / span if span > 0 else 1.0
        k = min(j + 1, track.point_count - 1)
        lat = float(track.lat_deg[j] + f * (track.lat_deg[k] - track.lat_deg[j]))
        lon = float(track.lon_deg[j] + f * (track.lon_deg[k] - track.lon_deg[j]))
        e0, e1 = float(track.ele_raw_m[j]), float(track.ele_raw_m[k])
        if np.isfinite(e0) and np.isfinite(e1):
            ele: float | None = e0 + f * (e1 - e0)
        elif np.isfinite(e0) or np.isfinite(e1):
            ele = e0 if np.isfinite(e0) else e1
        else:
            ele = None
        out.append(RoutePosition(target, lat, lon, ele))
    return tuple(out)
