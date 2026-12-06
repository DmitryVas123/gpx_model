"""Overlap of two lines (Phase 13.3): hand-made straight lines whose
shares are known."""

import numpy as np
import pytest

from alpha.domain.overlap import OverlapParams, first_passes, overlap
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


def place(north: float, east: float = 0.0) -> tuple[float, float]:
    return (LAT0 + north * DEG_PER_METRE, LON0 + east * EAST)


def test_out_and_back_passes_the_start_and_the_end_apart() -> None:
    # 1 km north and back (point every 10 m): start and end are the same place.
    walked = track(np.concatenate([line(0, 1000), line(0, 990)[::-1]]))
    places = (place(0), place(1000), place(0))
    start, top, end = first_passes(walked, places, 100, (0.0, 500.0, 500.0))
    assert start is not None and start.index == 0
    assert top is not None and top.index == 100 and top.offset_m == pytest.approx(0)
    assert end is not None and end.index == walked.point_count - 1
    # With no point between them, only the distance along the activity keeps
    # the end from being found at the start.
    assert first_passes(walked, (place(0), place(0)), 100)[1] == start
    _, end_again = first_passes(walked, (place(0), place(0)), 100, (0.0, 1000.0))
    assert end_again == end


def test_a_place_not_passed_gives_none_and_the_search_goes_on() -> None:
    walked = track(line(0, 1000))
    places = (place(0), place(500, east=300), place(1000))
    start, off, end = first_passes(walked, places, 100)
    assert start is not None and off is None
    assert end is not None and end.index == 100


def test_the_nearest_point_of_the_pass_is_taken() -> None:
    walked = track(line(0, 1000), east=30)  # 30 m beside the plan's line
    (p,) = first_passes(walked, (place(500),), 100)
    assert p is not None and p.index == 50 and p.offset_m == pytest.approx(30, abs=0.5)
