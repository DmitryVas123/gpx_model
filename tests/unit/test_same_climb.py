"""The same climb by shape (Phase 16.2, ADR-040): hand-made lines whose
matches are known."""

import numpy as np
import pytest

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.same_climb import (
    ClimbRef,
    climb_line,
    climbs_like,
    same_climbs,
    uphill_lines,
)
from alpha.domain.track import ElevationSource, Track, TrackKind
from tests.helpers import make_track
from tests.unit.test_route_groups import north, xy_track


def climb(start: float, end: float) -> ClimbSection:
    return ClimbSection(Direction.UP, start, end, 100.0, 10.0, 12.0, 0, 0)


def refs(groups: tuple) -> list[list[tuple[int, int]]]:  # type: ignore[type-arg]
    return [[(m.track_id, m.climb_index) for m in g.members] for g in groups]


# --- cutting a climb out ------------------------------------------------------


def test_the_cut_runs_from_the_point_before_the_start_to_the_point_after_the_end() -> (
    None
):
    line = north(0, 2000, step=10)  # a point every 10 m
    cut = climb_line(line, climb(505.0, 995.0), 0.0)
    # Points at 500 m .. 1000 m: the last at or before 505, the first at or
    # after 995.
    assert cut.point_count == 51
    assert cut.lat_deg[0] == line.lat_deg[50]
    assert cut.lat_deg[-1] == line.lat_deg[100]


def test_the_cut_at_the_ends_of_the_track_stays_inside_it() -> None:
    line = north(0, 1000, step=10)
    cut = climb_line(line, climb(0.0, 1000.0), 0.0)
    assert cut.point_count == line.point_count


def test_the_cut_keeps_source_segments() -> None:
    y = np.arange(0.0, 1001.0, 10.0)
    base = xy_track(np.zeros(len(y)), y)
    segment = [0 if v < 500 else 1 for v in y]
    line = make_track(base.lat_deg, base.lon_deg, segment=segment)
    cut = climb_line(line, climb(300.0, 700.0), 0.0)
    assert set(cut.source_segment.tolist()) == {0, 1}


# --- matching -----------------------------------------------------------------


def test_one_climb_reached_from_two_different_routes() -> None:
    # Only the climb lines are compared: how each route got there does not
    # matter. The second walk is 15 m off the first, with other point spacing.
    a = (ClimbRef(1, 2), north(0, 1000))
    b = (ClimbRef(7, 0), north(0, 1000, east=15, step=7))
    (group,) = same_climbs([a, b])
    assert group.members == (ClimbRef(1, 2), ClimbRef(7, 0))
    assert group.min_score == pytest.approx(1.0)


def test_a_part_of_a_longer_climb_is_not_the_same_climb() -> None:
    long = (ClimbRef(1, 0), north(0, 1000))
    upper = (ClimbRef(2, 0), north(600, 1000))  # joins at 600 m: 40 %
    assert same_climbs([long, upper]) == ()


def test_a_parallel_climb_is_not_the_same_climb() -> None:
    a = (ClimbRef(1, 0), north(0, 1000))
    b = (ClimbRef(2, 0), north(0, 1000, east=300))
    assert same_climbs([a, b]) == ()


def test_lines_walked_opposite_ways_are_not_the_same_climb() -> None:
    # Two uphill sections cannot run opposite ways on one line unless their
    # elevations disagree; such a pair is refused rather than guessed.
    a = (ClimbRef(1, 0), north(0, 1000))
    b = (ClimbRef(2, 0), north(1000, 0))
    assert same_climbs([a, b]) == ()
    assert climbs_like(a[1], [b]) == []


def test_switchbacks_still_match() -> None:
    # Legs 30 m apart: the line runs along itself, so its direction is
    # unclear; both are uphill sections, so the pair is accepted.
    legs_x, legs_y = [], []
    for k in range(5):
        xs = np.arange(0, 201, 10.0)
        legs_x.append(xs if k % 2 == 0 else xs[::-1])
        legs_y.append(np.full(len(xs), 30.0 * k))
    x, y = np.concatenate(legs_x), np.concatenate(legs_y)
    a = (ClimbRef(1, 0), xy_track(x, y))
    b = (ClimbRef(2, 0), xy_track(x + 5, y - 5))
    (group,) = same_climbs([a, b])
    assert [m.track_id for m in group.members] == [1, 2]


