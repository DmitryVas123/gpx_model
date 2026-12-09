"""Elevation along the way (Phase 15.11, ADR-039): how much of the route,
and how much estimated moving time, lies in each height band, and the
longest stretches that climb without a real descent.

Descriptive, from the analysis's profile bins only. The estimated time per
bin is the difference of the method's moving time up to the bin's end and
up to its start (the timeline's calculation, Phase 14.1), so the bands add
up to the scenario's moving time. A bin that crosses a band edge is split
in proportion to its elevation change (linear within the 50 m bin).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from alpha.domain.profile import ProfileBin


@dataclass(frozen=True)
class HeightParams:
    band_m: float = 500.0  # band width; edges at whole multiples (500, 1000, ...)
    # A stretch climbs "without a real descent" until the elevation falls
    # more than this below its highest point so far.
    stretch_drop_m: float = 50.0
    stretch_min_gain_m: float = 100.0  # net gain for a stretch to be listed
    stretch_count: int = 3  # the longest ones, by estimated moving time

    def __post_init__(self) -> None:
        if not (self.band_m > 0 and self.stretch_drop_m > 0):
            raise ValueError("band_m and stretch_drop_m must be > 0")
        if self.stretch_min_gain_m < 0 or self.stretch_count < 0:
            raise ValueError("stretch_min_gain_m and stretch_count must be >= 0")


@dataclass(frozen=True)
class HeightBand:
    from_m: float  # lower edge, inclusive
    to_m: float
    distance_m: float
    moving_s: float  # estimated, baseline scenario


@dataclass(frozen=True)
class ClimbStretch:
    start_distance_m: float  # along the profile
    end_distance_m: float
    from_elevation_m: float | None
    to_elevation_m: float | None
    ascent_m: float  # within the stretch
    descent_m: float  # the small dips inside it
    moving_s: float  # estimated, baseline scenario


@dataclass(frozen=True)
class HeightProfile:
    params: HeightParams
    bands: tuple[HeightBand, ...]  # highest first; only bands the route enters
    stretches: tuple[ClimbStretch, ...]  # in route order


def _share(a: float, b: float, lo: float, hi: float) -> float:
    """Share of a straight change from a to b that lies in [lo, hi)."""
    low, high = min(a, b), max(a, b)
    if high == low:
        return 1.0 if lo <= low < hi else 0.0
    return max(0.0, min(high, hi) - max(low, lo)) / (high - low)


def height_profile(
    bins: Sequence[ProfileBin],
    distance_scale: float,
    climb_scale: tuple[float, float],
    moving_at_ends_s: Sequence[float],
    params: HeightParams | None = None,
) -> HeightProfile | None:
    """``moving_at_ends_s`` (length len(bins) + 1, first 0) is the estimated
    moving time up to each bin boundary. ``distance_scale`` and
    ``climb_scale`` (up, down) scale the bins to the route's totals, as the
    timeline does. None without complete elevation."""
    p = params or HeightParams()
    if not bins or len(moving_at_ends_s) != len(bins) + 1:
        return None
    ends = [(b.ele_start_m, b.ele_end_m, b.ele_change_m) for b in bins]
    if any(a is None or e is None or c is None for a, e, c in ends):
        return None
    times = [moving_at_ends_s[i + 1] - moving_at_ends_s[i] for i in range(len(bins))]

    # Bands.
    eles = [x for b in bins for x in (b.ele_start_m, b.ele_end_m) if x is not None]
    first = math.floor(min(eles) / p.band_m)
    last = math.floor(max(eles) / p.band_m)
    bands = []
    for k in range(last, first - 1, -1):
        lo, hi = k * p.band_m, (k + 1) * p.band_m
        distance = moving = 0.0
        for b, t in zip(bins, times, strict=True):
            assert b.ele_start_m is not None and b.ele_end_m is not None
            share = _share(b.ele_start_m, b.ele_end_m, lo, hi)
            distance += share * b.length_m * distance_scale
            moving += share * t
        if distance > 0:
            bands.append(HeightBand(lo, hi, distance, moving))

    return HeightProfile(p, tuple(bands), _stretches(bins, climb_scale, times, p))


def _stretches(
    bins: Sequence[ProfileBin],
    climb_scale: tuple[float, float],
    times: list[float],
    p: HeightParams,
) -> tuple[ClimbStretch, ...]:
    # Elevation at each bin boundary from the within-segment changes (no
    # jump across a source-segment boundary is counted).
    changes = [b.ele_change_m or 0.0 for b in bins]
    z = [0.0]
    for c in changes:
        z.append(z[-1] + c)
    found: list[tuple[int, int]] = []  # (low boundary, high boundary)
    lo = hi = 0
    for i in range(1, len(z)):
        if z[i] >= z[hi]:
            hi = i
        elif z[i] < z[hi] - p.stretch_drop_m:
            found.append((lo, hi))
            lo = hi = i
        if z[i] < z[lo]:
            lo = hi = i
    found.append((lo, hi))

    up_scale, down_scale = climb_scale
    stretches = []
    for lo, hi in found:
        if hi <= lo or z[hi] - z[lo] < p.stretch_min_gain_m:
            continue
        inside = range(lo, hi)  # bins lo .. hi-1
        stretches.append(
            ClimbStretch(
                bins[lo].start_distance_m,
                bins[hi - 1].end_distance_m,
                bins[lo].ele_start_m,
                bins[hi - 1].ele_end_m,
                sum(max(changes[i], 0.0) for i in inside) * up_scale,
                sum(max(-changes[i], 0.0) for i in inside) * down_scale,
                sum(times[i] for i in inside),
            )
        )
    longest = sorted(stretches, key=lambda s: -s.moving_s)[: p.stretch_count]
    return tuple(sorted(longest, key=lambda s: s.start_distance_m))
