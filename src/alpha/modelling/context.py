"""Context factors: how much a noted condition or piece of equipment goes
with a different pace (Phase 12.4, ADR-030).

Model, on top of the personal speed multiplier (ADR-016)::

    ln k_i = ln k + sum_j b_j * x_ij + e_i

``k_i`` is the activity's implied multiplier (DIN 33466 reference moving
time / observed moving time), ``x_ij`` is 1 when the user noted ``j`` for
the activity, and ``exp(b_j)`` is the *context factor*: 0.85 means the pace
was 15 % lower with that note than without, other notes held equal.

-   Least squares on activities; intervals are cluster-robust by route
    (activities on one route share its terrain, so they are not
    independent), with Student t on routes - 1 degrees of freedom.
-   A note enters the fit only with enough activities and routes with *and*
    without it (``ContextParams``); two notes that nearly always come
    together cannot be told apart and are reported as not identifiable.
-   Validated by leaving one route out, against the same fit without notes
    (model 1's geometric mean).

Descriptive: a factor says what went together in the user's activities,
not what caused it. The gates come from the simulation study in ADR-030.
"""

import math
from dataclasses import dataclass

import numpy as np

from alpha.domain.scenarios import ScenarioInputs, din33466_breakdown
from alpha.modelling.baseline import (
    ActivitySample,
    BaselineParams,
    FitStatus,
    t975,
)


@dataclass(frozen=True)
class ContextSample:
    sample: ActivitySample
    notes: frozenset[str]  # e.g. "condition:mud", "equipment:poles"


@dataclass(frozen=True)
class ContextParams:
    """Gates for a context factor (ADR-030, from the simulation study)."""

    min_with: int = 8  # activities with the note
    min_with_routes: int = 5  # distinct routes with the note
    min_without_routes: int = 5  # distinct routes without it
    # Two notes whose indicator columns correlate above this cannot be told
    # apart (e.g. snow and microspikes): neither gets a factor.
    max_overlap: float = 0.7

    def __post_init__(self) -> None:
        if self.min_with < 2 or self.min_with_routes < 2:
            raise ValueError("min_with and min_with_routes must be >= 2")
        if self.min_without_routes < 2:
            raise ValueError("min_without_routes must be >= 2")
        if not 0 < self.max_overlap <= 1:
            raise ValueError("max_overlap must be in (0, 1]")


@dataclass(frozen=True)
class ContextFactor:
    note: str
    status: FitStatus
    n_with: int  # activities with the note
    n_with_routes: int
    n_without_routes: int
    factor: float | None = None  # exp(b): pace with / without the note
    interval: tuple[float, float] | None = None  # 95 %
    overlaps_with: tuple[str, ...] = ()  # when not identifiable


@dataclass(frozen=True)
class ContextValidation:
    folds: int  # routes left out in turn
    median_abs_error: float  # with the factors, predicted / observed - 1
    median_abs_error_without: float  # the same fit without notes


@dataclass(frozen=True)
class ContextFit:
    status: FitStatus  # fitted when at least one factor is
    n_activities: int
    n_routes: int
    factors: tuple[ContextFactor, ...]  # every note seen, fitted or not
    multiplier: float | None = None  # exp(ln k): no note
    validation: ContextValidation | None = None


def _log_implied(s: ActivitySample, params: BaselineParams) -> float:
    reference = din33466_breakdown(
        ScenarioInputs(s.distance_m, s.ascent_m, s.descent_m), params.reference
    ).moving_s
    return math.log(reference / s.moving_time_s)


def _solve(x: np.ndarray, y: np.ndarray) -> np.ndarray | None:
    """Least squares; None when the design is rank-deficient."""
    if np.linalg.matrix_rank(x) < x.shape[1]:
        return None
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    return np.asarray(beta, dtype=np.float64)


def _cluster_cov(x: np.ndarray, residuals: np.ndarray, groups: list[int]) -> np.ndarray:
    """Cluster-robust covariance (CR1) by route."""
    n, p = x.shape
    bread = np.linalg.inv(x.T @ x)
    meat = np.zeros((p, p))
    clusters = sorted(set(groups))
    for g in clusters:
        rows = [i for i, gi in enumerate(groups) if gi == g]
        score = x[rows].T @ residuals[rows]
        meat += np.outer(score, score)
    g_count = len(clusters)
    correction = g_count / (g_count - 1) * (n - 1) / max(1, n - p)
    return np.asarray(correction * bread @ meat @ bread, dtype=np.float64)


