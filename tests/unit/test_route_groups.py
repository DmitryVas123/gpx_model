"""Same-route groups by shape (Phase 15.1, ADR-032): hand-made lines and
loops whose matches are known."""

import itertools

import numpy as np
import pytest

from alpha.domain.overlap import overlap, same_direction
from alpha.domain.route_groups import (
    RouteGroupParams,
    _footprints,
    _share_bound,
    complete_linkage,
    pair_scores,
    route_groups,
)
from alpha.domain.track import Track
from tests.helpers import DEG_PER_METRE, LAT0, LON0, make_track

EAST = DEG_PER_METRE / np.cos(np.radians(LAT0))  # degrees of longitude per metre


def xy_track(x: np.ndarray, y: np.ndarray) -> Track:
    return make_track(LAT0 + y * DEG_PER_METRE, LON0 + x * EAST)


def north(start: float, end: float, east: float = 0.0, step: float = 10.0) -> Track:
    y = (
        np.arange(start, end + 1e-9, step)
        if end >= start
        else np.arange(start, end - 1e-9, -step)
    )
    return xy_track(np.full(len(y), east), y)


def square(side: float = 500.0, start_at: int = 0, reverse: bool = False) -> Track:
    """A closed square loop, one point every 10 m, starting at point
    ``start_at`` (another corner or side is another start of the same loop)."""
    s = np.arange(0.0, side, 10.0)
    zero, full = np.zeros_like(s), np.full_like(s, side)
    x = np.concatenate([s, full, side - s, zero])
    y = np.concatenate([zero, s, full, side - s])
    x, y = np.roll(x, -start_at), np.roll(y, -start_at)
    x, y = np.append(x, x[0]), np.append(y, y[0])
    if reverse:
        x, y = x[::-1], y[::-1]
    return xy_track(x, y)


def ids(groups: tuple) -> list[list[int]]:  # type: ignore[type-arg]
    return [[m.track_id for m in g.members] for g in groups]


# --- direction ----------------------------------------------------------------


def test_direction_of_a_line_and_its_reverse() -> None:
    line = north(0, 2000)
    assert same_direction(north(0, 2000, east=20, step=7), line) is True
    assert same_direction(north(2000, 0), line) is False


def test_a_loop_started_elsewhere_keeps_its_direction() -> None:
    loop = square()
    assert same_direction(square(start_at=120), loop) is True  # wraps once
    assert same_direction(square(start_at=120, reverse=True), loop) is False


def test_an_out_and_back_has_no_clear_direction() -> None:
    there = np.arange(0.0, 1000.0 + 1e-9, 10.0)
    y = np.concatenate([there, there[::-1][1:]])
    out_and_back = xy_track(np.zeros_like(y), y)
    assert same_direction(out_and_back, out_and_back) is None
    beside = xy_track(np.full_like(y, 12.0), y)
    assert same_direction(beside, out_and_back) is None
    # The line itself, walked one way, has a direction.
    assert same_direction(north(0, 1000, east=12), north(0, 1000)) is True


def test_far_lines_have_no_direction() -> None:
    assert same_direction(north(0, 2000, east=500), north(0, 2000)) is None


# --- complete linkage ---------------------------------------------------------


def test_a_chain_does_not_join_its_ends() -> None:
    # 1 ~ 2 and 2 ~ 3, but 1 and 3 do not match: the stronger pair wins.
    scores = {(1, 2): 0.85, (2, 3): 0.9, (1, 3): 0.5}
    assert complete_linkage([1, 2, 3], scores, 0.8) == [(2, 3)]


def test_ties_go_to_the_lower_ids() -> None:
    scores = {(1, 2): 0.9, (2, 3): 0.9, (1, 3): 0.5}
    assert complete_linkage([3, 2, 1], scores, 0.8) == [(1, 2)]


def test_every_member_matches_every_other() -> None:
    scores = {(1, 2): 0.95, (1, 3): 0.9, (2, 3): 0.85, (3, 4): 0.99}
    # (3, 4) first; then (1, 2); {1, 2} with {3, 4} fails (1-4 missing).
    assert complete_linkage([1, 2, 3, 4], scores, 0.8) == [(1, 2), (3, 4)]
    scores |= {(1, 4): 0.8, (2, 4): 0.8}
    assert complete_linkage([1, 2, 3, 4], scores, 0.8) == [(1, 2, 3, 4)]


def test_singletons_are_not_groups() -> None:
    assert complete_linkage([1, 2], {(1, 2): 0.79}, 0.8) == []
    assert complete_linkage([], {}, 0.8) == []


def _linkage_by_all_pairs(
    ids: list[int], scores: dict[tuple[int, int], float], min_share: float
) -> list[tuple[int, ...]]:
    """The first version: every pair of groups on every merge."""
    groups: list[tuple[int, ...]] = [(i,) for i in sorted(set(ids))]
    while True:
        candidates = []
        for k, a in enumerate(groups):
            for b in groups[k + 1 :]:
                link = min(
                    scores.get((min(i, j), max(i, j)), 0.0) for i in a for j in b
                )
                if link >= min_share:
                    candidates.append((-link, a, b))
        if not candidates:
            break
        _, a, b = min(candidates)
        groups = sorted([g for g in groups if g not in (a, b)] + [tuple(sorted(a + b))])
    return [g for g in groups if len(g) >= 2]


