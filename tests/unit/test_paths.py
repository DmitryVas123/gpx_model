"""Path type and surface matching (ADR-025), on hand-made networks."""

import math
from itertools import pairwise

import numpy as np
import pytest

from alpha.domain.paths import (
    BinPath,
    PathNetwork,
    PathParams,
    compare_paths,
    covered,
    match_bins,
    summarize,
    surface_group,
)
from alpha.domain.profile import build_profile
from tests.helpers import DEG_PER_METRE, LAT0, LON0, line_track

M_PER_DEG_LON = 1 / DEG_PER_METRE * math.cos(math.radians(LAT0))


def network(
    ways: list[tuple[list[tuple[float, float]], str, str | None]],
    coverage: tuple[tuple[np.ndarray, ...], ...] = (),
) -> PathNetwork:
    """Ways given as (points in metres east/north of LAT0/LON0, highway, surface)."""
    cols: list[list[float]] = [[], [], [], [], []]
    for index, (points, _, _) in enumerate(ways):
        for (e1, n1), (e2, n2) in pairwise(points):
            cols[0].append(LON0 + e1 / M_PER_DEG_LON)
            cols[1].append(LAT0 + n1 * DEG_PER_METRE)
            cols[2].append(LON0 + e2 / M_PER_DEG_LON)
            cols[3].append(LAT0 + n2 * DEG_PER_METRE)
            cols[4].append(index)
    lon1, lat1, lon2, lat2 = (np.asarray(c, dtype=np.float64) for c in cols[:4])
    return PathNetwork(
        lon1,
        lat1,
        lon2,
        lat2,
        np.asarray(cols[4], dtype=np.int32),
        tuple(w[1] for w in ways),
        tuple(w[2] for w in ways),
        tuple(None for _ in ways),
        coverage,
    )


TRACK = line_track(10.0, 1000.0)  # due north from LAT0/LON0, 1 km
BINS = build_profile(TRACK, 50.0)


def test_track_on_a_way_matches_it() -> None:
    net = network([([(0, -50), (0, 1050)], "path", "gravel")])
    result = match_bins(TRACK, BINS, net)
    assert len(result) == len(BINS) and all(b.status == "matched" for b in result)
    assert {b.category for b in result} == {"path"}
    assert max(b.offset_m or 0 for b in result) < 0.5
    s = summarize(result)
    assert s.matched_m == pytest.approx(1000, rel=1e-3) and s.by_surface_group_m == {
        "unpaved": pytest.approx(1000, rel=1e-3)
    }


def test_distance_limit() -> None:
    beside = network([([(30, -50), (30, 1050)], "track", "asphalt")])
    assert {b.status for b in match_bins(TRACK, BINS, beside)} == {"unmatched"}
    wide = match_bins(TRACK, BINS, beside, PathParams(max_distance_m=40))
    assert {b.status for b in wide} == {"matched"}
    assert wide[0].offset_m == pytest.approx(30, abs=0.5)
    with pytest.raises(ValueError):
        PathParams(max_distance_m=0)


def test_nearest_way_wins_and_halves_can_differ() -> None:
    net = network(
        [
            ([(5, -50), (5, 500)], "path", None),  # first half, 5 m away
            ([(12, -50), (12, 1050)], "residential", "asphalt"),  # whole length, 12 m
        ]
    )
    result = match_bins(TRACK, BINS, net)
    first, second = result[:10], result[10:]
    assert {b.category for b in first} == {"path"}
    assert {b.category for b in second} == {"road"}
    s = summarize(result)
    assert s.by_category_m == {
        "path": pytest.approx(500, rel=1e-3),
        "road": pytest.approx(500, rel=1e-3),
    }
    assert s.by_surface_m == {
        "none": pytest.approx(500, rel=1e-3),
        "asphalt": pytest.approx(500, rel=1e-3),
    }


def test_outside_the_data_is_not_covered() -> None:
    # Coverage: only the southern 500 m (a box from -100 to 500 m north).
    def at(e: float, n: float) -> tuple[float, float]:
        return LON0 + e / M_PER_DEG_LON, LAT0 + n * DEG_PER_METRE

    ring = np.array([at(-100, -100), at(100, -100), at(100, 500), at(-100, 500)])
    net = network([([(0, -50), (0, 1050)], "path", None)], coverage=((ring,),))
    s = summarize(match_bins(TRACK, BINS, net))
    assert s.matched_m == pytest.approx(
        500, rel=1e-3
    ) and s.not_covered_m == pytest.approx(500, rel=1e-3)
    assert s.unmatched_m == 0


def test_summary_of_a_section_splits_bins() -> None:
    bins = (
        BinPath(0, 50, "matched", "path", "rock"),
        BinPath(50, 100, "unmatched"),
        BinPath(100, 150, "matched", "steps", "concrete"),
    )
    s = summarize(bins, 25, 125)
    assert s.total_m == pytest.approx(100)
    assert s.by_category_m == {"path": pytest.approx(25), "steps": pytest.approx(25)}
    assert s.unmatched_m == pytest.approx(50)


def test_categories_and_surfaces() -> None:
    assert BinPath(0, 1, "matched", "motorway").category == "other"
    assert BinPath(0, 1, "matched", "footway").category == "path"
    assert surface_group("paving_stones") == "paved"
    assert surface_group("scree") == "unpaved"
    assert surface_group(None) == surface_group("weird") == "unknown"


def test_polygon_with_a_hole() -> None:
    outer = np.array([(0, 0), (10, 0), (10, 10), (0, 10)], dtype=float)
    hole = np.array([(4, 4), (6, 4), (6, 6), (4, 6)], dtype=float)
    inside = covered(
        np.array([2.0, 5.0, 12.0]), np.array([2.0, 5.0, 5.0]), ((outer, hole),)
    )
    assert inside.tolist() == [True, False, False]


def test_compare_paths_of_plan_and_activity() -> None:
    plan = summarize(
        (
            BinPath(0, 100, "matched", "path", "gravel"),
            BinPath(100, 150, "matched", "track", "asphalt"),
        )
    )
    activity = summarize(
        (
            BinPath(0, 50, "matched", "path", "gravel"),
            BinPath(50, 150, "matched", "track", None),
            BinPath(150, 200, "unmatched"),
        )
    )
    c = compare_paths(plan, activity)
    rows = {r.key: (r.a_m, r.b_m, r.delta_m) for r in c.by_category}
    assert rows == {
        "path": pytest.approx((100, 50, -50)),
        "track": pytest.approx((50, 100, 50)),
    }
    assert [r.key for r in c.by_category] == ["path", "track"]  # tie: by name
    groups = {r.key: (r.a_m, r.b_m) for r in c.by_surface_group}
    assert groups == {
        "unpaved": pytest.approx((100, 50)),
        "unknown": pytest.approx((0, 100)),  # absent on the plan: 0 m there
        "paved": pytest.approx((50, 0)),
    }
    assert [r.key for r in c.by_surface_group] == ["unknown", "unpaved", "paved"]
    assert c.b.unmatched_m == pytest.approx(50) and c.a.unmatched_m == 0
