"""Walks of the same line, side by side (Phase 15.3, ADR-034).

Every walk is drawn from points every 2 m, and each step takes exactly its
DIN 33466 standard time (4 km/h, 300 m/h up, 500 m/h down; the larger of
horizontal and vertical time plus half the smaller), unless a stretch is
slowed on purpose. So every speed factor is 1 and the expected times are
sums of the steps:

-   up 0.2 m per 2 m: 1.8 s horizontal, 2.4 s vertical -> 3.3 s;
-   flat: 1.8 s;
-   down 0.2 m per 2 m: 1.44 s vertical -> 1.8 + 0.72 = 2.52 s.

The line: 9 km due north, climbing 10 % for 3 km, flat for 3 km, descending
10 % for 3 km; in three stretches that is 4950 s, 2700 s, and 3780 s.
"""

import numpy as np
import pytest

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.line_comparison import (
    LineComparisonParams,
    Recording,
    align,
    compare_line,
)
from alpha.domain.route_groups import RouteGroupParams, followers
from alpha.domain.track import Track
from tests.helpers import DEG_PER_METRE, LAT0, LON0, make_track

REL = 1e-3  # fixture metres per degree against geodesic distance
STEP_M = 2.0
THREE = LineComparisonParams(stretches=3)
EAST_DEG_PER_METRE = DEG_PER_METRE / np.cos(np.radians(LAT0))


def height(north: np.ndarray) -> np.ndarray:
    return 1000 + np.where(
        north <= 3000,
        north * 0.1,
        np.where(north <= 6000, 300.0, 300 - (north - 6000) * 0.1),
    )


def walk(
    north: np.ndarray,
    east: np.ndarray | None = None,
    ele: np.ndarray | None = None,
    slow: float = 1.0,
    slow_from_m: float = np.inf,
    with_time: bool = True,
) -> Track:
    """Points at (north, east) metres; every step at the DIN standard time,
    divided by ``slow`` once the walk has gone ``slow_from_m``."""
    east = np.zeros_like(north) if east is None else east
    ele = height(north) if ele is None else ele
    d = np.hypot(np.diff(north), np.diff(east))
    dz = np.diff(ele)
    h = d / 4000 * 3600
    v = np.maximum(dz, 0) / 300 * 3600 + np.maximum(-dz, 0) / 500 * 3600
    step = np.maximum(h, v) + np.minimum(h, v) / 2
    gone = np.cumsum(d)
    step = np.where(gone > slow_from_m, step / slow, step)
    time = np.concatenate(([0.0], np.cumsum(step)))
    return make_track(
        LAT0 + north * DEG_PER_METRE,
        LON0 + east * EAST_DEG_PER_METRE,
        ele=ele,
        time=time if with_time else None,
    )


def line(start: float = 0.0, end: float = 9000.0) -> np.ndarray:
    step = STEP_M if end > start else -STEP_M
    return np.arange(start, end + step / 2, step)


def rec(i: int, track: Track, score: float = 1.0) -> Recording:
    return Recording(i, track, analyse(track, AnalysisParams()), score)


def test_the_reference_against_itself() -> None:
    c = compare_line(rec(1, walk(line())), [], THREE)
    assert c is not None
    assert [round(s.distance_m) for s in c.stretches] == [3000, 3000, 3000]
    assert [(s.ascent_m, s.descent_m) for s in c.stretches] == [
        pytest.approx((300, 0), rel=REL),
        pytest.approx((0, 0), abs=0.01),  # a bin straddles the boundary
        pytest.approx((0, 300), rel=REL),
    ]
    (ref,) = c.walks
    assert not ref.reversed and ref.score == 1.0
    assert [s.coverage for s in ref.stretches] == [1.0, 1.0, 1.0]
    assert [s.moving_s for s in ref.stretches] == pytest.approx(
        [4950, 2700, 3780], rel=REL, abs=4
    )
    assert [s.speed_factor for s in ref.stretches] == pytest.approx(
        [1, 1, 1], rel=REL, abs=1e-3
    )
    assert [s.vs_reference_s for s in ref.stretches] == [None, None, None]
    assert ref.outside_moving_s == 0


