"""Where the time of an activity went (Phase 15.2, ADR-033): pace by
gradient band and along the way. Descriptive only, never a fatigue estimate.

-   **Moving time per profile bin.** A "moving clock" (seconds of moving steps
    so far, ADR-007) is interpolated along the same distance axis as the
    profile bins, per source segment, exactly as ``build_profile`` does with
    the timestamps. So each bin's time splits into moving and not moving
    (stops and recording gaps), and the bins' moving time adds up to the
    activity's (up to points at the very end of a source segment that add no
    distance).
-   **Bands:** distance, moving time, horizontal speed, and vertical rate per
    gradient band of the profile (``GRADIENT_BANDS``, ADR-009). Bins without
    a gradient are in ``unknown``.
-   **Parts:** the activity cut into ``parts`` equal stretches of distance
    (bins by their midpoint). Each part has its own DIN 33466 moving time at
    the standard speeds, for its own distance, ascent, and descent; the
    part's speed factor is that time over its recorded moving time, like the
    activity's speed factor (ADR-026). Ascent and descent per part come from
    the bins, scaled to the activity's totals as in the timeline (Phase 14.1).
-   **Last part against the first:** the ratio of their speed factors. Below
    1 the last part was slower than the first *for its terrain*. It does not
    say why: fatigue, a different path surface, the weather, or a stop that
    the moving threshold missed all look the same.
"""

from dataclasses import dataclass

import numpy as np

from alpha.domain.analysis import Analysis
from alpha.domain.profile import (
    GRADIENT_BANDS,
    UNKNOWN_BAND,
    ProfileBin,
    cumulative_distance_m,
    gradient_band,
)
from alpha.domain.scenarios import (
    DIN_33466_STANDARD,
    ScenarioInputs,
    din33466_breakdown,
)
from alpha.domain.timing import step_states
from alpha.domain.track import FloatArray, Track

# Where last against first lands by chance alone, for the default 3 parts:
# 10-90 % of generated hikes without any slowdown (ADR-033; synthetic only).
LAST_TO_FIRST_CHANCE = (0.82, 1.07)


@dataclass(frozen=True)
class PacingParams:
    """Not part of AnalysisParams: pacing reads an analysis, it does not
    change it."""

    parts: int = 3  # equal stretches of distance

    def __post_init__(self) -> None:
        if not 2 <= self.parts <= 10:
            raise ValueError("parts must be between 2 and 10")


@dataclass(frozen=True)
class BandPace:
    band: str  # a GRADIENT_BANDS label or "unknown"
    distance_m: float
    climb_m: float | None  # sum of |elevation change| of its bins
    moving_s: float
    not_moving_s: float  # stops and recording gaps

    @property
    def speed_m_s(self) -> float | None:
        """Horizontal speed while moving."""
        return self.distance_m / self.moving_s if self.moving_s > 0 else None

    @property
    def vertical_m_h(self) -> float | None:
        """Ascent (or descent) per hour while moving."""
        if self.climb_m is None or self.moving_s <= 0:
            return None
        return self.climb_m / self.moving_s * 3600


@dataclass(frozen=True)
class PartPace:
    index: int  # 0-based
    start_distance_m: float
    end_distance_m: float
    ascent_m: float | None  # scaled to the activity's ascent
    descent_m: float | None
    moving_s: float
    not_moving_s: float
    din_moving_s: float | None  # DIN 33466 standard for this part's terrain

    @property
    def distance_m(self) -> float:
        return self.end_distance_m - self.start_distance_m

    @property
    def speed_factor(self) -> float | None:
        """Observed: DIN 33466 standard moving time / recorded moving time."""
        if self.din_moving_s is None or self.moving_s <= 0:
            return None
        return self.din_moving_s / self.moving_s


@dataclass(frozen=True)
class Pacing:
    bands: tuple[BandPace, ...]  # in band order, unknown last; empty bands kept
    parts: tuple[PartPace, ...]
    moving_s: float  # sum over the bins
    params: PacingParams

    @property
    def last_to_first(self) -> float | None:
        """Speed factor of the last part / of the first; None if either is
        unknown, or fewer than two parts (fewer profile bins than parts)."""
        if len(self.parts) < 2:
            return None
        first, last = self.parts[0].speed_factor, self.parts[-1].speed_factor
        if first is None or last is None:
            return None
        return last / first

    @property
    def last_to_first_beyond_chance(self) -> bool | None:
        """Outside ``LAST_TO_FIRST_CHANCE``; None when the ratio is unknown or
        the range was not measured for this number of parts."""
        ratio = self.last_to_first
        if ratio is None or self.params.parts != 3:
            return None
        low, high = LAST_TO_FIRST_CHANCE
        return not low <= ratio <= high


