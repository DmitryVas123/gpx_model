"""Pacing by gradient band and along the way (Phase 15.2, ADR-033).

The hike: 9 km due north, one point every 2 m (a few seconds apart, as a
watch records; the moving detector looks at a 20 s window). The first 3 km climb 10 %
(300 m), the middle 3 km are flat, the last 3 km descend 10 %. Each step
takes exactly its DIN 33466 standard time (4 km/h, 300 m/h up, 500 m/h
down; the larger of horizontal and vertical time plus half the smaller):

-   up 0.2 m per 2 m: 1.8 s horizontal, 2.4 s vertical -> 2.4 + 0.9 = 3.3 s;
-   flat: 1.8 s;
-   down 0.2 m per 2 m: 1.8 s horizontal, 1.44 s vertical -> 1.8 + 0.72 =
    2.52 s.

Each third is uniform, so its DIN time is the sum of its steps: 4950 s,
2700 s, and 3780 s, and every speed factor is exactly 1.
"""

import numpy as np
import pytest

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.pacing import PacingParams, moving_s_per_bin, pacing
from alpha.domain.track import Track
from tests.helpers import DEG_PER_METRE, LAT0, make_track

# The fixture's metres per degree differ from the geodesic distance by about
# 2e-5, so bin edges fall a hair off the 3 km marks.
REL = 1e-3
STEP_M = 2.0
UP_S, FLAT_S, DOWN_S = 3.3, 1.8, 2.52


def hike(
    slow_last_third: float = 1.0,
    stop_at_m: float | None = None,
    stop_s: float = 600.0,
    with_time: bool = True,
    with_ele: bool = True,
) -> Track:
    north = np.arange(0.0, 9000.0 + 1e-9, STEP_M)
    ele = 1000 + np.where(
        north <= 3000,
        north * 0.1,
        np.where(north <= 6000, 300.0, 300 - (north - 6000) * 0.1),
    )
    step = np.where(
        north[1:] <= 3000,
        UP_S,
        np.where(north[1:] <= 6000, FLAT_S, DOWN_S / slow_last_third),
    )
    time = np.concatenate(([0.0], np.cumsum(step)))
    lat = LAT0 + north * DEG_PER_METRE
    if stop_at_m is not None:  # stand still for stop_s at that point
        k = int(stop_at_m / STEP_M)
        lat = np.insert(lat, k + 1, lat[k])
        ele = np.insert(ele, k + 1, ele[k])
        time = np.insert(
            time + np.where(np.arange(len(time)) > k, stop_s, 0.0),
            k + 1,
            time[k] + stop_s,
        )
    return make_track(
        lat,
        ele=ele if with_ele else None,
        time=time if with_time else None,
    )


def run(track: Track, params: PacingParams | None = None):  # type: ignore[no-untyped-def]
    analysis = analyse(track, AnalysisParams())
    return analysis, pacing(track, analysis, params)


def test_every_third_at_the_din_standard_has_factor_one() -> None:
    analysis, p = run(hike())
    assert p is not None
    assert [round(x.distance_m) for x in p.parts] == [3000, 3000, 3000]
    assert [x.moving_s for x in p.parts] == pytest.approx([4950, 2700, 3780], rel=REL)
    assert [x.din_moving_s for x in p.parts] == pytest.approx(
        [4950, 2700, 3780], rel=REL
    )
    assert [x.speed_factor for x in p.parts] == pytest.approx([1, 1, 1], rel=REL)
    assert p.last_to_first == pytest.approx(1.0, rel=REL)
    assert [(x.ascent_m, x.descent_m) for x in p.parts] == [
        pytest.approx((300, 0), rel=REL),
        pytest.approx((0, 0), abs=0.01),  # a bin straddles the boundary
        pytest.approx((0, 300), rel=REL),
    ]
    assert analysis.summary.moving_time_s is not None
    assert p.moving_s == pytest.approx(analysis.summary.moving_time_s, abs=UP_S)


def test_a_slower_last_third_shows_in_its_factor_only() -> None:
    _, p = run(hike(slow_last_third=0.8))  # 20 % slower speed downhill
    assert p is not None
    assert [x.speed_factor for x in p.parts] == pytest.approx([1, 1, 0.8], rel=REL)
    assert p.last_to_first == pytest.approx(0.8, rel=REL)
    # Below the synthetic chance range 0.82-1.07 (ADR-033).
    assert p.last_to_first_beyond_chance is True
    _, steady = run(hike())
    assert steady is not None and steady.last_to_first_beyond_chance is False


def test_a_stop_is_not_moving_time() -> None:
    _, plain = run(hike())
    _, stopped = run(hike(stop_at_m=4500, stop_s=600))
    assert plain is not None and stopped is not None
    middle = stopped.parts[1]
    assert middle.not_moving_s == pytest.approx(600, abs=1)
    assert middle.moving_s == pytest.approx(2700, rel=REL)
    assert [x.speed_factor for x in stopped.parts] == pytest.approx([1, 1, 1], rel=REL)
    assert stopped.parts[0].not_moving_s == pytest.approx(0, abs=1e-6)


