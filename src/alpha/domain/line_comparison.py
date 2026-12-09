"""Walks of the same line, side by side (Phase 15.3, ADR-034). Descriptive
only: it shows where one walk took longer than another, never why.

-   **Members:** the activities that follow the reference's line, and that
    it follows, by at least ``min_share`` (``domain.route_groups.followers``,
    as Phase 15.1, but around one activity instead of complete linkage).
-   **Alignment:** every walk is matched to the reference profile bin by
    profile bin (50 m, ADR-009), at the bins' midpoints. The match is the
    path along the reference with the smallest summed distance (capped at
    ``max_distance_m``) that never goes back and moves on by at most
    ``max_skip_bins`` reference bins per bin of the walk. It may start and
    end anywhere; a reference whose ends meet (a loop) may be passed from
    its end to its start; after a recording gap of the walk it may resume
    anywhere. A walk the other way round is matched against the reversed
    reference, and taken as reversed only when that is less than half as
    far off (an out-and-back fits both ways equally and stays "same").
-   **Stretches:** the reference cut into ``stretches`` equal stretches of
    distance (its bins by their midpoints, as the parts of ADR-033). A
    walk's moving and not-moving time of each matched bin go to the
    stretch of its reference bin; bins farther than ``max_distance_m`` from
    the line go to "outside" (a detour or a different start).
-   **Coverage:** the share of a stretch's reference bins within
    ``max_distance_m`` of the walk's bins. Below ``min_coverage`` the
    walk's speed factor for the stretch is unknown.
-   **Speed factor:** DIN 33466 standard moving time for the stretch's
    distance, ascent, and descent (of the reference, swapped for a walk the
    other way round) over the walk's moving time there, as ADR-033.
-   **Against the reference:** for walks the same way, moving time minus
    the reference's on each stretch both covered.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from alpha.domain.analysis import Analysis
from alpha.domain.geodesy import EARTH_RADIUS_M
from alpha.domain.pacing import equal_parts, moving_s_per_bin, scaled_up_down
from alpha.domain.profile import ProfileBin, cumulative_distance_m
from alpha.domain.route_groups import RouteGroupParams
from alpha.domain.scenarios import (
    DIN_33466_STANDARD,
    ScenarioInputs,
    din33466_breakdown,
)
from alpha.domain.track import FloatArray, Track

# Where a stretch's moving time against the reference's lands by chance alone:
# 10-90 % of generated repeats without a slowdown, by number of stretches
# (ADR-034; synthetic only, the generator's day-to-day pace noise).
STRETCH_CHANCE = {3: (0.92, 1.08), 5: (0.90, 1.12), 10: (0.85, 1.16)}


@dataclass(frozen=True)
class LineComparisonParams:
    """Provisional (ADR-034); not part of AnalysisParams: the comparison reads
    analyses, it does not change them."""

    stretches: int = 5  # equal stretches of the reference's distance
    max_distance_m: float = 50.0  # as the same-line groups (ADR-032)
    sample_spacing_m: float = 25.0  # for finding the members
    min_share: float = 0.8  # both ways, as ADR-032
    max_skip_bins: int = 3  # reference bins one bin of a walk may move on
    min_coverage: float = 0.8  # of a stretch, for a speed factor

    def __post_init__(self) -> None:
        if not 2 <= self.stretches <= 20:
            raise ValueError("stretches must be between 2 and 20")
        if not (self.max_distance_m > 0 and self.sample_spacing_m > 0):
            raise ValueError("distances must be > 0")
        if not 0 < self.min_share <= 1:
            raise ValueError("min_share must be in (0, 1]")
        if self.max_skip_bins < 1:
            raise ValueError("max_skip_bins must be >= 1")
        if not 0 < self.min_coverage <= 1:
            raise ValueError("min_coverage must be in (0, 1]")

    @property
    def route_group_params(self) -> RouteGroupParams:
        return RouteGroupParams(
            self.max_distance_m, self.sample_spacing_m, self.min_share
        )


@dataclass(frozen=True)
class Stretch:
    """A stretch of the reference, in the reference's direction."""

    index: int  # 0-based
    start_distance_m: float
    end_distance_m: float
    ascent_m: float | None  # scaled to the reference's ascent (ADR-033)
    descent_m: float | None

    @property
    def distance_m(self) -> float:
        return self.end_distance_m - self.start_distance_m


