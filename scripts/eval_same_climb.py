"""How well does the same climb by shape (Phase 16.2, ADR-040) find it?

Invented climbs (no personal data): a winding line of 1-2.5 km at 12-30 %,
each on its own invented hill. Every hike is analysed as an activity would
be (GPS noise ~3 m correlated over ~5 min, barometer noise ~0.3 m), its
uphill climb sections are cut out, and all of them are grouped together:

-   the same climb: ``route-a`` twice and ``route-b`` (approached from
    another side and left another way: a different route over the same
    climb);
-   not the same climb: ``reversed`` (route-a walked the other way: down the
    climb, up its descent), ``upper-half`` (joins halfway up), ``lower-70``
    (the lowest 70 %, then off on the flat), ``parallel`` (a climb 120 m to
    the side), ``side-path`` (a steep 500 m side path joins a quarter of the
    way up: the climb section is the side path and the upper three quarters,
    a limit of matching whole climb sections).

For each ``min_share`` it reports pair precision and recall of the climb
lines, which kinds were grouped with ``route-a``'s climb, how often a hike
of the same climb did not give exactly one uphill section, and the time.
The hikes are timed by DIN 33466 with the generator's local pace noise, the
same hiker each time; the spread of the moving time on the climb between
walks is the noise floor of one climb (``CLIMB_CHANCE``).

    python scripts/eval_same_climb.py --hills 12 --seed 1
"""

import argparse
import math
import sys
import time
from collections import Counter
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from synthetic_hikes import Path3, _from_xy, sample_points, schedule

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.climb_performance import climb_attempt
from alpha.domain.climbs import Direction
from alpha.domain.route_groups import RouteGroupParams
from alpha.domain.same_climb import ClimbRef, same_climbs, uphill_lines
from alpha.domain.track import ElevationSource, Inference, Track, TrackKind

SAME = ("route-a", "route-a-2", "route-b")
OTHER = ("reversed", "upper-half", "lower-70", "parallel", "side-path")
STEP_M = 10.0


def leg(at: np.ndarray, heading: float, length: float) -> np.ndarray:
    """Points every STEP_M along a straight line from ``at``, without it."""
    s = np.arange(STEP_M, length + 1e-9, STEP_M)
    return np.column_stack(
        [at[0] + s * math.cos(heading), at[1] + s * math.sin(heading)]
    )


