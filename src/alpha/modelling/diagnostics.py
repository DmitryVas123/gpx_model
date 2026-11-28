"""Checks of what the personal speed models rest on (ADR-024).

-   **Trend checks:** does each route's implied speed factor trend with the
    route's steepness (DIN vertical/horizontal time) or its length (DIN
    reference time)? DIN assumes it does not. A trend means DIN's way of
    combining distance and climbing, or a constant pace, does not describe
    this hiker; the misspecification study found these checks flag a wrong
    model at about 5 % false alarms. Routes count once each.
-   **Extrapolation:** is a route steeper than every fitted route, or much
    longer? Prediction errors under a wrong model are largest there.

Both are descriptive: they change no fit and no estimate.
"""

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from alpha.domain.scenarios import DinAssumptions
from alpha.modelling.baseline import BaselineParams, MultiplierFit
from alpha.modelling.split import SplitFit


@dataclass(frozen=True)
class TrendCheck:
    against: Literal["steepness", "length"]
    spearman_rho: float  # route means of ln(implied factor) against the measure
    threshold: float  # |rho| above this is flagged: z / sqrt(n_routes - 1)
    n_routes: int
    flagged: bool


@dataclass(frozen=True)
class Extrapolation:
    route_ratio: float  # DIN vertical / horizontal time of the route
    max_fitted_ratio: float
    route_reference_s: float  # DIN moving time at the reference speeds
    max_fitted_reference_s: float
    length_factor: float
    steeper_than_fitted: bool
    longer_than_fitted: bool


def _ranks(values: list[float]) -> np.ndarray:
    x = np.asarray(values, dtype=float)
    ranks = np.empty(len(x))
    ranks[np.argsort(x, kind="stable")] = np.arange(len(x), dtype=float)
    for value in np.unique(x):
        tied = x == value
        ranks[tied] = ranks[tied].mean()  # ties share the mean rank
    return ranks


def spearman(a: list[float], b: list[float]) -> float:
    ra, rb = _ranks(a), _ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return 0.0
    return float(np.corrcoef(ra, rb)[0, 1])


def _route_values(
    fit: MultiplierFit, split: SplitFit
) -> list[tuple[float, float, float]]:
    """(mean ln k, mean ln ratio, mean ln reference time) per route group."""
    ratio = {
        r.sample.track_id: r.reference_vertical_s / r.reference_horizontal_s
        for r in split.samples
        if r.reference_horizontal_s > 0
    }
    groups: dict[int, list[tuple[float, float, float]]] = {}
    for r in fit.samples:
        if r.sample.track_id not in ratio or r.reference_moving_s <= 0:
            continue
        groups.setdefault(r.sample.group, []).append(
            (
                math.log(r.implied_multiplier),
                math.log(max(ratio[r.sample.track_id], 1e-6)),
                math.log(r.reference_moving_s),
            )
        )
    return [
        (
            float(np.mean([x[0] for x in values])),
            float(np.mean([x[1] for x in values])),
            float(np.mean([x[2] for x in values])),
        )
        for values in groups.values()
    ]


def trend_checks(
    fit: MultiplierFit, split: SplitFit, params: BaselineParams
) -> tuple[TrendCheck, ...]:
    """Empty until model 1 is fitted (the same route minimum)."""
    if fit.multiplier is None:
        return ()
    routes = _route_values(fit, split)
    n = len(routes)
    if n < 3:
        return ()
    threshold = params.trend_z / math.sqrt(n - 1)
    log_k = [r[0] for r in routes]
    steep = spearman(log_k, [r[1] for r in routes])
    length = spearman(log_k, [r[2] for r in routes])
    return (
        TrendCheck("steepness", steep, threshold, n, abs(steep) > threshold),
        TrendCheck("length", length, threshold, n, abs(length) > threshold),
    )


def reference_times(
    distance_m: float, ascent_m: float, descent_m: float, reference: DinAssumptions
) -> tuple[float, float]:
    """(horizontal, vertical) DIN time at the reference speeds, in seconds."""
    h = distance_m / reference.horizontal_speed_m_h * 3600
    v = (
        ascent_m / reference.ascent_rate_m_h + descent_m / reference.descent_rate_m_h
    ) * 3600
    return h, v


def extrapolation(
    distance_m: float,
    ascent_m: float,
    descent_m: float,
    split: SplitFit,
    params: BaselineParams,
) -> Extrapolation | None:
    """The route against the fitted routes; None without fitted routes."""
    fitted = [r for r in split.samples if r.reference_horizontal_s > 0]
    if not fitted:
        return None
    h, v = reference_times(distance_m, ascent_m, descent_m, params.reference)
    ratio = v / h if h > 0 else math.inf
    reference_s = max(h, v) + min(h, v) / 2
    max_ratio = max(r.reference_vertical_s / r.reference_horizontal_s for r in fitted)
    max_reference = max(
        max(r.reference_horizontal_s, r.reference_vertical_s)
        + min(r.reference_horizontal_s, r.reference_vertical_s) / 2
        for r in fitted
    )
    f = params.extrapolation_length_factor
    return Extrapolation(
        ratio,
        max_ratio,
        reference_s,
        max_reference,
        f,
        ratio > max_ratio,
        reference_s > f * max_reference,
    )