def moving_s_per_bin(
    track: Track, bins: tuple[ProfileBin, ...], analysis: Analysis
) -> FloatArray | None:
    """Moving seconds in each profile bin; None without usable timestamps."""
    p = analysis.params
    states = step_states(
        track, p.quality.gap_threshold_s, p.moving_window_s, p.moving_min_speed_m_s
    )
    if states is None or not bins:
        return None
    moving, _ = states
    clock = np.concatenate(([0.0], np.cumsum(np.diff(track.time_utc_s) * moving)))
    distance = cumulative_distance_m(track, p.distance_min_step_m)
    starts = np.array([b.start_distance_m for b in bins])
    ends = np.array([b.end_distance_m for b in bins])
    out = np.zeros(len(bins))
    for segment in np.unique(track.source_segment):
        idx = np.flatnonzero(track.source_segment == segment)
        axis, first = np.unique(distance[idx], return_index=True)
        if len(axis) < 2:
            continue
        lo = np.maximum(starts, axis[0])
        hi = np.minimum(ends, axis[-1])
        inside = hi > lo
        c = clock[idx][first]
        out[inside] += np.interp(hi[inside], axis, c) - np.interp(lo[inside], axis, c)
    return out


def pacing(
    track: Track, analysis: Analysis, params: PacingParams | None = None
) -> Pacing | None:
    """Pace by gradient band and by part; None for a track without time (a
    planned route) or without profile bins."""
    pp = params or PacingParams()
    bins = analysis.profile
    moving = moving_s_per_bin(track, bins, analysis)
    if moving is None or any(b.elapsed_s is None for b in bins):
        return None
    elapsed = np.array([b.elapsed_s for b in bins], dtype=np.float64)
    # Interpolation can leave a hair of float error; never below zero.
    not_moving = np.maximum(elapsed - moving, 0.0)
    with_ele = all(b.ele_change_m is not None for b in bins)
    change = np.array(
        [b.ele_change_m if b.ele_change_m is not None else np.nan for b in bins]
    )
    return Pacing(
        _bands(bins, moving, not_moving, change),
        _parts(bins, moving, not_moving, change if with_ele else None, analysis, pp),
        float(moving.sum()),
        pp,
    )


def _bands(
    bins: tuple[ProfileBin, ...],
    moving: FloatArray,
    not_moving: FloatArray,
    change: FloatArray,
) -> tuple[BandPace, ...]:
    labels = [label for label, _, _ in GRADIENT_BANDS] + [UNKNOWN_BAND]
    of_bin = np.array([gradient_band(b.gradient_percent) for b in bins])
    length = np.array([b.length_m for b in bins])
    out = []
    for label in labels:
        k = of_bin == label
        climbs = np.abs(change[k])
        out.append(
            BandPace(
                label,
                float(length[k].sum()),
                None if np.isnan(climbs).any() else float(climbs.sum()),
                float(moving[k].sum()),
                float(not_moving[k].sum()),
            )
        )
    return tuple(out)


def equal_parts(bins: tuple[ProfileBin, ...], parts: int) -> np.ndarray:
    """Index of the equal stretch of distance each bin is in, by its midpoint."""
    starts = np.array([b.start_distance_m for b in bins])
    ends = np.array([b.end_distance_m for b in bins])
    at = (starts + ends) / 2 / float(ends[-1]) * parts
    return np.asarray(np.minimum(at, parts - 1), dtype=np.int64)


def scaled_up_down(
    change: FloatArray | None, analysis: Analysis
) -> tuple[FloatArray, FloatArray] | None:
    """Ascent and descent per bin, scaled so they add up to the activity's
    ascent and descent (as the timeline, Phase 14.1); None without them."""
    s = analysis.summary
    if change is None or s.ascent_m is None or s.descent_m is None:
        return None
    up, down = np.maximum(change, 0.0), np.maximum(-change, 0.0)
    total_up, total_down = float(up.sum()), float(down.sum())
    return (
        up * (s.ascent_m / total_up if total_up > 0 else 0.0),
        down * (s.descent_m / total_down if total_down > 0 else 0.0),
    )


def _parts(
    bins: tuple[ProfileBin, ...],
    moving: FloatArray,
    not_moving: FloatArray,
    change: FloatArray | None,
    analysis: Analysis,
    pp: PacingParams,
) -> tuple[PartPace, ...]:
    starts = np.array([b.start_distance_m for b in bins])
    ends = np.array([b.end_distance_m for b in bins])
    part_of = equal_parts(bins, pp.parts)
    up_down = scaled_up_down(change, analysis)

    out = []
    for k in range(pp.parts):
        m = part_of == k
        if not m.any():  # fewer bins than parts: a very short activity
            continue
        ascent = descent = din = None
        if up_down is not None:
            ascent = float(up_down[0][m].sum())
            descent = float(up_down[1][m].sum())
            distance = float((ends[m] - starts[m]).sum())
            din = din33466_breakdown(
                ScenarioInputs(distance, ascent, descent), DIN_33466_STANDARD
            ).moving_s
        out.append(
            PartPace(
                k,
                float(starts[m].min()),
                float(ends[m].max()),
                ascent,
                descent,
                float(moving[m].sum()),
                float(not_moving[m].sum()),
                din,
            )
        )
    return tuple(out)