def test_bands_by_gradient() -> None:
    _, p = run(hike())
    assert p is not None
    bands = {b.band: b for b in p.bands}
    assert [b.band for b in p.bands][-1] == "unknown"
    up, flat, down = bands["5..15"], bands["-5..5"], bands["-15..-5"]
    assert (up.distance_m, flat.distance_m, down.distance_m) == pytest.approx(
        (3000, 3000, 3000), rel=REL
    )
    assert up.speed_m_s == pytest.approx(3000 / 4950, rel=REL)
    assert up.vertical_m_h == pytest.approx(300 / 4950 * 3600, rel=REL)  # 218 m/h
    assert flat.speed_m_s == pytest.approx(10 / 9, rel=REL)
    assert down.vertical_m_h == pytest.approx(300 / 3780 * 3600, rel=REL)  # 286 m/h
    assert bands["25..40"].distance_m == 0 and bands["25..40"].speed_m_s is None


def test_more_parts() -> None:
    _, p = run(hike(slow_last_third=0.8), PacingParams(parts=6))
    assert p is not None
    assert [round(x.distance_m) for x in p.parts] == [1500] * 6
    assert [x.speed_factor for x in p.parts] == pytest.approx(
        [1, 1, 1, 1, 0.8, 0.8], rel=REL
    )
    assert p.last_to_first_beyond_chance is None  # measured for 3 parts only


def test_a_planned_route_has_no_pacing() -> None:
    _, p = run(hike(with_time=False))
    assert p is None


def test_without_elevation_times_are_known_but_not_the_factor() -> None:
    _, p = run(hike(with_ele=False))
    assert p is not None
    assert [x.moving_s for x in p.parts] == pytest.approx([4950, 2700, 3780], rel=REL)
    assert all(x.din_moving_s is None and x.speed_factor is None for x in p.parts)
    assert p.last_to_first is None
    unknown = p.bands[-1]
    assert unknown.band == "unknown" and unknown.distance_m == pytest.approx(
        9000, rel=REL
    )
    assert unknown.climb_m is None and unknown.vertical_m_h is None


def test_duplicate_points_change_nothing() -> None:
    t = hike()
    doubled = make_track(
        np.repeat(t.lat_deg, 2),
        ele=np.repeat(t.ele_raw_m, 2),
        time=np.repeat(t.time_utc_s, 2),
    )
    _, a = run(t)
    _, b = run(doubled)
    assert a is not None and b is not None
    assert [x.moving_s for x in b.parts] == pytest.approx([x.moving_s for x in a.parts])
    assert b.last_to_first == pytest.approx(a.last_to_first)


def test_a_recording_gap_is_neither_moving_nor_inside_a_bin() -> None:
    # Two source segments: 0-4.5 km and 4.5-9 km, the second an hour later.
    t = hike()
    split = int(4500 / STEP_M) + 1
    time = t.time_utc_s.copy()
    time[split:] += 3600
    segments = [0] * split + [1] * (t.point_count - split)
    gapped = make_track(t.lat_deg, ele=t.ele_raw_m, time=time, segment=segments)
    analysis, p = run(gapped)
    assert p is not None and analysis.summary.moving_time_s is not None
    assert p.moving_s == pytest.approx(analysis.summary.moving_time_s, abs=UP_S)
    assert sum(x.not_moving_s for x in p.parts) < 60  # the hour is not in a bin


def test_moving_seconds_per_bin_add_up() -> None:
    t = hike(stop_at_m=2000)
    analysis = analyse(t, AnalysisParams())
    per_bin = moving_s_per_bin(t, analysis.profile, analysis)
    assert per_bin is not None and len(per_bin) == len(analysis.profile)
    assert (per_bin >= 0).all()
    # Up to the last step: a final point inside the 3 m jitter filter adds no
    # distance, so its time falls outside the bins (documented in pacing.py).
    assert per_bin.sum() == pytest.approx(analysis.summary.moving_time_s, abs=UP_S)


def test_params_are_checked() -> None:
    for bad in (1, 11):
        with pytest.raises(ValueError):
            PacingParams(parts=bad)


def test_a_track_shorter_than_its_parts_has_no_ratio() -> None:
    # 60 m: two profile bins, so at most two of six parts get a bin.
    t = hike()
    short = make_track(t.lat_deg[:31], ele=t.ele_raw_m[:31], time=t.time_utc_s[:31])
    _, p = run(short, PacingParams(parts=6))
    assert p is not None and len(p.parts) == 2
    _, one = run(
        make_track(t.lat_deg[:20], ele=t.ele_raw_m[:20], time=t.time_utc_s[:20])
    )
    assert one is not None and len(one.parts) == 1 and one.last_to_first is None