def test_a_walk_slowed_in_the_last_stretch_shows_there_only() -> None:
    # 10 m east of the reference, with the last 3 km at 80 % of the speed.
    north = line()
    other = walk(north, east=np.full_like(north, 10.0), slow=0.8, slow_from_m=6000)
    c = compare_line(rec(1, walk(line())), [rec(2, other, 0.97)], THREE)
    assert c is not None
    _, w = c.walks
    assert w.track_id == 2 and w.score == 0.97 and not w.reversed
    assert [s.vs_reference_s for s in w.stretches] == pytest.approx(
        [0, 0, 3780 / 0.8 - 3780], abs=6
    )
    assert [s.speed_factor for s in w.stretches] == pytest.approx([1, 1, 0.8], abs=2e-3)
    assert w.outside_moving_s == 0
    # 1.25 times the reference's time: outside 0.92-1.08 for three stretches.
    assert [s.beyond_chance for s in w.stretches] == [False, False, True]
    assert [s.beyond_chance for s in c.walks[0].stretches] == [None] * 3


def test_a_walk_the_other_way_round_gets_the_terrain_of_its_direction() -> None:
    back = walk(line(9000, 0))  # climbs the reference's last third
    c = compare_line(rec(1, walk(line())), [rec(2, back)], THREE)
    assert c is not None
    _, w = c.walks
    assert w.reversed
    # In the reference's stretches: it descends the first, climbs the last.
    assert [s.moving_s for s in w.stretches] == pytest.approx(
        [3780, 2700, 4950], rel=REL, abs=4
    )
    assert [s.speed_factor for s in w.stretches] == pytest.approx([1, 1, 1], abs=2e-3)
    assert [s.vs_reference_s for s in w.stretches] == [None, None, None]


def test_an_out_and_back_stays_the_same_way_round() -> None:
    # 3 km out, climbing 10 %, and back: both ways fit the line equally, so
    # only the order in time tells the legs apart.
    north = np.concatenate([line(0, 3000), line(3000, 0)[1:]])
    ele = 1000 + 0.1 * north
    ref = walk(north, ele=ele)
    other = walk(
        north, east=np.full_like(north, 10.0), ele=ele, slow=0.8, slow_from_m=3000
    )
    c = compare_line(rec(1, ref), [rec(2, other)], LineComparisonParams(stretches=2))
    assert c is not None
    r, w = c.walks
    assert not w.reversed
    # The jitter filter drops the last point or two (ADR-010): a step short.
    assert [s.moving_s for s in r.stretches] == pytest.approx(
        [4950, 3780], rel=REL, abs=6
    )
    assert [s.vs_reference_s for s in w.stretches] == pytest.approx(
        [0, 3780 / 0.8 - 3780], abs=6
    )


def test_a_spur_off_the_line_is_outside_and_a_part_not_walked_is_uncovered() -> None:
    # Out 300 m east and back at 4.5 km, flat; then only up to 6 km.
    up_to = line(0, 4500)
    spur = np.concatenate([line(0, 300)[1:], line(300, 0)[1:]])
    north = np.concatenate([up_to, np.full_like(spur, 4500.0), line(4500, 6000)[1:]])
    east = np.concatenate(
        [np.zeros_like(up_to), spur, np.zeros(len(north) - len(up_to) - len(spur))]
    )
    c = compare_line(rec(1, walk(line())), [rec(2, walk(north, east))], THREE)
    assert c is not None
    _, w = c.walks
    # 2 x 250 m flat beyond the 50 m reach, at 0.9 s/m; bins are 50 m.
    assert w.outside_moving_s == pytest.approx(450, abs=2 * 45)
    first, middle, last = w.stretches
    assert first.coverage == 1.0 and middle.coverage == 1.0
    assert first.vs_reference_s == pytest.approx(0, abs=6)
    # Only the reference bin at 6.0-6.05 km is within reach of the walk's end.
    assert last.coverage < 0.05 and last.moving_s == 0
    assert last.din_moving_s is None and last.vs_reference_s is None