@dataclass(frozen=True)
class WalkStretch:
    index: int
    moving_s: float
    not_moving_s: float  # stops and recording gaps
    coverage: float  # share of the stretch's reference bins near the walk
    din_moving_s: float | None  # for the walk's direction; None below coverage
    vs_reference_s: float | None  # moving time minus the reference's
    # The ratio to the reference's time is outside STRETCH_CHANCE; None
    # without a difference or when the range was not measured.
    beyond_chance: bool | None = None

    @property
    def speed_factor(self) -> float | None:
        if self.din_moving_s is None or self.moving_s <= 0:
            return None
        return self.din_moving_s / self.moving_s


@dataclass(frozen=True)
class Walk:
    track_id: int
    reversed: bool  # walked the other way round from the reference
    score: float  # overlap with the reference (both ways, the smaller); 1 for it
    moving_s: float  # all its profile bins
    outside_moving_s: float  # bins not near the line
    outside_not_moving_s: float
    stretches: tuple[WalkStretch, ...]
    # Where on the reference line the walk's first and last bins near it
    # matched (the bin's middle, along the reference; Phase 16.1): a loop
    # begun elsewhere starts away from 0. None: never near the line.
    start_distance_m: float | None = None
    end_distance_m: float | None = None


@dataclass(frozen=True)
class LineComparison:
    stretches: tuple[Stretch, ...]
    walks: tuple[Walk, ...]  # the reference first
    params: LineComparisonParams


@dataclass(frozen=True)
class Recording:
    """A walk's input: its track and analysis (same AnalysisParams for all)."""

    track_id: int
    track: Track
    analysis: Analysis
    score: float


def bin_positions(
    track: Track, bins: tuple[ProfileBin, ...], min_step_m: float
) -> tuple[FloatArray, FloatArray]:
    """Latitude and longitude at each bin's midpoint, interpolated along the
    same distance axis as the profile, per source segment; NaN for a
    midpoint between source segments. Stays in the domain (ADR-022)."""
    mid = np.array([(b.start_distance_m + b.end_distance_m) / 2 for b in bins])
    lat = np.full(len(bins), np.nan)
    lon = np.full(len(bins), np.nan)
    if track.point_count < 2 or not len(bins):
        return lat, lon
    distance = cumulative_distance_m(track, min_step_m)
    for segment in np.unique(track.source_segment):
        idx = np.flatnonzero(track.source_segment == segment)
        axis, first = np.unique(distance[idx], return_index=True)
        if len(axis) < 2:
            continue
        inside = (mid >= axis[0]) & (mid <= axis[-1])
        lat[inside] = np.interp(mid[inside], axis, track.lat_deg[idx][first])
        lon[inside] = np.interp(mid[inside], axis, track.lon_deg[idx][first])
    return lat, lon


def _xy(lat: FloatArray, lon: FloatArray, lat0: float, lon0: float) -> FloatArray:
    x = EARTH_RADIUS_M * np.cos(np.radians(lat0)) * np.radians(lon - lon0)
    y = EARTH_RADIUS_M * np.radians(lat - lat0)
    return np.column_stack([x, y])


def _distances(a: FloatArray, b: FloatArray) -> FloatArray:
    """Distance of every point of ``a`` to every point of ``b``; NaN stays NaN."""
    return np.asarray(np.hypot(*(a[:, None, :] - b[None, :, :]).T).T)


