"""Personal speed models under model misspecification (issue #2, ADR-024).

The first study (scripts/simulate_baseline.py, ADR-021) generated moving
times with DIN 33466 itself, the model ALPHA fits. That shows parameter
recovery and identifiability, but it flatters the models: real hiking need
not follow DIN. Here the true moving times come from *other* time models,
and ALPHA's unchanged models 1 and 2 are fitted to them:

    din         control: DIN 33466 itself, as in the first study
    tobler      Tobler's hiking function per route section
    naismith    distance time + ascent time, added (no max/min rule)
    langmuir    Naismith with descent corrections by steepness
    fatigue     DIN, but 5 % slower per hour beyond 3 hours
    asymmetric  separate up and down factors (x1.7 up, x1.0 down)
    heavy-tail  DIN with Student-t day-to-day noise and slow outliers

For each scenario, number of routes, and route mix it reports:
-   parameter recovery against the pseudo-true DIN factors (the best DIN fit
    to many noise-free routes of the same hiker);
-   prediction error for new typical, steep, flat, and long routes;
-   coverage of the 95 % range for a new hike;
-   how often model 2 is fitted, not identifiable, and chosen;
-   leave-one-route-out error against the real test error (is LOO honest?);
-   how often a residual trend check flags the model ("rejection").

Route shapes come from the default profile's fit (only aggregates are
printed) or from an invented set. Nothing is written.

    python scripts/simulate_misspecification.py            # all scenarios
    python scripts/simulate_misspecification.py --reps 30  # quick look
"""

import argparse
import math
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from alpha.application.baseline import (
    BaselineNotFittedError,
    BaselineView,
    personal_assumptions,
)
from alpha.domain.analysis import AnalysisParams
from alpha.modelling import (
    ActivitySample,
    BaselineParams,
    FitStatus,
    fit_speed_multiplier,
    fit_split_speeds,
)
from alpha.modelling.split import _fit_two

ROOT = Path(__file__).resolve().parents[1]
REF = BaselineParams().reference
H, U, D = REF.horizontal_speed_m_h, REF.ascent_rate_m_h, REF.descent_rate_m_h
INVENTED = ((9000, 600), (12000, 900), (14000, 1100), (7000, 700), (16000, 800))
PERSON = 1.45  # the hiker is this much faster than each model's reference

Shape = tuple[float, float, float]  # horizontal distance, ascent, descent (m)


# --- routes as sections -----------------------------------------------------------


@dataclass(frozen=True)
class Route:
    """Sections of (horizontal metres, gradient as a fraction). Their sums
    give the shape ALPHA fits on."""

    sections: tuple[tuple[float, float], ...]

    @property
    def shape(self) -> Shape:
        d = sum(h for h, _ in self.sections)
        up = sum(h * g for h, g in self.sections if g > 0)
        down = -sum(h * g for h, g in self.sections if g < 0)
        return d, up, down


def route_for(shape: Shape, rng: np.random.Generator) -> Route:
    """A plausible profile with the shape: 1-3 climbs and descents of 8-35 %
    gradient, the rest nearly flat."""
    d, up, down = shape
    sections: list[tuple[float, float]] = []
    for total, sign in ((up, 1.0), (down, -1.0)):
        if total <= 0:
            continue
        k = int(rng.integers(1, 4))
        shares = rng.dirichlet(np.ones(k))
        for share in shares:
            g = float(rng.uniform(0.08, 0.35))
            sections.append((total * share / g, sign * g))
    hilly = sum(h for h, _ in sections)
    if hilly > 0.9 * d:  # too steep to fit: steepen every climb and descent
        f = hilly / (0.9 * d)
        sections = [(h / f, g * f) for h, g in sections]
    rest = d - sum(h for h, _ in sections)
    sections.append((rest, 0.0))
    order = rng.permutation(len(sections))
    return Route(tuple(sections[i] for i in order))


# --- true time models -----------------------------------------------------------


def din_s(
    shape: Shape, kh: float = 1.0, k_up: float = 1.0, k_down: float = 1.0
) -> float:
    d, up, down = shape
    h = d / (H * kh) * 3600
    v = (up / (U * k_up) + down / (D * k_down)) * 3600
    return max(h, v) + min(h, v) / 2


def tobler_s(route: Route) -> float:
    """Tobler (1993): 6 exp(-3.5 |g + 0.05|) km/h along the horizontal."""
    return sum(
        h / (6000 * math.exp(-3.5 * abs(g + 0.05))) * 3600 for h, g in route.sections
    )