def test_without_time_there_is_no_comparison_and_such_a_walk_is_left_out() -> None:
    timed, untimed = walk(line()), walk(line(), with_time=False)
    assert compare_line(rec(1, untimed), [rec(2, timed)], THREE) is None
    c = compare_line(rec(1, timed), [rec(2, untimed)], THREE)
    assert c is not None
    assert [w.track_id for w in c.walks] == [1]


def test_align_follows_the_line_and_never_goes_back() -> None:
    walk_at = np.array([0.0, 1, 2, 2, 3, 5, 4])  # walk bins at reference bins
    d = np.abs(walk_at[:, None] - np.arange(6)[None, :]) * 10
    no = np.zeros(len(walk_at), dtype=bool)
    path, cost = align(d, cap=50, max_skip=3, loop=False, resume=no)
    # From 5 it cannot go back to 4: one of the last two bins is 10 m off
    # (3, 5, 5 and 3, 4, 4 tie).
    assert np.all(np.diff(path) >= 0)
    assert cost == pytest.approx(10)


def test_align_wraps_on_a_loop_and_resumes_after_a_gap() -> None:
    m = 8
    ref = np.arange(m)
    late = np.array([5, 6, 7, 0, 1, 2])  # a loop begun elsewhere
    d = np.abs(late[:, None] - ref[None, :]).astype(float) * 10
    no = np.zeros(len(late), dtype=bool)
    loop, _ = align(d, cap=50, max_skip=2, loop=True, resume=no)
    assert loop.tolist() == late.tolist()
    open_, _ = align(d, cap=50, max_skip=2, loop=False, resume=no)
    assert open_.tolist() != late.tolist()
    gap = np.array([0, 1, 6, 7])  # a recording gap between 1 and 6
    d = np.abs(gap[:, None] - ref[None, :]).astype(float) * 10
    resume = np.array([False, False, True, False])
    path, cost = align(d, cap=50, max_skip=1, loop=False, resume=resume)
    assert path.tolist() == gap.tolist() and cost == 0


def test_params_are_checked() -> None:
    for bad in (
        {"stretches": 1},
        {"stretches": 21},
        {"max_distance_m": 0},
        {"min_share": 0},
        {"max_skip_bins": 0},
        {"min_coverage": 1.5},
    ):
        with pytest.raises(ValueError):
            LineComparisonParams(**bad)


def test_followers_are_the_lines_that_follow_the_reference_both_ways() -> None:
    near = walk(line(), east=np.full(len(line()), 10.0))
    half = walk(line(0, 4500))
    apart = walk(line(), east=np.full(len(line()), 500.0))
    tracks = [(1, walk(line())), (2, near), (3, half), (4, apart)]
    found = followers(1, tracks, RouteGroupParams())
    assert [i for i, _ in found] == [2]
    assert found[0][1] == pytest.approx(1.0)


def test_where_each_walk_began_and_ended_on_the_line() -> None:
    """Phase 16.1: along the reference, the first and last matched bins."""
    late = walk(line(4000, 9000))  # joined the line at km 4
    back = walk(line(9000, 0))
    c = compare_line(rec(1, walk(line())), [rec(2, late), rec(3, back)], THREE)
    assert c is not None
    ref, w_late, w_back = c.walks
    assert ref.start_distance_m == pytest.approx(25, abs=30)
    assert ref.end_distance_m == pytest.approx(9000, abs=30)
    assert w_late.start_distance_m == pytest.approx(4000, abs=60)
    assert w_late.end_distance_m == pytest.approx(9000, abs=60)
    assert w_back.start_distance_m == pytest.approx(9000, abs=60)
    assert w_back.end_distance_m == pytest.approx(0, abs=60)