def test_a_climb_walked_twice_on_one_activity_counts_twice() -> None:
    lap1 = (ClimbRef(1, 0), north(0, 1000))
    lap2 = (ClimbRef(1, 4), north(0, 1000, east=10))
    other = (ClimbRef(2, 1), north(0, 1000, east=-10))
    (group,) = same_climbs([lap1, lap2, other])
    assert group.members == (ClimbRef(1, 0), ClimbRef(1, 4), ClimbRef(2, 1))


def test_groups_and_members_keep_the_callers_order() -> None:
    lines = [
        (ClimbRef(5, 0), north(0, 800, east=2000)),
        (ClimbRef(3, 0), north(0, 1000)),
        (ClimbRef(4, 1), north(0, 800, east=2010)),
        (ClimbRef(1, 0), north(0, 1000, east=10)),
    ]
    assert refs(same_climbs(lines)) == [[(5, 0), (4, 1)], [(3, 0), (1, 0)]]
    assert refs(same_climbs(lines[::-1])) == [[(1, 0), (3, 0)], [(4, 1), (5, 0)]]


def test_climb_references_must_be_unique() -> None:
    line = north(0, 1000)
    with pytest.raises(ValueError, match="unique"):
        same_climbs([(ClimbRef(1, 0), line), (ClimbRef(1, 0), line)])


def test_climbs_like_one_climb() -> None:
    reference = north(0, 1000)
    lines = [
        (ClimbRef(2, 0), north(0, 1000, east=20)),
        (ClimbRef(3, 0), north(0, 400)),  # only a part of it
        (ClimbRef(4, 3), north(0, 1000, east=-5, step=13)),
    ]
    found = climbs_like(reference, lines)
    assert [r for r, _ in found] == [ClimbRef(2, 0), ClimbRef(4, 3)]
    assert all(score >= 0.8 for _, score in found)


# --- from an analysis ---------------------------------------------------------


def hike(east: float, approach: str) -> Track:
    """A flat kilometre (from the west or from the east), then 1 km north at
    20 % (+200 m), then a flat kilometre on: the climb is shared."""
    y_climb = np.arange(0.0, 1001.0, 10.0)
    flat = np.arange(1000.0, 0.0, -10.0)
    if approach == "west":
        x = np.concatenate([-flat, np.zeros(len(y_climb)), np.zeros(100)])
    else:
        x = np.concatenate([flat, np.zeros(len(y_climb)), np.zeros(100)])
    y = np.concatenate(
        [np.zeros(len(flat)), y_climb, 1000.0 + np.arange(10.0, 1001.0, 10.0)]
    )
    ele = np.concatenate(
        [np.full(len(flat), 500.0), 500.0 + 0.2 * y_climb, np.full(100, 700.0)]
    )
    base = xy_track(x + east, y)
    return make_track(
        base.lat_deg,
        base.lon_deg,
        ele=ele,
        kind=TrackKind.ACTIVITY,
        elevation_source=ElevationSource.GPS,
    )


def test_the_shared_climb_of_two_routes_from_their_analyses() -> None:
    params = AnalysisParams()
    lines = []
    for track_id, (east, approach) in enumerate([(0.0, "west"), (12.0, "east")], 1):
        track = hike(east, approach)
        analysis = analyse(track, params)
        up = [c for c in analysis.climbs if c.direction is Direction.UP]
        assert len(up) == 1
        lines += uphill_lines(
            track_id, track, analysis.climbs, params.distance_min_step_m
        )
    # The whole hikes overlap by a third only; their climbs are the same.
    (group,) = same_climbs(lines)
    assert [m.track_id for m in group.members] == [1, 2]