def naismith_s(route: Route) -> float:
    """5 km/h on the distance plus 600 m/h of ascent, added."""
    d, up, _ = route.shape
    return (d / 5000 + up / 600) * 3600


def langmuir_s(route: Route) -> float:
    """Naismith, then per 300 m of descent: -10 min on 5-12 degree slopes,
    +10 min on steeper ones (Langmuir)."""
    t = naismith_s(route)
    for h, g in route.sections:
        if g >= 0:
            continue
        degrees = math.degrees(math.atan(-g))
        drop = h * -g
        if 5 <= degrees <= 12:
            t -= drop / 300 * 600
        elif degrees > 12:
            t += drop / 300 * 600
    return t


def fatigue_s(route: Route) -> float:
    t = din_s(route.shape)
    return t * (1 + 0.05 * max(0.0, t / 3600 - 3))


@dataclass(frozen=True)
class Scenario:
    name: str
    mean_s: Callable[[Route], float]  # noise-free moving time of the hiker
    noise: str = "lognormal"  # or "heavy"


SCENARIOS = (
    Scenario("din", lambda r: din_s(r.shape) / PERSON),
    Scenario("tobler", lambda r: tobler_s(r) / PERSON),
    Scenario("naismith", lambda r: naismith_s(r) / PERSON),
    Scenario("langmuir", lambda r: langmuir_s(r) / PERSON),
    Scenario("fatigue", lambda r: fatigue_s(r) / PERSON),
    Scenario("asymmetric", lambda r: din_s(r.shape, 1.3, 1.7, 1.0)),
    Scenario("heavy-tail", lambda r: din_s(r.shape) / PERSON, "heavy"),
)


def noisy(
    mean: float, scenario: Scenario, sigma: float, rng: np.random.Generator
) -> float:
    if scenario.noise == "heavy":
        # Student t (3 df) scaled to the same spread, plus 5 % slow days.
        z = float(rng.standard_t(3)) / math.sqrt(3.0)
        slow = 1.3 if rng.random() < 0.05 else 1.0
        return mean * math.exp(sigma * z) * slow
    return mean * math.exp(float(rng.normal(0, sigma)))


# --- route mixes -----------------------------------------------------------------


def similar(base: Shape, rng: np.random.Generator) -> Shape:
    d, up, down = base
    fd, fa = np.exp(rng.normal(0, 0.2, 2))
    return d * fd, up * fa, down * fa


def steep(base: Shape, rng: np.random.Generator) -> Shape:
    d, up, down = similar(base, rng)
    return d * 0.6, up * 1.6, down * 1.6


def flat(base: Shape, rng: np.random.Generator) -> Shape:
    d, up, down = similar(base, rng)
    return d * 1.2, up * 0.2, down * 0.2


def long(base: Shape, rng: np.random.Generator) -> Shape:
    d, up, down = similar(base, rng)
    return d * 2.0, up * 2.0, down * 2.0


MIXES: dict[str, tuple[Callable[[Shape, np.random.Generator], Shape], ...]] = {
    "similar": (),
    "+2 steep": (steep, steep),
}
TESTS = {"typical": similar, "steep": steep, "flat": flat, "long": long}


def routes(
    bases: Sequence[Shape], n: int, mix: str, rng: np.random.Generator
) -> list[Route]:
    special = MIXES[mix]
    out = []
    for i in range(n):
        base = bases[int(rng.integers(len(bases)))]
        variant = special[i] if i < len(special) else similar
        out.append(route_for(variant(base, rng), rng))
    return out


def samples(times: Sequence[float], rs: Sequence[Route]) -> list[ActivitySample]:
    return [
        ActivitySample(i + 1, i + 1, None, None, *r.shape, t)
        for i, (r, t) in enumerate(zip(rs, times, strict=True))
    ]


# --- measurements ---------------------------------------------------------------


def _ref_hv(shape: Shape) -> tuple[float, float]:
    d, up, down = shape
    return d / H * 3600, (up / U + down / D) * 3600


def pseudo_true(
    scenario: Scenario, bases: Sequence[Shape], mix: str, seed: int
) -> tuple[float, float]:
    """(kh, kv) of the best DIN fit to 300 noise-free routes of this hiker."""
    rng = np.random.default_rng(seed)
    rs = routes(bases, 300, mix, rng)
    hv = np.array([_ref_hv(r.shape) for r in rs])
    obs = np.array([scenario.mean_s(r) for r in rs])
    ln_kh, ln_kv, _ = _fit_two(hv[:, 0], hv[:, 1], obs, list(range(len(rs))))
    return math.exp(ln_kh), math.exp(ln_kv)


