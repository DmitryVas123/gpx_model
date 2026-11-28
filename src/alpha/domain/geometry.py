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
