"""Trend checks and extrapolation flags of the personal speeds (ADR-024)."""

from collections.abc import Callable

import pytest

from alpha.modelling import (
    ActivitySample,
    BaselineParams,
    MultiplierFit,
    SplitFit,
    TrendCheck,
    extrapolation,
    fit_speed_multiplier,
    fit_split_speeds,
    trend_checks,
)
from alpha.modelling.diagnostics import reference_times, spearman

PARAMS = BaselineParams(min_moving_s=0)
REF = PARAMS.reference

# (distance m, ascent m): steepness and length vary independently enough.
SHAPES = (
    (12_000, 300),
    (8_000, 900),
    (15_000, 600),
    (6_000, 1_100),
    (20_000, 400),
    (10_000, 700),
    (9_000, 200),
    (14_000, 1_000),
)


def din_s(d: float, up: float) -> float:
    h, v = reference_times(d, up, up, REF)
    return max(h, v) + min(h, v) / 2


def fits(time_of: Callable[[float, float], float]) -> tuple[MultiplierFit, SplitFit]:
    samples = [
        ActivitySample(i, i, None, None, d, up, up, time_of(d, up))
        for i, (d, up) in enumerate(SHAPES, 1)
    ]
    return fit_speed_multiplier(samples, PARAMS), fit_split_speeds(samples, PARAMS)


def checks(time_of: Callable[[float, float], float]) -> dict[str, TrendCheck]:
    one, two = fits(time_of)
    return {t.against: t for t in trend_checks(one, two, PARAMS)}


def test_a_din_hiker_shows_no_trend() -> None:
    result = checks(lambda d, up: din_s(d, up) / 1.4)
    assert set(result) == {"steepness", "length"}
    assert not any(t.flagged for t in result.values())
    assert result["steepness"].threshold == pytest.approx(1.96 / 7**0.5)


def test_slower_on_steep_routes_is_flagged() -> None:
    def time_of(d: float, up: float) -> float:
        h, v = reference_times(d, up, up, REF)
        return din_s(d, up) / 1.4 * (1 + 0.4 * v / h)

    result = checks(time_of)
    assert result["steepness"].flagged
    assert result["steepness"].spearman_rho < 0  # slower: smaller factor


def test_fatigue_is_flagged_by_length() -> None:
    def time_of(d: float, up: float) -> float:
        t = din_s(d, up) / 1.4
        return t * (1 + 0.15 * t / 3600)

    assert checks(time_of)["length"].flagged


def test_no_checks_before_model_1_is_fitted() -> None:
    samples = [ActivitySample(1, 1, None, None, 10_000, 500, 500, 10_000)]
    one, two = fit_speed_multiplier(samples, PARAMS), fit_split_speeds(samples, PARAMS)
    assert trend_checks(one, two, PARAMS) == ()


def test_extrapolation_flags() -> None:
    _, two = fits(lambda d, up: din_s(d, up) / 1.4)
    inside = extrapolation(10_000, 600, 600, two, PARAMS)
    assert inside is not None
    assert not inside.steeper_than_fitted and not inside.longer_than_fitted
    steep = extrapolation(4_000, 1_500, 1_500, two, PARAMS)
    assert steep is not None and steep.steeper_than_fitted
    assert steep.route_ratio > steep.max_fitted_ratio
    long = extrapolation(45_000, 1_200, 1_200, two, PARAMS)
    assert long is not None and long.longer_than_fitted and not long.steeper_than_fitted
    # The limit is a parameter.
    lenient = BaselineParams(min_moving_s=0, extrapolation_length_factor=10)
    relaxed = extrapolation(45_000, 1_200, 1_200, two, lenient)
    assert relaxed is not None and not relaxed.longer_than_fitted


def test_params_are_validated() -> None:
    with pytest.raises(ValueError):
        BaselineParams(trend_z=0)
    with pytest.raises(ValueError):
        BaselineParams(extrapolation_length_factor=0.9)


def test_spearman_with_ties() -> None:
    assert spearman([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(0.9486833, abs=1e-6)
    assert spearman([1, 1, 1], [1, 2, 3]) == 0.0