def _ranks(values: Sequence[float]) -> np.ndarray:
    """Ranks with ties averaged (as Spearman's coefficient requires)."""
    x = np.asarray(values, dtype=float)
    order = np.argsort(x, kind="stable")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(len(x), dtype=float)
    for value in np.unique(x):
        tied = x == value
        ranks[tied] = ranks[tied].mean()
    return ranks


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    ra, rb = _ranks(a), _ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return 0.0
    return float(np.corrcoef(ra, rb)[0, 1])


@dataclass
class Tally:
    runs: int = 0
    m2_fitted: int = 0
    not_identifiable: int = 0
    chose_m2: int = 0
    kh_err: list[float] = field(default_factory=list)  # vs pseudo-true, |ln|
    kv_err: list[float] = field(default_factory=list)
    err: dict[str, list[float]] = field(default_factory=lambda: {t: [] for t in TESTS})
    signed: dict[str, list[float]] = field(
        default_factory=lambda: {t: [] for t in TESTS}
    )
    covered: int = 0
    tested: int = 0
    loo: list[float] = field(default_factory=list)  # chosen model's LOO median
    actual: list[float] = field(default_factory=list)  # the same on new noisy hikes
    flag_ratio: int = 0  # residual trend vs vertical/horizontal mix
    flag_length: int = 0  # residual trend vs route length


def run(
    scenario: Scenario,
    bases: Sequence[Shape],
    n: int,
    mix: str,
    reps: int,
    sigma: float,
    seed: int,
    truth: tuple[float, float],
) -> Tally:
    rng = np.random.default_rng(seed)
    tests = {
        k: [route_for(f(bases[i % len(bases)], rng), rng) for i in range(25)]
        for k, f in TESTS.items()
    }
    t = Tally()
    params = BaselineParams()
    threshold = 1.96 / math.sqrt(max(n - 1, 1))
    for _ in range(reps):
        rs = routes(bases, n, mix, rng)
        obs = [noisy(scenario.mean_s(r), scenario, sigma, rng) for r in rs]
        s = samples(obs, rs)
        one = fit_speed_multiplier(s, params)
        two = fit_split_speeds(s, params)
        t.runs += 1
        if two.status is FitStatus.NOT_IDENTIFIABLE:
            t.not_identifiable += 1
        if two.horizontal_factor and two.vertical_factor:
            t.m2_fitted += 1
            t.kh_err.append(abs(math.log(two.horizontal_factor / truth[0])))
            t.kv_err.append(abs(math.log(two.vertical_factor / truth[1])))
        # "Rejection": the implied factor of each hike trends with the route.
        log_k = [math.log(r.implied_multiplier) for r in one.samples]
        if len(log_k) >= 5:
            mixes = [
                math.log(max(_ref_hv(r.shape)[1], 1) / _ref_hv(r.shape)[0]) for r in rs
            ]
            lengths = [r.reference_moving_s for r in one.samples]
            t.flag_ratio += abs(spearman(log_k, mixes)) > threshold
            t.flag_length += abs(spearman(log_k, lengths)) > threshold
        view = BaselineView(one, two, (), AnalysisParams(), params)
        try:
            pa = personal_assumptions(view)
        except BaselineNotFittedError:
            continue
        t.chose_m2 += pa.model == "split"
        a = pa.assumptions
        faster, _, slower = pa.range_multipliers
        kh = a.horizontal_speed_m_h / H
        k_up, k_down = a.ascent_rate_m_h / U, a.descent_rate_m_h / D
        observed_errors = []  # like LOO: against noisy hikes on similar routes
        for kind, test_routes in tests.items():
            for r in test_routes:
                mean = scenario.mean_s(r)
                predicted = din_s(r.shape, kh, k_up, k_down)
                e = predicted / mean - 1
                t.err[kind].append(abs(e))
                t.signed[kind].append(e)
                observed = noisy(mean, scenario, sigma, rng)
                t.covered += predicted / faster <= observed <= predicted / slower
                t.tested += 1
                if kind != "long":
                    observed_errors.append(abs(predicted / observed - 1))
        t.actual.append(float(np.median(observed_errors)))
        t.loo.append(pa.median_abs_error)
    return t