@pytest.mark.parametrize("seed", range(40))
def test_linkage_over_matches_only_equals_all_pairs(seed: int) -> None:
    # Phase 16.2 looks only at groups joined by a match; the groups and the
    # tie-breaking must stay those of comparing every pair.
    rng = np.random.default_rng(seed)
    n = int(rng.integers(2, 14))
    values = [0.5, 0.79, 0.8, 0.85, 0.9, 0.95, 1.0]  # ties on purpose
    scores = {
        (i, j): float(rng.choice(values))
        for i, j in itertools.combinations(range(1, n + 1), 2)
        if rng.random() < 0.5
    }
    ids = list(range(1, n + 1))
    expected = _linkage_by_all_pairs(ids, scores, 0.8)
    assert complete_linkage(ids, scores, 0.8) == expected
    assert complete_linkage(ids[::-1], scores, 0.8) == expected


# --- route groups ---------------------------------------------------------------


def test_same_line_both_ways_is_one_group_with_directions() -> None:
    tracks = [
        (5, north(0, 2000)),
        (2, north(2000, 0, east=15)),  # the other way, 15 m beside it
        (9, north(0, 2000, east=-10, step=4)),
    ]
    (group,) = route_groups(tracks)
    # Members keep the caller's order; the first is the reference.
    assert [(m.track_id, m.same_direction) for m in group.members] == [
        (5, True),
        (2, False),
        (9, True),
    ]
    assert group.min_score == 1.0


def test_a_part_of_the_route_or_a_far_route_is_not_the_same_route() -> None:
    tracks = [
        (1, north(0, 2000)),
        (2, north(0, 1000)),  # half of it: 1 on 2 is about 0.5
        (3, north(0, 2000, east=300)),  # parallel, too far
    ]
    assert route_groups(tracks) == ()
    assert pair_scores(tracks, RouteGroupParams()) == {}  # ruled out by cells
    scores = pair_scores(tracks, RouteGroupParams(min_share=0.5))
    assert scores[(1, 2)] == pytest.approx(0.5 + 50 / 2000, abs=0.02)
    assert (1, 3) not in scores and (2, 3) not in scores  # 300 m apart


def test_two_routes_make_two_groups() -> None:
    tracks = [
        (1, square()),
        (2, north(0, 3000, east=2000)),
        (3, square(start_at=50, reverse=True)),
        (4, north(3000, 0, east=2010)),
    ]
    assert ids(route_groups(tracks)) == [[1, 3], [2, 4]]


def test_the_input_order_does_not_change_the_groups() -> None:
    tracks = [
        (1, north(0, 2000)),
        (2, north(0, 2000, east=30)),
        (3, north(0, 2000, east=60)),  # matches 2, not 1 (60 m > 50 m)
        (4, north(0, 1900, east=10)),
        (5, square()),
    ]
    expected = sorted(sorted(g) for g in ids(route_groups(tracks)))
    for order in itertools.permutations(tracks):
        got = sorted(sorted(g) for g in ids(route_groups(list(order))))
        assert got == expected
    assert expected == [[1, 2, 4]]  # the chain 1 ~ 2 ~ 3 stops at 2


def test_duplicate_points_change_nothing() -> None:
    a = north(0, 2000)
    doubled = make_track(
        np.repeat(a.lat_deg, 2), np.repeat(a.lon_deg, 2)
    )  # every point twice
    (g1,) = route_groups([(1, a), (2, north(2000, 0))])
    (g2,) = route_groups([(1, doubled), (2, north(2000, 0))])
    assert g1 == g2


@pytest.mark.parametrize("latitude", [0.0, 46.0, 70.0, -55.0])
def test_the_cell_bound_never_falls_below_the_share(latitude: float) -> None:
    """Pairs are skipped on an upper bound of their shares (ADR-032): it must
    hold for lines at any distance and angle, wobbly or straight."""
    rng = np.random.default_rng(7)
    east = DEG_PER_METRE / np.cos(np.radians(latitude))
    p = RouteGroupParams()
    for _ in range(40):
        n = int(rng.integers(20, 200))
        heading = rng.uniform(0, 2 * np.pi, 2)
        xy: list[tuple[np.ndarray, np.ndarray]] = []
        for h in heading:
            steps = rng.uniform(2, 40, n)
            turn = h + np.cumsum(rng.normal(0, 0.3, n))
            x = np.cumsum(steps * np.cos(turn)) + rng.uniform(-80, 80)
            y = np.cumsum(steps * np.sin(turn)) + rng.uniform(-80, 80)
            if xy and rng.random() < 0.5:  # a noisy copy, up to ~70 m off
                x0, y0 = xy[0]
                x = x0 + rng.uniform(-50, 50) + rng.normal(0, 10, n)
                y = y0 + rng.uniform(-50, 50) + rng.normal(0, 10, n)
            xy.append((x, y))
        lines = [
            make_track(latitude + y * DEG_PER_METRE, LON0 + x * east) for x, y in xy
        ]
        feet = _footprints([(1, lines[0]), (2, lines[1])], p)
        o = overlap(lines[0], lines[1], p.overlap_params)
        assert _share_bound(feet[1], feet[2]) >= o.a_on_b
        assert _share_bound(feet[2], feet[1]) >= o.b_on_a


def test_a_track_without_points_is_alone() -> None:
    tracks = [(1, make_track([])), (3, north(0, 500)), (4, north(0, 500))]
    assert ids(route_groups(tracks)) == [[3, 4]]


def test_ids_must_be_unique_and_params_valid() -> None:
    with pytest.raises(ValueError, match="unique"):
        route_groups([(1, north(0, 100)), (1, north(0, 100))])
    for bad in (
        {"min_share": 0.0},
        {"max_distance_m": 0.0},
        {"direction_share": 0.5},
        {"direction_min_steps": 0},
    ):
        with pytest.raises(ValueError):
            RouteGroupParams(**bad)
