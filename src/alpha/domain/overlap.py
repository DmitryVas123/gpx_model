"""How much two tracks follow the same line (Phase 13.3): the basis for
suggesting the planned route an activity followed.

Both lines are resampled every ``sample_spacing_m`` along each source
segment (never across a gap). A sample "follows" the other line when it lies
within ``max_distance_m`` of one of its pieces. The overlap is measured both
ways: the share of the activity on the plan, and the share of the plan that
was walked. Direction does not matter (a loop walked the other way round
follows the same plan). A local flat projection is ample at these distances.
"""

from dataclasses import dataclass

import numpy as np

from alpha.domain.geodesy import EARTH_RADIUS_M
from alpha.domain.track import FloatArray, Track


@dataclass(frozen=True)
class OverlapParams:
    max_distance_m: float = 50.0  # GPS error plus planning on a map
    sample_spacing_m: float = 25.0
    min_share: float = 0.6  # both shares at least this: a suggestion

    def __post_init__(self) -> None:
        if not (self.max_distance_m > 0 and self.sample_spacing_m > 0):
            raise ValueError("distances must be > 0")
        if not 0 < self.min_share <= 1:
            raise ValueError("min_share must be in (0, 1]")


@dataclass(frozen=True)
class Overlap:
    a_on_b: float  # share of a's length within max_distance_m of b
    b_on_a: float

    @property
    def score(self) -> float:
        """The smaller share: both lines must follow each other."""
        return min(self.a_on_b, self.b_on_a)


def _xy(track: Track, lat0: float, lon0: float) -> tuple[FloatArray, FloatArray]:
    x = EARTH_RADIUS_M * np.cos(np.radians(lat0)) * np.radians(track.lon_deg - lon0)
    y = EARTH_RADIUS_M * np.radians(track.lat_deg - lat0)
    return np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)


def _samples(
    track: Track, lat0: float, lon0: float, spacing: float
) -> list[FloatArray]:
    """Per source segment: points every ``spacing`` metres, as (n, 2)."""
    x, y = _xy(track, lat0, lon0)
    ok = np.isfinite(x) & np.isfinite(y)
    parts: list[FloatArray] = []
    for segment in np.unique(track.source_segment):
        keep = ok & (track.source_segment == segment)
        px, py = x[keep], y[keep]
        if px.size == 0:
            continue
        if px.size == 1:
            parts.append(np.column_stack([px, py]))
            continue
        along = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(px), np.diff(py)))])
        at = np.arange(0.0, along[-1] + 1e-9, spacing)
        if at[-1] < along[-1]:
            at = np.append(at, along[-1])
        parts.append(
            np.column_stack([np.interp(at, along, px), np.interp(at, along, py)])
        )
    return parts


def _within(points: FloatArray, lines: list[FloatArray], limit: float) -> np.ndarray:
    """For each point: is it within ``limit`` of any piece of ``lines``?"""
    hit = np.zeros(len(points), dtype=bool)
    for line in lines:
        if len(line) == 1:
            hit |= np.hypot(*(points - line[0]).T) <= limit
            continue
        start, end = line[:-1], line[1:]
        d = end - start
        length2 = np.maximum((d**2).sum(axis=1), 1e-12)
        for begin in range(0, len(points), 256):  # bounded memory
            p = points[begin : begin + 256, None, :]
            t = np.clip(((p - start) * d).sum(axis=2) / length2, 0.0, 1.0)
            nearest = start + t[..., None] * d
            dist = np.sqrt(((p - nearest) ** 2).sum(axis=2)).min(axis=1)
            hit[begin : begin + 256] |= dist <= limit
    return hit


def _share(a: list[FloatArray], b: list[FloatArray], limit: float) -> float:
    if not a or not b:
        return 0.0
    points = np.vstack(a)
    return float(_within(points, b, limit).mean())


def overlap(a: Track, b: Track, params: OverlapParams | None = None) -> Overlap:
    p = params or OverlapParams()
    if a.point_count == 0 or b.point_count == 0:
        return Overlap(0.0, 0.0)
    lat0 = float(np.nanmean(a.lat_deg))
    lon0 = float(np.nanmean(a.lon_deg))
    sa = _samples(a, lat0, lon0, p.sample_spacing_m)
    sb = _samples(b, lat0, lon0, p.sample_spacing_m)
    if not sa or not sb:
        return Overlap(0.0, 0.0)
    # Far apart: no work (box distance larger than the limit).
    pa, pb = np.vstack(sa), np.vstack(sb)
    gap = np.maximum(
        0.0,
        np.maximum(pa.min(axis=0) - pb.max(axis=0), pb.min(axis=0) - pa.max(axis=0)),
    )
    if float(np.hypot(*gap)) > p.max_distance_m:
        return Overlap(0.0, 0.0)
    return Overlap(_share(sa, sb, p.max_distance_m), _share(sb, sa, p.max_distance_m))
