"""Simulation study of context factors (Phase 12.4, ADR-030).

Simulated hikers with a known pace and known effects of their notes (e.g.
mud makes them 15 % slower) are fitted with
``alpha.modelling.fit_context_factors``. The study measures what real data
cannot tell yet:

-   A: how many noted activities and routes a factor needs before it is
    close to the truth, its 95 % interval holds the truth, and it is told
    apart from "no difference"; with every activity on a new route, and
    with routes walked about three times;
-   B: how often a note without any effect looks like one;
-   C: how much two notes that usually come together (snow and microspikes)
    confuse each other;
-   D: what happens when the user notes a condition only on some of the
    activities that had it.

Route shapes come from the activities of your default profile's personal
fit when there are any (as in simulate_baseline.py), otherwise from an
invented set. Each route also gets its own lasting factor (terrain that
DIN 33466 does not see). Only aggregates are printed; nothing is written.

    python scripts/simulate_context.py              # all experiments
    python scripts/simulate_context.py --reps 100   # faster, coarser
    python scripts/simulate_context.py --invented   # ignore personal data
"""

import argparse
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from simulate_baseline import INVENTED, Shape, din_moving_s, personal_shapes, similar

from alpha.modelling import (
    ActivitySample,
    BaselineParams,
    ContextParams,
    ContextSample,
    FitStatus,
    fit_context_factors,
)

K = 1.45  # the hiker's speed multiplier
# Permissive gates: the study measures the fit itself; the defaults in
# ContextParams are chosen from its results.
OPEN = ContextParams(
    min_with=2, min_with_routes=2, min_without_routes=2, max_overlap=1.0
)
BASE = BaselineParams(min_groups=3)


@dataclass(frozen=True)
class World:
    sigma: float  # day-to-day spread of ln moving time
    tau: float  # lasting route factor beyond DIN (ln)


@dataclass(frozen=True)
class Note:
    name: str
    share: float  # of activities that had it
    factor: float  # true pace factor with it
    noted: float = 1.0  # share of those activities where the user noted it


def simulate(
    bases: Sequence[Shape],
    world: World,
    n: int,
    per_route: int,
    notes: Sequence[Note],
    rng: np.random.Generator,
    together: tuple[str, str, float] | None = None,
) -> list[ContextSample]:
    """``together = (a, b, p)``: b comes with a with probability p, and
    (rarely) alone, so that b keeps its overall share."""
    routes = max(1, round(n / per_route))
    shapes = [similar(bases[int(rng.integers(len(bases)))], rng) for _ in range(routes)]
    effects = np.exp(rng.normal(0, world.tau, routes))
    out = []
    for i in range(n):
        r = i % routes
        had: set[str] = set()
        for note in notes:
            if together and note.name == together[1]:
                continue
            if rng.random() < note.share:
                had.add(note.name)
        if together:
            a, b, p = together
            share_b = next(x.share for x in notes if x.name == b)
            share_a = next(x.share for x in notes if x.name == a)
            alone = max(0.0, (share_b - p * share_a) / max(1e-9, 1 - share_a))
            if (a in had and rng.random() < p) or (
                a not in had and rng.random() < alone
            ):
                had.add(b)
        k = K * effects[r]
        for note in notes:
            if note.name in had:
                k *= note.factor
        shape = shapes[r]
        t = din_moving_s(shape, k, k) * math.exp(rng.normal(0, world.sigma))
        noted = frozenset(
            x.name for x in notes if x.name in had and rng.random() < x.noted
        )
        d, up, down = shape
        sample = ActivitySample(i + 1, r + 1, None, None, d, up, down, t)
        out.append(ContextSample(sample, noted))
    return out


@dataclass
class Tally:
    runs: int = 0
    fitted: int = 0
    log_err: list[float] = field(default_factory=list)
    estimates: list[float] = field(default_factory=list)
    covered: int = 0
    excludes_one: int = 0
    better: int = 0  # validation error with notes below without
    n_with: list[int] = field(default_factory=list)
    with_routes: list[int] = field(default_factory=list)


def measure(
    tally: Tally,
    samples: list[ContextSample],
    note: str,
    truth: float,
    params: ContextParams = OPEN,
) -> None:
    fit = fit_context_factors(samples, params, BASE)
    tally.runs += 1
    f = next((x for x in fit.factors if x.note == note), None)
    if f is not None:
        tally.n_with.append(f.n_with)
        tally.with_routes.append(f.n_with_routes)
    if f is None or f.status is not FitStatus.FITTED or f.factor is None:
        return
    tally.fitted += 1
    tally.log_err.append(abs(math.log(f.factor / truth)))
    tally.estimates.append(f.factor)
    if f.interval:
        lo, hi = f.interval
        tally.covered += lo <= truth <= hi
        tally.excludes_one += not (lo <= 1.0 <= hi)
    v = fit.validation
    if v is not None and v.median_abs_error < v.median_abs_error_without:
        tally.better += 1


def pct(values: Sequence[float], q: float = 50) -> str:
    return "   -  " if not values else f"{np.percentile(values, q) * 100:5.1f}%"


def share(count: int, total: int) -> str:
    return "  -  " if total == 0 else f"{count / total * 100:4.0f}%"