def align(
    distance: FloatArray,
    *,
    cap: float,
    max_skip: int,
    loop: bool,
    resume: np.ndarray,
) -> tuple[np.ndarray, float]:
    """The reference bin of each walk bin, and the summed capped distance.

    ``distance``: walk bins by reference bins (NaN: unknown, costs ``cap``).
    The path never goes back and moves on by at most ``max_skip`` bins per
    step; with ``loop`` it may pass from the last bin to the first. Where
    ``resume[i]`` (after a recording gap of the walk) it may jump anywhere.
    Ties go to the smaller step, then to the lower reference bin.
    """
    cost = np.where(np.isnan(distance), cap, np.minimum(distance, cap))
    n, m = cost.shape
    back = np.zeros((n, m), dtype=np.int64)
    acc = cost[0].copy()
    j = np.arange(m)
    for i in range(1, n):
        if resume[i]:
            best = int(np.argmin(acc))
            prev = np.full(m, acc[best])
            back[i] = best
        else:
            options = np.full((max_skip + 1, m), np.inf)
            for k in range(max_skip + 1):
                if loop:
                    options[k] = np.roll(acc, k)
                else:
                    options[k, k:] = acc[: m - k]
            step = np.argmin(options, axis=0)
            prev = options[step, j]
            back[i] = (j - step) % m
        acc = prev + cost[i]
    path = np.empty(n, dtype=np.int64)
    path[-1] = int(np.argmin(acc))
    total = float(acc[path[-1]])
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return path, total


@dataclass(frozen=True)
class _Line:
    """A recording prepared for alignment: bins, positions, times."""

    bins: tuple[ProfileBin, ...]
    xy: FloatArray  # bin midpoints, projected
    moving: FloatArray
    not_moving: FloatArray


def _line(r: Recording, lat0: float, lon0: float) -> _Line | None:
    bins = r.analysis.profile
    moving = moving_s_per_bin(r.track, bins, r.analysis)
    if moving is None or any(b.elapsed_s is None for b in bins):
        return None
    elapsed = np.array([b.elapsed_s for b in bins], dtype=np.float64)
    lat, lon = bin_positions(r.track, bins, r.analysis.params.distance_min_step_m)
    return _Line(
        bins, _xy(lat, lon, lat0, lon0), moving, np.maximum(elapsed - moving, 0.0)
    )


def _match(
    walk: _Line, ref: _Line, p: LineComparisonParams
) -> tuple[np.ndarray, bool, FloatArray]:
    """Reference bin per walk bin (in the reference's order), whether the walk
    is reversed, and each walk bin's distance to its matched bin."""
    d = _distances(walk.xy, ref.xy)
    m = len(ref.bins)
    gap = np.hypot(*np.diff(walk.xy, axis=0).T)
    bin_m = max(b.length_m for b in walk.bins)
    resume = np.concatenate([[False], ~(gap <= 2 * bin_m + p.max_distance_m)])
    ends = float(np.hypot(*(ref.xy[0] - ref.xy[-1])))
    loop = bool(ends <= p.max_distance_m + 2 * bin_m)
    forward, cost_f = align(
        d, cap=p.max_distance_m, max_skip=p.max_skip_bins, loop=loop, resume=resume
    )
    backward, cost_b = align(
        d[:, ::-1],
        cap=p.max_distance_m,
        max_skip=p.max_skip_bins,
        loop=loop,
        resume=resume,
    )
    if cost_b < 0.5 * cost_f:
        path = m - 1 - backward
        return path, True, d[np.arange(len(path)), path]
    return forward, False, d[np.arange(len(forward)), forward]


def _stretches(ref: Recording, of_bin: np.ndarray, n: int) -> tuple[Stretch, ...]:
    bins = ref.analysis.profile
    change = None
    if all(b.ele_change_m is not None for b in bins):
        change = np.array([b.ele_change_m for b in bins], dtype=np.float64)
    up_down = scaled_up_down(change, ref.analysis)
    starts = np.array([b.start_distance_m for b in bins])
    ends = np.array([b.end_distance_m for b in bins])
    out = []
    for k in range(n):
        m = of_bin == k
        if not m.any():
            continue
        out.append(
            Stretch(
                k,
                float(starts[m].min()),
                float(ends[m].max()),
                None if up_down is None else float(up_down[0][m].sum()),
                None if up_down is None else float(up_down[1][m].sum()),
            )
        )
    return tuple(out)


