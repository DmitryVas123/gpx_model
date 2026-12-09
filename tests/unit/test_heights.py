"""Height bands and climbing stretches (Phase 15.11): hand-made profiles
whose shares are known."""

from collections.abc import Sequence
from itertools import pairwise

import pytest

from alpha.domain.heights import HeightParams, height_profile
from alpha.domain.profile import ProfileBin


def bins(eles: Sequence[float], length_m: float = 50.0) -> list[ProfileBin]:
    """One bin per step between consecutive elevations."""
    return [
        ProfileBin(
            i,
            i * length_m,
            (i + 1) * length_m,
            a,
            b,
            b - a,
            100 * (b - a) / length_m,
            None,
        )
        for i, (a, b) in enumerate(pairwise(eles))
    ]


def minutes(n: int) -> list[float]:
    """Moving time at each boundary: one minute per bin."""
    return [60.0 * i for i in range(n + 1)]


def test_a_bin_across_a_band_edge_is_split_in_proportion() -> None:
    # 400 -> 600 m in one bin: half below 500, half above.
    h = height_profile(bins([400, 600]), 1.0, (1.0, 1.0), minutes(1))
    assert h is not None
    (upper, lower) = h.bands  # highest first
    assert (upper.from_m, upper.to_m, lower.from_m) == (500, 1000, 0)
    assert upper.distance_m == pytest.approx(25) and lower.distance_m == pytest.approx(
        25
    )
    assert upper.moving_s == pytest.approx(30) and lower.moving_s == pytest.approx(30)


def test_bands_add_up_to_the_route() -> None:
    eles = [900, 1000, 1200, 1600, 2100, 1800, 1400, 950]
    h = height_profile(bins(eles), 1.2, (1.0, 1.0), minutes(len(eles) - 1))
    assert h is not None
    assert sum(b.distance_m for b in h.bands) == pytest.approx(1.2 * 50 * 7)
    assert sum(b.moving_s for b in h.bands) == pytest.approx(7 * 60)
    assert [b.from_m for b in h.bands] == [2000, 1500, 1000, 500]


def test_a_flat_bin_on_an_edge_belongs_to_the_upper_band() -> None:
    h = height_profile(bins([500, 500]), 1.0, (1.0, 1.0), minutes(1))
    assert h is not None and [b.from_m for b in h.bands] == [500]


def test_small_dips_do_not_end_a_climb_but_a_real_descent_does() -> None:
    # Up 300 m with a 30 m dip, down 80 m (a real descent), up 150 m.
    eles = [1000, 1150, 1120, 1300, 1220, 1370]
    h = height_profile(bins(eles), 1.0, (1.0, 1.0), minutes(len(eles) - 1))
    assert h is not None
    first, second = h.stretches
    assert (first.from_elevation_m, first.to_elevation_m) == (1000, 1300)
    assert first.ascent_m == pytest.approx(330) and first.descent_m == pytest.approx(30)
    assert (first.start_distance_m, first.end_distance_m) == (0, 150)
    assert first.moving_s == pytest.approx(180)
    assert (second.from_elevation_m, second.to_elevation_m) == (1220, 1370)


def test_only_the_longest_climbs_are_listed_in_route_order() -> None:
    eles = [0, 200, 100, 250, 150, 650]  # climbs of 200, 150, and 500 m
    p = HeightParams(stretch_count=2)
    h = height_profile(bins(eles), 1.0, (1.0, 1.0), [0, 60, 70, 200, 210, 500], p)
    assert h is not None
    assert [x.to_elevation_m for x in h.stretches] == [250, 650]  # 130 s, 290 s


def test_small_climbs_are_not_listed() -> None:
    h = height_profile(bins([1000, 1080, 1000]), 1.0, (1.0, 1.0), minutes(2))
    assert h is not None and h.stretches == ()


def test_reversing_the_profile_turns_a_climb_into_none() -> None:
    eles = [1000, 1200, 1400]
    up = height_profile(bins(eles), 1.0, (1.0, 1.0), minutes(2))
    down = height_profile(bins(eles[::-1]), 1.0, (1.0, 1.0), minutes(2))
    assert up is not None and down is not None
    assert len(up.stretches) == 1 and down.stretches == ()
    assert [b.distance_m for b in up.bands] == [b.distance_m for b in down.bands]


def test_unknown_elevation_gives_none() -> None:
    b = bins([1000, 1100])
    missing = [ProfileBin(0, 0, 50, None, None, None, None, None)]
    assert height_profile(missing, 1.0, (1.0, 1.0), minutes(1)) is None
    assert height_profile(b, 1.0, (1.0, 1.0), minutes(2)) is None  # wrong length


def test_params_are_checked() -> None:
    with pytest.raises(ValueError):
        HeightParams(band_m=0)
