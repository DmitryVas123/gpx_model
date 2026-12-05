"""Timeline of a planned route (Phase 14.1): moving time from the start to
the top of each climb, the highest point, and the end."""

import numpy as np
import pytest

from alpha.domain.analysis import analyse
from alpha.domain.scenarios import DIN_33466_STANDARD, run_scenarios, timeline
from tests.helpers import DEG_PER_METRE, LAT0, make_track


def up_and_down() -> tuple[np.ndarray, np.ndarray]:
    """3 km north: 1.5 km climbing 300 m, then 1.5 km down 300 m (10 m steps)."""
    norths = np.arange(0, 3001, 10.0)
    ele = np.where(norths <= 1500, 500 + norths * 0.2, 800 - (norths - 1500) * 0.2)
    return norths, ele


def test_last_point_equals_the_scenario_and_times_never_decrease() -> None:
    norths, ele = up_and_down()
    track = make_track(LAT0 + norths * DEG_PER_METRE, ele=ele)
    result = run_scenarios(analyse(track), DIN_33466_STANDARD)
    points = result.timeline
    kinds = [p.kind for p in points]
    assert kinds[0] == "start" and kinds[-1] == "end"
    assert "top" in kinds or "highest" in kinds
    for k in range(len(result.scenarios)):
        times = [p.moving_s[k] for p in points]
        assert times == sorted(times)  # never decreasing
        assert times[0] == 0.0
        assert times[-1] == pytest.approx(result.scenarios[k].breakdown.moving_s)
    # The top is about half way; climbing takes longer than descending.
    top = next(p for p in points if p.kind in ("top", "highest"))
    assert abs(top.distance_m - 1500) <= 50
    baseline = [s.label for s in result.scenarios].index("baseline")
    assert top.moving_s[baseline] > points[-1].moving_s[baseline] / 2
    # Faster speeds give earlier times at every point.
    assert all(p.moving_s[0] <= p.moving_s[baseline] <= p.moving_s[2] for p in points)


def test_no_elevation_no_timeline() -> None:
    norths, _ = up_and_down()
    track = make_track(LAT0 + norths * DEG_PER_METRE)
    analysis = analyse(track)
    assert analysis.summary.ascent_m is None
    assert timeline(analysis, DIN_33466_STANDARD, (1.0,)) == ()