def row(label: str, t: Tally) -> str:
    gm = math.exp(float(np.mean(np.log(t.estimates)))) if t.estimates else float("nan")
    return (
        f"  {label:<26}{np.median(t.n_with) if t.n_with else 0:>6.0f}"
        f"{np.median(t.with_routes) if t.with_routes else 0:>7.0f}"
        f"{share(t.fitted, t.runs):>7}{pct(t.log_err):>8}{pct(t.log_err, 90):>8}"
        f"{gm:>7.3f}{share(t.covered, t.fitted):>7}{share(t.excludes_one, t.fitted):>8}"
        f"{share(t.better, t.fitted):>7}"
    )


HEADER = (
    f"  {'case':<26}{'noted':>6}{'routes':>7}{'fit':>7}{'|err|':>8}{'p90':>8}"
    f"{'mean f':>7}{'cover':>7}{'f != 1':>8}{'valid':>7}"
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--reps", type=int, default=300)
    parser.add_argument("--seed", type=int, default=30)
    parser.add_argument("--invented", action="store_true")
    parser.add_argument("--tau", type=float, default=0.05, help="route factor (ln)")
    args = parser.parse_args(argv)

    shapes, spread = ([], None) if args.invented else personal_shapes()
    source = f"{len(shapes)} route shapes from your fitted activities"
    if not shapes:
        shapes = [(float(d), float(a), float(a)) for d, a in INVENTED]
        source = f"{len(shapes)} invented route shapes"
    world = World(sigma=spread or 0.06, tau=args.tau)
    print(f"Route shapes: {source}")
    print(
        f"Day-to-day spread sigma = {world.sigma:.3f}, route factor tau = "
        f"{world.tau:.3f} (ln); {args.reps} simulated hikers per row; seed {args.seed}"
    )
    print(
        "Columns: median noted activities and routes with the note; share fitted; "
        "median and 90th percentile |ln(f / truth)|;\ngeometric mean of the "
        "estimates; 95 % interval holds the truth; interval excludes 1; "
        "validation better with the note.\n"
    )

    mud = 0.85
    print(f"== A: one note, true factor {mud} (15 % slower)")
    print(HEADER)
    for per_route, label in ((1, "new route each"), (3, "routes x3")):
        for n in (10, 20, 30, 50, 80):
            for s in (0.2, 0.35, 0.5):
                rng = np.random.default_rng(args.seed + n)
                tally = Tally()
                for _ in range(args.reps):
                    samples = simulate(
                        shapes, world, n, per_route, [Note("mud", s, mud)], rng
                    )
                    measure(tally, samples, "mud", mud)
                print(row(f"{label}, n={n}, share {s:.2f}", tally))
        print()

    print("== B: a note without any effect (true factor 1.00)")
    print(HEADER)
    for per_route in (1, 3):
        for n in (20, 40, 80):
            rng = np.random.default_rng(args.seed + 100 + n)
            tally = Tally()
            for _ in range(args.reps):
                samples = simulate(
                    shapes, world, n, per_route, [Note("poles", 0.4, 1.0)], rng
                )
                measure(tally, samples, "poles", 1.0)
            print(row(f"routes x{per_route}, n={n}, share 0.40", tally))
    print()

    print("== C: snow (true 0.75) and microspikes (true 1.00), often together; n=40")
    print(HEADER)
    for p in (0.5, 0.8, 0.95):
        rng = np.random.default_rng(args.seed + 200)
        snow, spikes = Tally(), Tally()
        corr: list[float] = []
        for _ in range(args.reps):
            samples = simulate(
                shapes,
                world,
                40,
                2,
                [Note("snow", 0.3, 0.75), Note("traction", 0.3, 1.0)],
                rng,
                together=("snow", "traction", p),
            )
            a = np.array([float("snow" in c.notes) for c in samples])
            b = np.array([float("traction" in c.notes) for c in samples])
            if a.std() and b.std():
                corr.append(float(np.corrcoef(a, b)[0, 1]))
            measure(snow, samples, "snow", 0.75)
            measure(spikes, samples, "traction", 1.0)
        print(f"  together {p:.2f}: median correlation {np.median(corr):.2f}")
        print(row("   snow", snow))
        print(row("   microspikes", spikes))
    print()

    print("== D: mud (true 0.85) noted on only part of the muddy activities; n=40")
    print(HEADER)
    for noted in (1.0, 0.75, 0.5):
        rng = np.random.default_rng(args.seed + 300)
        tally = Tally()
        for _ in range(args.reps):
            samples = simulate(
                shapes, world, 40, 2, [Note("mud", 0.35, mud, noted)], rng
            )
            measure(tally, samples, "mud", mud)
        print(row(f"noted on {noted * 100:.0f} %", tally))
    print()

    print("== Gates (ContextParams defaults) on case A, routes x3, share 0.35")
    print(HEADER)
    gates = ContextParams()
    for n in (10, 20, 30, 50, 80):
        rng = np.random.default_rng(args.seed + n)
        tally = Tally()
        for _ in range(args.reps):
            samples = simulate(shapes, world, n, 3, [Note("mud", 0.35, mud)], rng)
            measure(tally, samples, "mud", mud, gates)
        print(row(f"defaults, n={n}", tally))
    return 0


if __name__ == "__main__":
    sys.exit(main())
