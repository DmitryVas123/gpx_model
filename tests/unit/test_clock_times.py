"""Estimated clock times from a start time (Phase 15.4)."""

import pytest

from alpha.domain.analysis import analyse
from alpha.domain.scenarios import (
    clock_times,
    din_assumptions,
    format_clock,
    parse_start_time,
    run_scenarios,
)
from tests.helpers import line_track


def test_parse_and_format() -> None:
    assert parse_start_time("10:00") == 36_000
    assert parse_start_time(" 7:05 ") == 7 * 3600 + 300
    for bad in ("24:00", "10:60", "10", "10:5", "ab:cd", "", "-1:00"):
        with pytest.raises(ValueError):
            parse_start_time(bad)
    assert format_clock(36_000) == "10:00"
    assert format_clock(36_029) == "10:00" and format_clock(36_031) == "10:01"
    assert format_clock(86_400 + 3600) == "01:00 +1 d"


def test_breaks_are_spread_and_the_end_is_start_plus_duration() -> None:
    track = line_track(10, 4000, lambda d: 500 + d / 10)  # 4 km, +400 m
    analysis = analyse(track)
    result = run_scenarios(analysis, din_assumptions(break_s=1800, delay_s=600))
    start = parse_start_time("09:30")
    clocks = clock_times(result, start)
    assert len(clocks) == len(result.timeline)
    assert clocks[0] == (start,) * len(result.scenarios)  # the start
    for j, s in enumerate(result.scenarios):
        assert clocks[-1][j] == pytest.approx(start + s.estimated_duration_s)
        # Before the end, breaks in proportion to the moving time so far.
        for point, row in zip(result.timeline, clocks, strict=True):
            share = point.moving_s[j] / s.breakdown.moving_s
            assert row[j] == pytest.approx(start + point.moving_s[j] + 2400 * share)
    # Slower scenarios end later.
    ends = {s.label: clocks[-1][j] for j, s in enumerate(result.scenarios)}
    assert ends["faster"] < ends["baseline"] < ends["slower"]
    with pytest.raises(ValueError):
        clock_times(result, 86_400)