def pct(values: Sequence[float]) -> str:
    return "   -  " if not values else f"{np.median(values) * 100:5.1f}%"


def signed_pct(values: Sequence[float]) -> str:
    return "   -  " if not values else f"{np.median(values) * 100:+5.1f}%"


def share(k: int, n: int) -> str:
    return "  - " if n == 0 else f"{k / n * 100:3.0f}%"


# --- inputs -----------------------------------------------------------------------


def personal_shapes() -> tuple[list[Shape], float | None]:
    from alpha.application.baseline import personal_baseline
    from alpha.application.tracks import Workspace

    data = ROOT / "data" / "local"
    if not (data / "alpha.db").is_file():
        return [], None
    ws = Workspace(data)
    try:
        view = personal_baseline(ws)
    finally:
        ws.close()
    return [
        (r.sample.distance_m, r.sample.ascent_m, r.sample.descent_m)
        for r in view.fit.samples
    ], view.fit.spread


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--reps", type=int, default=100)
    parser.add_argument("--seed", type=int, default=24)
    parser.add_argument("--invented", action="store_true")
    parser.add_argument("--routes", default="8,12,20", help="numbers of routes")
    parser.add_argument("--scenarios", default=",".join(s.name for s in SCENARIOS))
    args = parser.parse_args(argv)

    shapes, spread = ([], None) if args.invented else personal_shapes()
    source = f"{len(shapes)} route shapes from your fitted activities"
    if not shapes:
        shapes = [(float(d), float(a), float(a)) for d, a in INVENTED]
        source = f"{len(shapes)} invented route shapes"
    sigma = spread or 0.06
    wanted = set(args.scenarios.split(","))
    print(f"Route shapes: {source}; day-to-day spread sigma = {sigma:.3f}")
    print(f"{args.reps} simulated hikers per row; seed {args.seed}")
    print(
        "Errors are medians of |predicted / true - 1| on new routes, for the model "
        "ALPHA would choose; 'bias' is the signed median.\n"
    )
    started = time.perf_counter()
    for scenario in SCENARIOS:
        if scenario.name not in wanted:
            continue
        print(f"== {scenario.name}")
        print(
            f"  {'routes':>6} {'mix':<9}{'M2 fit':>7}{'n.ide':>6}{'chose2':>7}"
            f"{'kh*':>6}{'kv*':>6}{'|kh|':>7}{'|kv|':>7}"
            f"{'typ':>7}{'steep':>7}{'flat':>7}{'long':>7}{'bias st':>8}{'bias lg':>8}"
            f"{'cover':>6}{'LOO':>7}{'real':>7}{'flag mix':>9}{'flag len':>9}"
        )
        for mix in MIXES:
            truth = pseudo_true(scenario, shapes, mix, args.seed)
            for n in (int(x) for x in args.routes.split(",")):
                t = run(
                    scenario, shapes, n, mix, args.reps, sigma, args.seed + n, truth
                )
                cells = [
                    f"  {n:>6} {mix:<9}",
                    f"{share(t.m2_fitted, t.runs):>7}",
                    f"{share(t.not_identifiable, t.runs):>6}",
                    f"{share(t.chose_m2, t.runs):>7}",
                    f"{truth[0]:>6.2f}{truth[1]:>6.2f}",
                    f"{pct(t.kh_err):>7}{pct(t.kv_err):>7}",
                    *(f"{pct(t.err[k]):>7}" for k in TESTS),
                    f"{signed_pct(t.signed['steep']):>8}",
                    f"{signed_pct(t.signed['long']):>8}",
                    f"{share(t.covered, t.tested):>6}",
                    f"{pct(t.loo):>7}{pct(t.actual):>7}",
                    f"{share(t.flag_ratio, t.runs):>9}",
                    f"{share(t.flag_length, t.runs):>9}",
                ]
                print("".join(cells), flush=True)
        print()
    print(
        "kh*, kv*: pseudo-true DIN factors (best DIN fit to 300 noise-free routes).\n"
        "|kh|, |kv|: median |ln(fitted / pseudo-true)| of model 2.\n"
        "cover: share of new noisy hikes inside the chosen model's 95 % range.\n"
        "LOO / real: the chosen model's leave-one-route-out median error, and its "
        "real median error on new noisy typical, steep, and flat hikes.\n"
        "flag mix / len: Spearman trend of the per-hike factor with the vertical/"
        "horizontal mix or the route length, |rho| > 1.96/sqrt(n-1).\n"
        f"({time.perf_counter() - started:.0f} s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
