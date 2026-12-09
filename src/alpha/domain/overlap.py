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
    # A plan's timeline point counts as passed within this distance of an
    # activity point (Phase 15.10): plan points sit on the drawn line, the
    # recording a few metres off it, at its own point spacing.
    point_distance_m: float = 100.0
    # Between two passes the activity covers at least this share of the
    # plan's distance between the points: the end of a round trip is not
    # "passed" at the start (Phase 15.10).
    min_along_share: float = 0.5

    def __post_init__(self) -> None:
        if not (
            self.max_distance_m > 0
            and self.sample_spacing_m > 0
            and self.point_distance_m > 0
        ):
            raise ValueError("distances must be > 0")
        if not 0 < self.min_share <= 1:
            raise ValueError("min_share must be in (0, 1]")
        if not 0 <= self.min_along_share <= 1:
            raise ValueError("min_along_share must be in [0, 1]")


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


def sample_positions(track: Track, spacing: float) -> tuple[FloatArray, FloatArray]:
    """The samples ``overlap`` uses (projected on the track's own centre), as
    latitude and longitude in degrees; empty without points."""
    if track.point_count == 0:
        empty = np.zeros(0, dtype=np.float64)
        return empty, empty
    lat0 = float(np.nanmean(track.lat_deg))
    lon0 = float(np.nanmean(track.lon_deg))
    parts = _samples(track, lat0, lon0, spacing)
    if not parts:
        empty = np.zeros(0, dtype=np.float64)
        return empty, empty
    xy = np.vstack(parts)
    lat = lat0 + np.degrees(xy[:, 1] / EARTH_RADIUS_M)
    lon = lon0 + np.degrees(xy[:, 0] / (EARTH_RADIUS_M * np.cos(np.radians(lat0))))
    return lat, lon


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


def _both_samples(
    a: Track, b: Track, p: OverlapParams
) -> tuple[list[FloatArray], list[FloatArray]] | None:
    """Samples of both lines in one projection; None when they cannot meet."""
    if a.point_count == 0 or b.point_count == 0:
        return None
    lat0 = float(np.nanmean(a.lat_deg))
    lon0 = float(np.nanmean(a.lon_deg))
    sa = _samples(a, lat0, lon0, p.sample_spacing_m)
    sb = _samples(b, lat0, lon0, p.sample_spacing_m)
    if not sa or not sb:
        return None
    # Far apart: no work (box distance larger than the limit).
    pa, pb = np.vstack(sa), np.vstack(sb)
    gap = np.maximum(
        0.0,
        np.maximum(pa.min(axis=0) - pb.max(axis=0), pb.min(axis=0) - pa.max(axis=0)),
    )
    if float(np.hypot(*gap)) > p.max_distance_m:
        return None
    return sa, sb


def overlap(a: Track, b: Track, params: OverlapParams | None = None) -> Overlap:
    p = params or OverlapParams()
    both = _both_samples(a, b, p)
    if both is None:
        return Overlap(0.0, 0.0)
    sa, sb = both
    return Overlap(_share(sa, sb, p.max_distance_m), _share(sb, sa, p.max_distance_m))


def _doubled_share(points: FloatArray, p: OverlapParams) -> float:
    """Share of samples within reach of a part of the same line that is more
    than twice the reach away along it (walked twice, as an out-and-back)."""
    apart = int(np.ceil(2 * p.max_distance_m / p.sample_spacing_m)) + 1
    index = np.arange(len(points))
    doubled = np.zeros(len(points), dtype=bool)
    for begin in range(0, len(points), 256):  # bounded memory
        chunk = points[begin : begin + 256]
        d = np.hypot(*(chunk[:, None, :] - points[None, :, :]).T).T
        far = np.abs(index[begin : begin + 256, None] - index[None, :]) > apart
        doubled[begin : begin + 256] = ((d <= p.max_distance_m) & far).any(axis=1)
    return float(doubled.mean()) if len(points) else 0.0


