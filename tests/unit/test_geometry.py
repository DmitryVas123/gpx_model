"""Map geometry: simplification and distances along the profile axis."""

import math

import numpy as np
import pytest

from alpha.domain.geometry import track_geometry
from alpha.domain.profile import cumulative_distance_m
from tests.helpers import DEG_PER_METRE, LAT0, LON0, line_track, make_track

M_PER_DEG_LON = 1 / DEG_PER_METRE * math.cos(math.radians(LAT0))


def test_straight_line_keeps_only_its_ends() -> None:
    track = line_track(5.0, 1000.0)
    g = track_geometry(track, tolerance_m=1.0)
    (part,) = g.parts
    assert len(part.lat_deg) == 2
    assert g.point_count_raw == track.point_count
    assert part.distance_m[-1] == pytest.approx(cumulative_distance_m(track)[-1])


def test_corner_is_kept_and_wiggles_below_tolerance_are_dropped() -> None:
    # 500 m north, then 500 m east; 0.5 m sideways wiggle every other point.
    north = np.arange(0, 501, 10.0)
    east = np.arange(10, 501, 10.0)
    wiggle = np.where(np.arange(len(north)) % 2 == 1, 0.5, 0.0)
    lat = np.concatenate(
        [LAT0 + north * DEG_PER_METRE, np.full(len(east), LAT0 + 500 * DEG_PER_METRE)]
    )
    lon = np.concatenate([LON0 + wiggle / M_PER_DEG_LON, LON0 + east / M_PER_DEG_LON])
    track = make_track(lat.tolist(), lon.tolist())
    (part,) = track_geometry(track, tolerance_m=2.0).parts
    assert len(part.lat_deg) == 3  # start, corner, end
    assert part.lat_deg[1] == pytest.approx(LAT0 + 500 * DEG_PER_METRE)
    # With zero tolerance the wiggles stay.
    (full,) = track_geometry(track, tolerance_m=0.0).parts
    assert len(full.lat_deg) > 3


def test_source_segments_stay_separate() -> None:
    step = 10 * DEG_PER_METRE
    lat = [LAT0 + i * step for i in range(5)] + [
        LAT0 + (50 + i) * step for i in range(5)
    ]
    track = make_track(lat, segment=[0] * 5 + [1] * 5)
    g = track_geometry(track, tolerance_m=1.0)
    assert len(g.parts) == 2
    # The gap between segments adds no distance (profile axis).
    assert g.parts[1].distance_m[0] == pytest.approx(g.parts[0].distance_m[-1])


def test_distances_match_the_jitter_filtered_axis() -> None:
    track = line_track(1.0, 200.0)
    g = track_geometry(track, tolerance_m=0.0, min_step_m=3.0)
    axis = cumulative_distance_m(track, 3.0)
    part = g.parts[0]
    index = np.searchsorted(track.lat_deg, part.lat_deg)  # due north: unique
    assert np.allclose(part.distance_m, axis[index])
    assert part.distance_m[-1] == pytest.approx(axis[-1])


def test_empty_and_invalid() -> None:
    assert track_geometry(make_track([])).parts == ()
    with pytest.raises(ValueError):
        track_geometry(line_track(5.0, 50.0), tolerance_m=-1)


def test_closed_loop_keeps_its_far_point() -> None:
    angles = np.linspace(0, 2 * math.pi, 73)
    radius = 300.0
    lat = LAT0 + radius * np.sin(angles) * DEG_PER_METRE
    lon = LON0 + radius * (1 - np.cos(angles)) / M_PER_DEG_LON
    (part,) = track_geometry(
        make_track(lat.tolist(), lon.tolist()), tolerance_m=2.0
    ).parts
    assert len(part.lat_deg) > 10  # a circle needs many points


# --- positions along the profile axis (Phase 14.5) ---------------------------


def test_positions_at_interpolate_along_the_line() -> None:
    from alpha.domain.geometry import positions_at

    track = line_track(10.0, 1000.0, lambda d: 500 + d / 10)
    total = float(cumulative_distance_m(track)[-1])
    start, mid, end, beyond = positions_at(track, (0.0, 255.0, total, total + 50))
    assert start.lat_deg == pytest.approx(LAT0)
    assert start.ele_m == pytest.approx(500)
    # 255 m north of the start, halfway between two points 10 m apart.
    assert (mid.lat_deg - LAT0) / DEG_PER_METRE == pytest.approx(255, abs=0.5)
    assert mid.ele_m == pytest.approx(525.5, abs=0.1)
    assert mid.lon_deg == pytest.approx(LON0)
    assert end.lat_deg == pytest.approx(float(track.lat_deg[-1]))
    assert beyond.distance_m == pytest.approx(total)  # clamped to the end


def test_positions_at_handle_missing_elevation_and_segments() -> None:
    from alpha.domain.geometry import positions_at

    # Two source segments with a 500 m jump between them: no distance accrues
    # across the boundary, so 150 m lies in the second segment.
    lat = [LAT0 + i * 100 * DEG_PER_METRE for i in (0, 1, 6, 7)]
    track = make_track(lat, ele=[np.nan, np.nan, 700.0, np.nan], segment=[0, 0, 1, 1])
    a, b = positions_at(track, (50.0, 150.0))
    assert a.ele_m is None
    assert (b.lat_deg - LAT0) / DEG_PER_METRE == pytest.approx(650, abs=1)
    assert b.ele_m == 700.0  # the one known neighbour
    assert positions_at(make_track([]), (1.0,)) == ()
