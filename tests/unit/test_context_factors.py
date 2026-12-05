"""Context factors (Phase 12.4, ADR-030): the fit recovers known effects on
hand-made samples, respects its gates, and refuses notes it cannot separate."""

import math

import pytest

from alpha.domain.scenarios import ScenarioInputs, din33466_breakdown
from alpha.modelling import (
    ActivitySample,
    BaselineParams,
    ContextParams,
    ContextSample,
    FitStatus,
    fit_context_factors,
)

BP = BaselineParams()
SHAPE = (10_000.0, 600.0, 600.0)
REF_S = din33466_breakdown(ScenarioInputs(*SHAPE), BP.reference).moving_s
LOOSE = ContextParams(min_with=2, min_with_routes=2, min_without_routes=2)


def sample(i: int, route: int, k: float, notes: set[str]) -> ContextSample:
    d, up, down = SHAPE
    s = ActivitySample(i, route, None, None, d, up, down, REF_S / k)
    return ContextSample(s, frozenset(notes))


def test_exact_data_gives_the_true_factors() -> None:
    # k = 1.4 without notes; mud x0.8; poles no effect; 12 routes.
    samples = []
    for i in range(12):
        notes = {"condition:mud"} if i % 3 == 0 else set()
        if i % 2 == 0:
            notes.add("equipment:poles")
        k = 1.4 * (0.8 if "condition:mud" in notes else 1.0)
        samples.append(sample(i, i, k, notes))
    fit = fit_context_factors(samples, LOOSE)
    assert fit.status is FitStatus.FITTED
    assert fit.multiplier == pytest.approx(1.4)
    by = {f.note: f for f in fit.factors}
    assert by["condition:mud"].factor == pytest.approx(0.8)
    assert by["equipment:poles"].factor == pytest.approx(1.0)
    assert (by["condition:mud"].n_with, by["condition:mud"].n_with_routes) == (4, 4)
    lo, hi = by["condition:mud"].interval or (0, 0)
    assert lo == pytest.approx(0.8) and hi == pytest.approx(0.8)  # no noise
    assert fit.validation is not None
    assert fit.validation.median_abs_error == pytest.approx(0.0, abs=1e-9)
    assert fit.validation.median_abs_error_without > 0.05


def test_noise_gives_an_interval_around_the_estimate() -> None:
    samples = []
    wiggle = [1.03, 0.97, 1.01, 0.99, 1.02, 0.98, 1.0, 1.04, 0.96, 1.01]
    for i, w in enumerate(wiggle):
        mud = i < 5
        samples.append(
            sample(
                i,
                i,
                1.4 * (0.85 if mud else 1.0) * w,
                {"condition:mud"} if mud else set(),
            )
        )
    f = fit_context_factors(samples, LOOSE).factors[0]
    assert f.status is FitStatus.FITTED and f.factor is not None and f.interval
    assert f.interval[0] < f.factor < f.interval[1]
    assert f.interval[0] < 0.85 < f.interval[1]
    # By hand: mean ln k with mud minus without.
    with_ = [math.log(1.4 * 0.85 * w) for w in wiggle[:5]]
    without = [math.log(1.4 * w) for w in wiggle[5:]]
    assert f.factor == pytest.approx(math.exp(sum(with_) / 5 - sum(without) / 5))


def test_gates_say_not_enough_data() -> None:
    samples = [
        sample(i, i, 1.4, {"condition:wet"} if i < 3 else set()) for i in range(10)
    ]
    fit = fit_context_factors(samples)  # defaults: 8 activities on 5 routes
    assert fit.status is FitStatus.NOT_ENOUGH_DATA and fit.multiplier is None
    (wet,) = fit.factors
    assert wet.status is FitStatus.NOT_ENOUGH_DATA and wet.factor is None
    assert (wet.n_with, wet.n_with_routes, wet.n_without_routes) == (3, 3, 7)

    # Many activities on few routes are not enough: routes count.
    repeated = [sample(i, i % 3, 1.4, {"condition:wet"}) for i in range(9)]
    repeated += [sample(10 + i, 10 + i, 1.4, set()) for i in range(6)]
    wet = fit_context_factors(repeated).factors[0]
    assert wet.status is FitStatus.NOT_ENOUGH_DATA and wet.n_with_routes == 3


def test_notes_that_always_come_together_are_not_identifiable() -> None:
    samples = []
    for i in range(12):
        snowy = i % 2 == 0
        notes = {"condition:snow", "equipment:traction"} if snowy else set()
        if i == 1:
            notes = {"equipment:traction"}  # nearly always together
        samples.append(sample(i, i, 1.4 * (0.75 if snowy else 1.0), notes))
    fit = fit_context_factors(samples, LOOSE)
    by = {f.note: f for f in fit.factors}
    assert by["condition:snow"].status is FitStatus.NOT_IDENTIFIABLE
    assert by["condition:snow"].overlaps_with == ("equipment:traction",)
    assert by["equipment:traction"].factor is None
    assert fit.status is FitStatus.NOT_IDENTIFIABLE


def test_too_few_routes_overall() -> None:
    samples = [
        sample(i, i % 2, 1.4, {"condition:mud"} if i % 2 else set()) for i in range(8)
    ]
    fit = fit_context_factors(samples, LOOSE)  # 2 routes < min_groups 5
    assert fit.status is FitStatus.NOT_ENOUGH_DATA


def test_no_notes_no_factors() -> None:
    fit = fit_context_factors([sample(i, i, 1.4, set()) for i in range(6)])
    assert fit.factors == () and fit.status is FitStatus.NOT_ENOUGH_DATA
    assert fit_context_factors([]).n_activities == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_with": 1},
        {"min_with_routes": 1},
        {"min_without_routes": 0},
        {"max_overlap": 0},
    ],
)
def test_params_are_checked(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        ContextParams(**kwargs)  # type: ignore[arg-type]
