"""Overlap of two lines (Phase 13.3): hand-made straight lines whose
shares are known."""

import numpy as np
import pytest

from alpha.domain.overlap import OverlapParams, overlap
from alpha.domain.track import Track
from tests.helpers import DEG_PER_METRE, LAT0, LON0, make_track

EAST = DEG_PER_METRE / np.cos(np.radians(LAT0))  # degrees of longitude per metre


def line(north_from: float, north_to: float, step: float = 10.0) -> np.ndarray:
    return np.arange(north_from, north_to + 1e-9, step)


def track(
    norths: np.ndarray, east: float = 0.0, segment: list[int] | None = None
) -> Track:
    return make_track(
        LAT0 + norths * DEG_PER_METRE,
        np.full(len(norths), LON0 + east * EAST),
        segment=segment,
    )


def test_the_same_line_a_little_beside_it_overlaps_fully() -> None:
    plan = track(line(0, 2000))
    walked = track(line(0, 2000, step=3), east=20)  # other spacing, 20 m off
    o = overlap(walked, plan)
    assert o.a_on_b == 1.0 and o.b_on_a == 1.0 and o.score == 1.0


def test_far_lines_do_not_overlap() -> None:
    o = overlap(track(line(0, 2000), east=100), track(line(0, 2000)))
    assert (o.a_on_b, o.b_on_a) == (0.0, 0.0)


def test_half_of_the_plan_walked() -> None:
    plan = track(line(0, 2000))
    walked = track(line(0, 1000))
    o = overlap(walked, plan)
    assert o.a_on_b == 1.0
    assert o.b_on_a == pytest.approx(0.5 + 50 / 2000, abs=0.02)  # 50 m tolerance
    assert o.score == o.b_on_a


def test_direction_does_not_matter() -> None:
    plan = track(line(0, 2000))
    back = track(line(0, 2000)[::-1])
    assert overlap(back, plan).score == 1.0


def test_no_samples_across_a_recording_gap() -> None:
    # Walked 0-1 km and 2-3 km (two source segments); the gap is not a line.
    norths = np.concatenate([line(0, 1000), line(2000, 3000)])
    segments = [0] * len(line(0, 1000)) + [1] * len(line(2000, 3000))
    walked = track(norths, segment=segments)
    o = overlap(walked, track(line(0, 3000)))
    assert o.a_on_b == 1.0
    assert o.b_on_a == pytest.approx(2 / 3 + 100 / 3000, abs=0.02)


def test_params_are_checked() -> None:
    with pytest.raises(ValueError):
        OverlapParams(max_distance_m=0)
    with pytest.raises(ValueError):
        OverlapParams(min_share=0)
