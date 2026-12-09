"""How well do same-line groups (Phase 15.1, ADR-032) find repeated routes?

Invented loops (``synthetic_hikes.invented_path``, no personal data), all
starting from the same point, so different loops share their first and last
kilometres: near misses on purpose. Each loop is "walked" several ways, every
walk with its own GPS noise (~3 m, correlated over ~5 min):

-   same route: ``original`` twice, ``reversed``, ``flatter`` (same line,
    other elevation), ``late-start`` (the loop begun a third of the way in);
-   not the same route: ``stretched`` (30 % larger), ``steeper`` (15 %
    smaller), ``one-way`` (up to the high point), ``detour`` (a third of the
    loop on a parallel line 300 m away).

For each ``min_share`` it reports pair precision and recall, the share of
walks of each kind grouped with the original, and how often the direction of
a correctly grouped walk is right (``unclear`` counted apart). Pairs counted
as false are listed with the overlap of their noise-free lines: a shrunken
loop can trace another loop almost exactly, and then grouping them is right
by shape even though the labels say "different route".

    python scripts/eval_route_groups.py --loops 12 --seed 1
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

from synthetic_hikes import (
    EARTH_M_PER_DEG,
    Path3,
    _from_xy,
    _to_xy,
    invented_path,
    sample_points,
    variant,
)

from alpha.domain.overlap import overlap
from alpha.domain.route_groups import RouteGroupParams, route_groups
from alpha.domain.track import ElevationSource, Inference, Track, TrackKind

SAME = ("original", "original-2", "reversed", "flatter", "late-start")
DIFFERENT = ("stretched", "steeper", "one-way", "detour")
SPEED_M_S = 1.1


def walked(p: Path3, name: str) -> tuple[Path3, bool | None]:
    """The path of a walk and its true direction against the original
    (None: not the same route)."""
    if name in ("original", "original-2", "flatter"):
        return variant(p, "flatter" if name == "flatter" else "original"), True
    if name == "reversed":
        return variant(p, "reversed"), False
    if name == "late-start":
        k = len(p.lat) // 3  # the loop is closed: start there, end there
        roll = np.r_[k : len(p.lat), 1 : k + 1]
        return Path3(p.lat[roll], p.lon[roll], p.ele[roll]), True
    if name == "detour":
        x, y, lat0, lon0 = _to_xy(p)
        n = len(x)
        a, b = n // 3, 2 * n // 3
        cx, cy = float(np.mean(x)), float(np.mean(y))
        r = np.hypot(x[a:b] - cx, y[a:b] - cy)
        bump = np.zeros(n)
        ramp = np.sin(np.linspace(0, math.pi, b - a)) ** 0.25  # out and back in
        bump[a:b] = 300 * ramp
        scale = np.ones(n)
        scale[a:b] = 1 + bump[a:b] / np.maximum(r, 1.0)
        lat, lon = _from_xy(cx + (x - cx) * scale, cy + (y - cy) * scale, lat0, lon0)
        return Path3(lat, lon, p.ele), None
    return variant(p, name), None


def to_track(p: Path3, rng: np.random.Generator | None) -> Track:
    """A walk with GPS noise; without ``rng`` the noise-free line."""
    if rng is None:
        lat, lon, ele, t = p.lat, p.lon, p.ele, np.zeros(len(p.lat))
    else:
        x, y, _, _ = _to_xy(p)
        along = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
        points, _ = sample_points(p, along / SPEED_M_S, 5.0, rng)
        lat, lon, ele, t = (np.array(c) for c in zip(*points, strict=True))
    return Track(
        "synthetic",
        TrackKind.ACTIVITY,
        Inference.USER,
        ElevationSource.GPS,
        Inference.USER,
        "synthetic-hiking",
        lat,
        lon,
        ele,
        t,
        np.zeros(len(lat), dtype=np.int32),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--loops", type=int, default=12)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--shares", default="0.6,0.7,0.8,0.9")
    args = parser.parse_args(argv)

    rng = np.random.default_rng(args.seed)
    walks: list[tuple[int, Track]] = []
    lines: dict[int, Track] = {}  # noise-free
    truth: dict[int, tuple[int, str, bool | None]] = {}  # id -> loop, kind, way
    for loop in range(args.loops):
        base = invented_path(rng)
        for name in SAME + DIFFERENT:
            path, way = walked(base, name)
            if name == "one-way" and len(path.lat) < 3:
                continue
            i = len(walks) + 1
            walks.append((i, to_track(path, rng)))
            lines[i] = to_track(path, None)
            truth[i] = (loop, name, way)
    same_pairs = {
        (i, j)
        for i, j in combinations(sorted(truth), 2)
        if truth[i][0] == truth[j][0] and truth[i][1] in SAME and truth[j][1] in SAME
    }
    print(
        f"{args.loops} invented loops, {len(walks)} walks, "
        f"{len(same_pairs)} same-route pairs (seed {args.seed}; "
        f"{EARTH_M_PER_DEG:.0f} m per degree)"
    )
    for share in (float(s) for s in args.shares.split(",")):
        started = time.perf_counter()
        groups = route_groups(walks, RouteGroupParams(min_share=share))
        seconds = time.perf_counter() - started
        found = {
            tuple(sorted(pair))
            for g in groups
            for pair in combinations([m.track_id for m in g.members], 2)
        }
        hit = len(found & same_pairs)
        precision = hit / len(found) if found else float("nan")
        recall = hit / len(same_pairs)
        group_of = {m.track_id: k for k, g in enumerate(groups) for m in g.members}
        with_original: Counter[str] = Counter()
        for i, (loop, name, _) in truth.items():
            original = next(
                j for j, (lp, nm, _) in truth.items() if lp == loop and nm == "original"
            )
            if i != original and group_of.get(i, -1) == group_of.get(original, -2):
                with_original[name] += 1
        directions: Counter[str] = Counter()
        for g in groups:
            ref = g.members[0].track_id
            for m in g.members[1:]:
                if truth[ref][0] != truth[m.track_id][0]:
                    continue
                want = truth[m.track_id][2] == truth[ref][2]  # both vs original
                if m.same_direction is None:
                    directions["unclear"] += 1
                elif m.same_direction == want:
                    directions["right"] += 1
                else:
                    directions["wrong"] += 1
        print(
            f"\nmin_share {share:.2f}: precision {precision:.3f}, recall "
            f"{recall:.3f} ({hit} of {len(same_pairs)} pairs; {len(found)} "
            f"grouped), {len(groups)} groups, {seconds:.1f} s"
        )
        kinds = ", ".join(
            f"{name} {with_original[name]}/{args.loops}"
            for name in SAME[1:] + DIFFERENT
        )
        print(f"  grouped with the original: {kinds}")
        for i, j in sorted(found - same_pairs):
            clean = overlap(lines[i], lines[j], RouteGroupParams().overlap_params)
            print(
                f"  counted false: loop {truth[i][0]} {truth[i][1]} with loop "
                f"{truth[j][0]} {truth[j][1]}; noise-free lines overlap "
                f"{clean.score:.2f}"
            )
        print(
            "  direction of correctly grouped walks: "
            + ", ".join(f"{k} {directions[k]}" for k in ("right", "wrong", "unclear"))
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
