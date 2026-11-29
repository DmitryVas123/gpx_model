"""Small profiles for the track list (Phase 11), on hand-made bins."""

import pytest

from alpha.domain.profile import ProfileBin, profile_preview


def bins(eles: list[tuple[float | None, float | None]]) -> list[ProfileBin]:
    return [
        ProfileBin(i, 100.0 * i, 100.0 * (i + 1), a, b, None, None, None)
        for i, (a, b) in enumerate(eles)
    ]


def test_points_are_evenly_spaced_and_linear_within_bins() -> None:
    profile = bins([(500.0, 520.0), (520.0, 600.0)])  # 200 m long
    assert profile_preview(profile, 5) == (500.0, 510.0, 520.0, 560.0, 600.0)


def test_unknown_elevation_stays_unknown() -> None:
    profile = bins([(500.0, 510.0), (None, None), (530.0, 540.0)])
    preview = profile_preview(profile, 4)  # at 0, 100, 200, 300 m
    assert preview == (500.0, 510.0, None, 540.0)
    assert profile_preview(bins([(None, None)]), 3) is None
    assert profile_preview([], 3) is None


def test_points_are_checked() -> None:
    with pytest.raises(ValueError, match="points"):
        profile_preview(bins([(1.0, 2.0)]), 1)