def climb_line(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """A winding climb from (0, 0): positions (n, 2) and its rise per point."""
    length = rng.uniform(1000, 2500)
    heading = rng.uniform(0, 2 * math.pi)
    s = np.arange(0.0, length + 1e-9, STEP_M)
    side = 60 * np.sin(2 * math.pi * s / rng.uniform(300, 700))
    x = s * math.cos(heading) - side * math.sin(heading)
    y = s * math.sin(heading) + side * math.cos(heading)
    rise = rng.uniform(0.12, 0.30) * s
    return np.column_stack([x, y]), rise


def hike(
    kind: str, climb: np.ndarray, rise: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    """Positions and elevations (n, 3) of one hike of ``kind``."""
    n = len(climb)
    top = rise[-1]
    first, last = climb[0], climb[-1]
    up = math.atan2(*(last - first)[::-1])

    def approach(at: np.ndarray, heading: float, length: float) -> np.ndarray:
        start = at - length * np.array([math.cos(heading), math.sin(heading)])
        return np.vstack([start, leg(start, heading, length)[:-1]])

    def descent(at: np.ndarray, heading: float, drop: float) -> np.ndarray:
        length = drop / 0.2
        return leg(at, heading, length)

    if kind in ("route-a", "route-a-2", "reversed"):
        a = approach(first, up + 0.6, 1500)
        d = descent(last, up + math.pi / 2, top)
        path = np.vstack([a, climb, d])
        ele = np.concatenate(
            [np.zeros(len(a)), rise, top - 0.2 * STEP_M * np.arange(1, len(d) + 1)]
        )
        out = np.column_stack([path, ele])
        return out[::-1] if kind == "reversed" else out
    if kind == "route-b":
        a = approach(first, up - 0.9, 1500)
        d = descent(last, up - math.pi / 2, top)
        path = np.vstack([a, climb, d])
        ele = np.concatenate(
            [np.zeros(len(a)), rise, top - 0.2 * STEP_M * np.arange(1, len(d) + 1)]
        )
        return np.column_stack([path, ele])
    if kind == "upper-half":
        k = n // 2
        a = approach(climb[k], up + 1.3, 1200)
        path = np.vstack([a, climb[k:]])
        ele = np.concatenate([np.full(len(a), rise[k]), rise[k:]])
        return np.column_stack([path, ele])
    if kind == "lower-70":
        k = int(0.7 * n)
        a = approach(first, up + 0.6, 1500)
        f = leg(climb[k], up + 1.2, 1500)
        path = np.vstack([a, climb[: k + 1], f])
        ele = np.concatenate(
            [np.zeros(len(a)), rise[: k + 1], np.full(len(f), rise[k])]
        )
        return np.column_stack([path, ele])
    if kind == "side-path":
        # A steep 500 m side path joins a quarter of the way up: its climb
        # section starts on the side path, so it is longer and shifted.
        k = n // 4
        heading = up + 1.4
        start = climb[k] - 500 * np.array([math.cos(heading), math.sin(heading)])
        side = np.vstack([start, leg(start, heading, 500)[:-1]])
        side_rise = rise[k] - 0.2 * (500 - STEP_M * np.arange(len(side)))
        a = approach(start, heading, 1000)
        d = descent(last, up + math.pi / 2, top)
        path = np.vstack([a, side, climb[k:], d])
        ele = np.concatenate(
            [
                np.full(len(a), side_rise[0]),
                side_rise,
                rise[k:],
                top - 0.2 * STEP_M * np.arange(1, len(d) + 1),
            ]
        )
        return np.column_stack([path, ele])
    if kind == "parallel":
        normal = np.array([-math.sin(up), math.cos(up)])
        side = climb + 120 * normal
        a = approach(side[0], up + 0.6, 1500)
        path = np.vstack([a, side])
        ele = np.concatenate([np.zeros(len(a)), rise])
        return np.column_stack([path, ele])
    raise ValueError(kind)


def to_track(
    points: np.ndarray, origin: tuple[float, float], rng: np.random.Generator
) -> Track:
    x, y, ele = points.T
    lat, lon = _from_xy(x + origin[0], y + origin[1], 46.0, 8.0)
    p = Path3(lat, lon, 1000.0 + ele)
    # Moving time by DIN 33466 with the generator's local pace noise, the
    # same hiker every time (factor 1).
    moving_at, _, _, _ = schedule(p, 1.0, 1.0, 1.0, rng)
    sampled, _ = sample_points(p, moving_at, 5.0, rng)
    la, lo, el, t = (np.array(c) for c in zip(*sampled, strict=True))
    return Track(
        "synthetic",
        TrackKind.ACTIVITY,
        Inference.USER,
        ElevationSource.GPS,
        Inference.USER,
        "synthetic-hiking",
        la,
        lo,
        el,
        t,
        np.zeros(len(la), dtype=np.int32),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hills", type=int, default=12)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--shares", default="0.6,0.7,0.8,0.9")
    args = parser.parse_args(argv)

    rng = np.random.default_rng(args.seed)
    params = AnalysisParams()
    lines: list[tuple[ClimbRef, Track]] = []
    truth: dict[ClimbRef, tuple[int, str, bool]] = {}  # hill, kind, the climb?
    uphill_count: Counter[int] = Counter()
    climb_moving: dict[tuple[int, str], float] = {}  # hill, kind -> moving s
    track_id = 0
    for hill in range(args.hills):
        climb, rise = climb_line(rng)
        origin = (hill * 20_000.0, 0.0)  # hills far apart
        for kind in SAME + OTHER:
            track_id += 1
            track = to_track(hike(kind, climb, rise, rng), origin, rng)
            analysis = analyse(track, params)
            ups = uphill_lines(
                track_id, track, analysis.climbs, params.distance_min_step_m
            )
            if kind in SAME:
                uphill_count[len(ups)] += 1
            biggest = max(
                (
                    k
                    for k, c in enumerate(analysis.climbs)
                    if c.direction is Direction.UP
                ),
                key=lambda k: analysis.climbs[k].elevation_change_m,
                default=None,
            )
            if kind in SAME and biggest is not None:
                attempt = climb_attempt(track_id, track, analysis, biggest)
                if attempt.moving_s:
                    climb_moving[(hill, kind)] = attempt.moving_s
            for ref, line in ups:
                lines.append((ref, line))
                truth[ref] = (hill, kind, kind in SAME and ref.climb_index == biggest)
    same_pairs = {
        (a, b)
        for a, b in combinations(sorted(truth), 2)
        if truth[a][2] and truth[b][2] and truth[a][0] == truth[b][0]
    }
    print(
        f"{args.hills} invented climbs, {track_id} hikes, {len(lines)} uphill "
        f"climb sections, {len(same_pairs)} same-climb pairs (seed {args.seed})"
    )
    print(
        "  uphill sections per hike of the same climb: "
        + ", ".join(f"{n}: {uphill_count[n]}" for n in sorted(uphill_count))
    )
    ratios = np.array(
        [
            climb_moving[(h, k)] / climb_moving[(h, "route-a")]
            for h in range(args.hills)
            for k in SAME[1:]
            if (h, k) in climb_moving and (h, "route-a") in climb_moving
        ]
    )
    if ratios.size:
        q10, q50, q90 = np.quantile(ratios, [0.1, 0.5, 0.9])
        print(
            f"  moving time on the climb, other walks / route-a ({ratios.size}): "
            f"median {q50:.3f}, 10-90 % {q10:.3f}-{q90:.3f}"
        )
    for share in (float(s) for s in args.shares.split(",")):
        started = time.perf_counter()
        groups = same_climbs(lines, RouteGroupParams(min_share=share))
        seconds = time.perf_counter() - started
        found = {
            tuple(sorted(pair)) for g in groups for pair in combinations(g.members, 2)
        }
        hit = len(found & same_pairs)
        precision = hit / len(found) if found else float("nan")
        recall = hit / len(same_pairs) if same_pairs else float("nan")
        group_of = {m: k for k, g in enumerate(groups) for m in g.members}
        with_a: Counter[str] = Counter()
        for ref, (hill, kind, _) in truth.items():
            a = next(
                r
                for r, (h, k, main) in truth.items()
                if h == hill and k == "route-a" and main
            )
            if ref != a and group_of.get(ref, -1) == group_of.get(a, -2):
                with_a[kind] += 1
        print(
            f"\nmin_share {share:.2f}: precision {precision:.3f}, recall "
            f"{recall:.3f} ({hit} of {len(same_pairs)} pairs; {len(found)} "
            f"grouped), {len(groups)} groups, {seconds:.1f} s"
        )
        print(
            "  grouped with route-a's climb: "
            + ", ".join(f"{k} {with_a[k]}/{args.hills}" for k in SAME[1:] + OTHER)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