def _din(stretch: Stretch, reversed_: bool) -> float | None:
    if stretch.ascent_m is None or stretch.descent_m is None:
        return None
    up, down = stretch.ascent_m, stretch.descent_m
    if reversed_:
        up, down = down, up
    return din33466_breakdown(
        ScenarioInputs(stretch.distance_m, up, down), DIN_33466_STANDARD
    ).moving_s


def compare_line(
    reference: Recording,
    others: Sequence[Recording],
    params: LineComparisonParams | None = None,
) -> LineComparison | None:
    """The reference and every other recording, stretch by stretch. None when
    the reference has no usable time or no profile bins; another recording
    without usable time is left out (the caller says which)."""
    p = params or LineComparisonParams()
    if not reference.analysis.profile:
        return None
    lat0 = float(np.nanmean(reference.track.lat_deg))
    lon0 = float(np.nanmean(reference.track.lon_deg))
    ref = _line(reference, lat0, lon0)
    if ref is None:
        return None
    of_bin = equal_parts(ref.bins, p.stretches)
    stretches = _stretches(reference, of_bin, p.stretches)
    walks: list[Walk] = []
    ref_moving: dict[int, float] = {}
    ref_covered: set[int] = set()
    for r in (reference, *others):
        line = ref if r is reference else _line(r, lat0, lon0)
        if line is None or not line.bins:
            continue
        if r is reference:
            path = np.arange(len(ref.bins))
            reversed_, off = False, np.zeros(len(ref.bins))
        else:
            path, reversed_, off = _match(line, ref, p)
        on = off <= p.max_distance_m  # NaN (between source segments) is off
        near = _distances(ref.xy, line.xy[on]) if on.any() else None
        covered = (
            np.zeros(len(ref.bins), dtype=bool)
            if near is None
            else np.nanmin(np.where(np.isnan(near), np.inf, near), axis=1)
            <= p.max_distance_m
        )
        stretch_of_walk_bin = of_bin[path]
        parts = []
        for s in stretches:
            mine = on & (stretch_of_walk_bin == s.index)
            moving = float(line.moving[mine].sum())
            coverage = float(covered[of_bin == s.index].mean())
            enough = coverage >= p.min_coverage
            if r is reference:
                ref_moving[s.index] = moving
                if enough:
                    ref_covered.add(s.index)
            vs: float | None = None
            beyond: bool | None = None
            if (
                r is not reference
                and not reversed_
                and enough
                and s.index in ref_covered
            ):
                vs = moving - ref_moving[s.index]
                chance = STRETCH_CHANCE.get(p.stretches)
                if chance is not None and ref_moving[s.index] > 0:
                    ratio = moving / ref_moving[s.index]
                    beyond = not chance[0] <= ratio <= chance[1]
            parts.append(
                WalkStretch(
                    s.index,
                    moving,
                    float(line.not_moving[mine].sum()),
                    coverage,
                    _din(s, reversed_) if enough else None,
                    vs,
                    beyond,
                )
            )
        matched = np.flatnonzero(on)
        ends = [
            None
            if not matched.size
            else (ref.bins[k].start_distance_m + ref.bins[k].end_distance_m) / 2
            for k in (
                (int(path[matched[0]]), int(path[matched[-1]]))
                if matched.size
                else (0, 0)
            )
        ]
        walks.append(
            Walk(
                r.track_id,
                reversed_,
                1.0 if r is reference else r.score,
                float(line.moving.sum()),
                float(line.moving[~on].sum()),
                float(line.not_moving[~on].sum()),
                tuple(parts),
                ends[0],
                ends[1],
            )
        )
    return LineComparison(stretches, tuple(walks), p)
