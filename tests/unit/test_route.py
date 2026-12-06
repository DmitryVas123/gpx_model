"""A planned route with its way back (Phase 15, ADR-032)."""

import math

import numpy as np
import pytest

from alpha.domain.analysis import analyse
from alpha.domain.profile import cumulative_distance_m
from alpha.domain.route import (
    end_to_start_m,
    reversed_track,
    there_and_back,
    with_way_back,
)
from alpha.domain.scenarios import DIN_33466_STANDARD, run_scenarios
from alpha.domain.track import Track
from tests.helpers import DEG_PER_METRE, LAT0, line_track, make_track


def uphill() -> Track:
    """2 km due north, climbing 200 m evenly (one way)."""
    return line_track(10, 2000, lambda d: 500 + d / 10)


def test_reversing_twice_gives_the_route_back() -> None:
    t = make_track(
        [LAT0, LAT0 + 0.001, LAT0 + 0.002, LAT0 + 0.003],
        ele=[1, 2, 3, 4],
        segment=[0, 0, 2, 2],
    )
    r = reversed_track(t)
    assert list(r.source_segment) == [0, 0, 2, 2]
    assert list(r.ele_raw_m) == [4, 3, 2, 1]
    rr = reversed_track(r)
    assert np.array_equal(rr.lat_deg, t.lat_deg)
    assert np.array_equal(rr.source_segment, t.source_segment)


def test_there_and_back_doubles_distance_and_balances_elevation() -> None:
    route = uphill()
    one = analyse(route).summary
    joined = there_and_back(route)
    both = analyse(joined.track).summary
    n = route.point_count
    assert joined.track.point_count == 2 * n - 1  # the turnaround once
    assert joined.turnaround_index == n - 1
    assert joined.gap_m == 0 and joined.end_to_start_m == 0
    assert both.distance_m == pytest.approx(2 * one.distance_m, rel=1e-9)
    assert one.ascent_m is not None and both.ascent_m is not None
    assert both.ascent_m == pytest.approx(one.ascent_m, abs=1)
    assert both.descent_m == pytest.approx(one.ascent_m, abs=1)
    # One source segment through the turnaround; no timestamps.
    assert set(joined.track.source_segment) == {0}
    assert np.all(np.isnan(joined.track.time_utc_s))


def test_there_and_back_keeps_source_segments_in_order() -> None:
    t = make_track(
        [LAT0 + i * 100 * DEG_PER_METRE for i in range(6)],
        ele=[0, 10, 20, 30, 40, 50],
        segment=[0, 0, 0, 1, 1, 1],
    )
    joined = there_and_back(t).track
    # out: 0 0 0 1 1 1, back: 1 1 (continues) 2 2 2
    assert list(joined.source_segment) == [0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2]
    assert list(joined.ele_raw_m) == [0, 10, 20, 30, 40, 50, 40, 30, 20, 10, 0]


def test_another_plan_is_reversed_when_drawn_the_other_way() -> None:
    route = uphill()
    # A way down drawn from the start up to near the turnaround (wrong way
    # round), 50 m east of the route.
    east = 50 * DEG_PER_METRE
    back = make_track(
        [LAT0 + i * 100 * DEG_PER_METRE for i in range(21)],
        lon=[8.0 + east] * 21,
        ele=[500 + i * 10 for i in range(21)],
    )
    joined = with_way_back(route, back)
    assert joined.back_reversed
    # A degree of longitude is shorter than one of latitude by cos(latitude).
    assert joined.gap_m == pytest.approx(50 * math.cos(math.radians(LAT0)), rel=0.01)
    assert joined.end_to_start_m < 50
    t = joined.track
    assert t.point_count == route.point_count + back.point_count
    # The way back is its own source segment: the gap is not counted.
    assert int(t.source_segment[route.point_count]) == 1
    d = cumulative_distance_m(t)
    assert d[route.point_count] == d[route.point_count - 1]
    assert t.ele_raw_m[-1] == 500  # reversed: ends at the bottom


def test_another_plan_in_its_own_direction_is_kept() -> None:
    route = uphill()
    top = route.lat_deg[-1]
    back = make_track([top, top - 0.005, LAT0], ele=[700, 600, 500])
    joined = with_way_back(route, back)
    assert not joined.back_reversed and joined.gap_m == pytest.approx(0, abs=1e-6)


def test_short_routes_are_refused_and_end_to_start() -> None:
    one = make_track([LAT0])
    with pytest.raises(ValueError):
        there_and_back(one)
    with pytest.raises(ValueError):
        with_way_back(uphill(), one)
    assert end_to_start_m(make_track([])) is None
    assert end_to_start_m(uphill()) == pytest.approx(2000, rel=0.01)


def test_timeline_marks_the_turnaround_and_the_way_back() -> None:
    route = uphill()
    joined = there_and_back(route)
    analysis = analyse(joined.track)
    d = cumulative_distance_m(joined.track, analysis.params.distance_min_step_m)
    marks = ((float(d[joined.turnaround_index]), "turnaround"), (float(d[-1]), "back"))
    result = run_scenarios(analysis, DIN_33466_STANDARD, timeline_marks=marks)
    kinds = [p.kind for p in result.timeline]
    assert kinds[0] == "start" and kinds[-1] == "back"
    assert "turnaround" in kinds
    turn = result.timeline[kinds.index("turnaround")]
    assert turn.distance_m == pytest.approx(2000, abs=60)
    # The end equals the scenario; the turnaround comes before it.
    base = [s.label for s in result.scenarios].index("baseline")
    end = result.timeline[-1].moving_s[base]
    assert end == pytest.approx(result.scenarios[base].breakdown.moving_s)
    assert turn.moving_s[base] < end
    # Without marks, nothing changes.
    plain = run_scenarios(analysis, DIN_33466_STANDARD)
    assert "turnaround" not in [p.kind for p in plain.timeline]