def same_direction(
    a: Track,
    b: Track,
    params: OverlapParams | None = None,
    *,
    share: float = 0.7,
    min_steps: int = 4,
) -> bool | None:
    """Does ``a`` follow ``b`` in the same direction? ``None``: unclear (too
    little in common, or both ways along the same line, as an out-and-back).

    Each sample of ``a`` within reach of ``b`` takes the position of its
    nearest sample of ``b`` (in walking order, source segments in order).
    At least ``share`` of the ``min_steps`` or more steps between those
    positions must go the same way. A loop started elsewhere wraps once,
    which costs one step; a line walked both ways stays unclear.
    """
    p = params or OverlapParams()
    both = _both_samples(a, b, p)
    if both is None:
        return None
    pa, pb = np.vstack(both[0]), np.vstack(both[1])
    if _doubled_share(pb, p) > 1 - share:
        return None  # b runs along itself (out-and-back): either way fits
    nearest = np.empty(len(pa), dtype=np.int64)
    distance = np.empty(len(pa), dtype=np.float64)
    for begin in range(0, len(pa), 256):  # bounded memory
        d = np.hypot(*(pa[begin : begin + 256, None, :] - pb[None, :, :]).T).T
        nearest[begin : begin + 256] = d.argmin(axis=1)
        distance[begin : begin + 256] = d.min(axis=1)
    steps = np.diff(nearest[distance <= p.max_distance_m])
    forward, backward = int((steps > 0).sum()), int((steps < 0).sum())
    moved = forward + backward
    if moved < min_steps:
        return None
    if forward >= share * moved:
        return True
    if backward >= share * moved:
        return False
    return None


@dataclass(frozen=True)
class Passage:
    index: int  # point of the track nearest to the place, on its first pass
    offset_m: float  # straight-line distance between the two


def first_passes(
    track: Track,
    places: tuple[tuple[float, float], ...],
    max_distance_m: float,
    min_along_m: tuple[float, ...] | None = None,
) -> tuple[Passage | None, ...]:
    """Where ``track`` passes each place (lat, lon), in order (Phase 15.10).

    For each place, the search starts where the activity has covered
    ``min_along_m[k]`` metres since the previous place's passage (0 if not
    given, less ``max_distance_m``); the first run of points within
    ``max_distance_m`` is the pass, and its nearest point is taken. So the
    start and the end of a round trip, or a top passed twice, are told apart
    by their order. Distance along the activity is not counted across
    source-segment boundaries.
    None: not passed (the search for the next place continues from the
    last passage).
    """
    if track.point_count == 0:
        return tuple(None for _ in places)
    lat0 = float(np.mean(track.lat_deg))
    lon0 = float(np.mean(track.lon_deg))
    x, y = _xy(track, lat0, lon0)
    step = np.hypot(np.diff(x), np.diff(y))
    step[np.diff(track.source_segment) != 0] = 0.0
    along = np.concatenate([[0.0], np.cumsum(step)])
    scale = EARTH_RADIUS_M * np.cos(np.radians(lat0))
    out: list[Passage | None] = []
    last = 0
    for k, (lat, lon) in enumerate(places):
        # Less the pass radius: two points a few metres apart on the plan
        # may be passed at the same activity point.
        need = 0.0 if min_along_m is None else max(0.0, min_along_m[k] - max_distance_m)
        start = int(np.searchsorted(along, along[last] + need))
        px = scale * np.radians(lon - lon0)
        py = EARTH_RADIUS_M * np.radians(lat - lat0)
        d = np.hypot(x[start:] - px, y[start:] - py)
        near = np.flatnonzero(d <= max_distance_m)
        if near.size == 0:
            out.append(None)
            continue
        first = int(near[0])
        gaps = np.flatnonzero(d[first:] > max_distance_m)
        end = first + int(gaps[0]) if gaps.size else len(d)
        i = first + int(np.argmin(d[first:end]))
        out.append(Passage(start + i, float(d[i])))
        last = start + i
    return tuple(out)