def fit_context_factors(
    samples: list[ContextSample],
    params: ContextParams | None = None,
    baseline: BaselineParams | None = None,
) -> ContextFit:
    p = params or ContextParams()
    b = baseline or BaselineParams()
    groups = [c.sample.group for c in samples]
    routes = set(groups)
    notes = sorted({n for c in samples for n in c.notes})

    def counts(note: str) -> tuple[int, int, int]:
        with_ = [c for c in samples if note in c.notes]
        with_routes = {c.sample.group for c in with_}
        without_routes = {c.sample.group for c in samples if note not in c.notes}
        return len(with_), len(with_routes), len(without_routes)

    def gate(note: str) -> bool:
        n, r_with, r_without = counts(note)
        return (
            n >= p.min_with
            and r_with >= p.min_with_routes
            and r_without >= p.min_without_routes
        )

    candidates = [n for n in notes if gate(n)]
    columns = {
        n: np.array([1.0 if n in c.notes else 0.0 for c in samples]) for n in candidates
    }
    overlaps: dict[str, list[str]] = {n: [] for n in candidates}
    for i, a in enumerate(candidates):
        for other in candidates[i + 1 :]:
            ca, cb = columns[a], columns[other]
            if ca.std() == 0 or cb.std() == 0:
                continue
            if abs(float(np.corrcoef(ca, cb)[0, 1])) > p.max_overlap:
                overlaps[a].append(other)
                overlaps[other].append(a)
    fitted_notes = [n for n in candidates if not overlaps[n]]

    def unfitted(note: str, status: FitStatus) -> ContextFactor:
        n, r_with, r_without = counts(note)
        return ContextFactor(
            note,
            status,
            n,
            r_with,
            r_without,
            overlaps_with=tuple(overlaps.get(note, ())),
        )

    enough_routes = len(routes) >= b.min_groups
    if not samples or not enough_routes or not fitted_notes:
        return ContextFit(
            status=FitStatus.NOT_ENOUGH_DATA
            if not any(overlaps.values())
            else FitStatus.NOT_IDENTIFIABLE,
            n_activities=len(samples),
            n_routes=len(routes),
            factors=tuple(
                unfitted(
                    n,
                    FitStatus.NOT_IDENTIFIABLE
                    if overlaps.get(n)
                    else FitStatus.NOT_ENOUGH_DATA,
                )
                for n in notes
            ),
        )

    y = np.array([_log_implied(c.sample, b) for c in samples])
    x = np.column_stack([np.ones(len(samples))] + [columns[n] for n in fitted_notes])
    beta = _solve(x, y)
    if beta is None:
        return ContextFit(
            status=FitStatus.NOT_IDENTIFIABLE,
            n_activities=len(samples),
            n_routes=len(routes),
            factors=tuple(unfitted(n, FitStatus.NOT_IDENTIFIABLE) for n in notes),
        )
    residuals = y - x @ beta
    cov = _cluster_cov(x, residuals, groups)
    t = t975(len(routes) - 1)

    factors: list[ContextFactor] = []
    for note in notes:
        if note not in fitted_notes:
            status = (
                FitStatus.NOT_IDENTIFIABLE
                if overlaps.get(note)
                else FitStatus.NOT_ENOUGH_DATA
            )
            factors.append(unfitted(note, status))
            continue
        j = fitted_notes.index(note) + 1
        se = math.sqrt(max(0.0, float(cov[j, j])))
        n, r_with, r_without = counts(note)
        factors.append(
            ContextFactor(
                note,
                FitStatus.FITTED,
                n,
                r_with,
                r_without,
                factor=math.exp(float(beta[j])),
                interval=(
                    math.exp(float(beta[j]) - t * se),
                    math.exp(float(beta[j]) + t * se),
                ),
            )
        )

    return ContextFit(
        status=FitStatus.FITTED,
        n_activities=len(samples),
        n_routes=len(routes),
        factors=tuple(factors),
        multiplier=math.exp(float(beta[0])),
        validation=_validate(x, y, groups),
    )


def _validate(x: np.ndarray, y: np.ndarray, groups: list[int]) -> ContextValidation:
    """Leave one route out: refit on the others, predict the held-out
    activities' moving time ratio (exp of the log error)."""
    with_notes: list[float] = []
    without: list[float] = []
    clusters = sorted(set(groups))
    for g in clusters:
        held = np.array([gi == g for gi in groups])
        train_x, train_y = x[~held], y[~held]
        beta = _solve(train_x, train_y)
        # Route means first, as model 1 does: a route counts once.
        means: dict[int, list[float]] = {}
        for value, gi in zip(
            train_y.tolist(), [gi for gi in groups if gi != g], strict=True
        ):
            means.setdefault(gi, []).append(value)
        k0 = float(np.mean([np.mean(v) for v in means.values()]))
        for i in np.flatnonzero(held):
            # A moving-time prediction error: observed k_i vs. predicted k.
            without.append(abs(math.exp(y[i] - k0) - 1))
            if beta is not None:
                with_notes.append(abs(math.exp(y[i] - float(x[i] @ beta)) - 1))
            else:  # the held-out route carried all of a note: no prediction
                with_notes.append(abs(math.exp(y[i] - k0) - 1))
    return ContextValidation(
        folds=len(clusters),
        median_abs_error=float(np.median(with_notes)),
        median_abs_error_without=float(np.median(without)),
    )
