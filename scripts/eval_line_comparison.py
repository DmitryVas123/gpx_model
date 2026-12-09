"""Does the same-line comparison (Phase 15.3, ADR-034) put a walk's time in
the right stretch?

Invented loops (``synthetic_hikes``, no personal data), each walked by the
same hiker several times, every walk with its own pace noise, 2-4 stops, GPS
noise (~3 m) and barometer noise (~0.3 m):

-   ``reference``: the loop, as recorded first;
-   ``again``: the loop the same way, ``--repeats`` times;
-   ``late-start``: the loop begun a third of the way in;
-   ``reversed``: the loop the other way round;
-   ``slowed``: the loop the same way, the speed falling linearly to
    ``1 - fatigue`` of the start's (the total moving time unchanged, so the
    early stretches get faster and the late ones slower).

It reports how often each kind is found and aligned the right way round, the
share of its moving time outside the line, how many stretches are covered,
and the moving time per stretch against the reference's: for ``again`` and
``late-start`` that spread is the noise floor; for ``slowed`` it is compared
with the true ratio from the slowdown and the terrain (the generator's
schedule without its noise).

    python scripts/eval_line_comparison.py --loops 20 --seed 5
"""

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_route_groups import walked
from synthetic_hikes import (
    GEOD,
    D,
    H,
    Path3,
    U,
    _hysteresis_steps,
    invented_path,
    sample_points,
    schedule,
)

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.line_comparison import (
    LineComparisonParams,
    Recording,
    compare_line,
)
from alpha.domain.route_groups import followers
from alpha.domain.track import ElevationSource, Inference, Track, TrackKind

KH, KV = 1.3, 1.6  # the generator's hiker


def walk(
    path: Path3, fatigue: float, rng: np.random.Generator
) -> tuple[Track, np.ndarray]:
    """A recorded walk, and its true moving time at every point of ``path``."""
    moving_at, *_ = schedule(path, KH, KV, 1.0, rng, fatigue)
    points, _ = sample_points(path, moving_at, 2.0, rng)
    lat, lon, ele, t = (np.array(c) for c in zip(*points, strict=True))
    track = Track(
        "synthetic",
        TrackKind.ACTIVITY,
        Inference.USER,
        ElevationSource.BAROMETRIC,
        Inference.USER,
        "synthetic-hiking",
        lat,
        lon,
        ele,
        t,
        np.zeros(len(lat), dtype=np.int32),
    )
    return track, moving_at


def own_times(
    path: Path3, moving_at: np.ndarray, edges: np.ndarray, reverse: bool
) -> np.ndarray:
    """A walk's true moving time in each stretch, from its schedule. ``edges``
    are the stretch boundaries as fractions of the reference's distance (the
    same line: the fraction along the path, from the other end if reversed)."""
    _, _, d = GEOD.inv(path.lon[:-1], path.lat[:-1], path.lon[1:], path.lat[1:])
    along = np.concatenate([[0.0], np.cumsum(d)]) / float(np.sum(d))
    at = np.interp(1 - edges if reverse else edges, along, moving_at)
    return np.asarray(np.abs(np.diff(at)))


def true_ratios(path: Path3, fatigue: float, stretches: int) -> np.ndarray:
    """Moving time per stretch of the slowed walk / of an unslowed one, from
    the generator's schedule without its pace noise."""
    _, _, d = GEOD.inv(path.lon[:-1], path.lat[:-1], path.lon[1:], path.lat[1:])
    d = np.asarray(d)
    dz = _hysteresis_steps(path.ele)
    up, down = np.clip(dz, 0, None), np.clip(-dz, 0, None)
    h = d / (H * KH) * 3600
    v = (up / U + down / D) / KV * 3600
    local = np.maximum(h, v) + np.minimum(h, v) / 2
    along = (np.cumsum(d) - d / 2) / d.sum()
    slowed = local / (1 - fatigue * along)
    of = np.minimum((along * stretches).astype(int), stretches - 1)
    plain = np.bincount(of, local / local.sum(), stretches)
    slow = np.bincount(of, slowed / slowed.sum(), stretches)
    return np.asarray(slow / plain)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--loops", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--fatigue", type=float, default=0.3)
    parser.add_argument("--stretches", type=int, default=5)
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args(argv)

    rng = np.random.default_rng(args.seed)
    ap = AnalysisParams()
    lp = LineComparisonParams(stretches=args.stretches)
    found: dict[str, list[bool]] = defaultdict(list)
    right_way: dict[str, list[bool]] = defaultdict(list)
    outside: dict[str, list[float]] = defaultdict(list)
    covered: dict[str, list[float]] = defaultdict(list)
    ratio: dict[str, list[float]] = defaultdict(list)  # log, per stretch
    error: list[float] = []  # slowed: log measured - log true, per stretch
    attributed: dict[str, list[float]] = defaultdict(list)  # log, own truth
    last: list[tuple[float, float]] = []  # slowed: measured, true (last one)
    for _ in range(args.loops):
        base = invented_path(rng)
        kinds = (
            ["reference"]
            + ["again"] * args.repeats
            + ["late-start", "reversed", "slowed"]
        )
        recordings: list[Recording] = []
        kind_of: dict[int, str] = {}
        truth_of: dict[int, tuple[Path3, np.ndarray]] = {}
        for i, kind in enumerate(kinds, start=1):
            source = {"again": "original", "slowed": "original"}.get(kind, kind)
            if kind == "reference":
                source = "original"
            path, _ = walked(base, source)
            track, moving_at = walk(
                path, args.fatigue if kind == "slowed" else 0.0, rng
            )
            truth_of[i] = (path, moving_at)
            recordings.append(Recording(i, track, analyse(track, ap), 0.0))
            kind_of[i] = kind
        members = dict(
            followers(
                1, [(r.track_id, r.track) for r in recordings], lp.route_group_params
            )
        )
        for i, kind in kind_of.items():
            if i != 1:
                found[kind].append(i in members)
        others = [
            Recording(r.track_id, r.track, r.analysis, members[r.track_id])
            for r in recordings[1:]
            if r.track_id in members
        ]
        result = compare_line(recordings[0], others, lp)
        assert result is not None
        ref = result.walks[0]
        truth = true_ratios(base, args.fatigue, args.stretches)
        total = result.stretches[-1].end_distance_m
        edges = np.array([0.0] + [x.end_distance_m / total for x in result.stretches])
        for w in result.walks:
            kind = kind_of[w.track_id]
            if kind == "late-start":
                continue  # its own path starts elsewhere on the line
            own = own_times(*truth_of[w.track_id], edges, kind == "reversed")
            for s in w.stretches:
                if s.coverage >= lp.min_coverage and own[s.index] > 0:
                    attributed[kind].append(float(np.log(s.moving_s / own[s.index])))
        for w in result.walks[1:]:
            kind = kind_of[w.track_id]
            right_way[kind].append(w.reversed == (kind == "reversed"))
            outside[kind].append(w.outside_moving_s / w.moving_s)
            covered[kind].append(
                float(np.mean([s.coverage >= lp.min_coverage for s in w.stretches]))
            )
            for s, r in zip(w.stretches, ref.stretches, strict=True):
                if s.vs_reference_s is None or r.moving_s <= 0:
                    continue
                measured = s.moving_s / r.moving_s
                ratio[kind].append(float(np.log(measured)))
                if kind == "slowed":
                    error.append(float(np.log(measured / truth[s.index])))
            if kind == "slowed" and w.stretches[-1].vs_reference_s is not None:
                last.append(
                    (w.stretches[-1].moving_s / ref.stretches[-1].moving_s, truth[-1])
                )

    print(
        f"{args.loops} invented loops, {args.repeats} repeats, fatigue "
        f"{args.fatigue}, {args.stretches} stretches (seed {args.seed})"
    )
    print("kind         found  right way  outside (median)  stretches covered")
    for kind in ("again", "late-start", "reversed", "slowed"):
        print(
            f"{kind:<12} {np.mean(found[kind]):5.0%}  {np.mean(right_way[kind]):9.0%}"
            f"  {np.median(outside[kind]):16.1%}  {np.mean(covered[kind]):17.0%}"
        )
    print("moving time per stretch / the walk's own true time (median, 10-90 %):")
    for kind in ("reference", "again", "reversed", "slowed"):
        x = np.exp(attributed[kind])
        print(
            f"  {kind:<12} {np.median(x):.3f} ({np.quantile(x, 0.1):.3f}-"
            f"{np.quantile(x, 0.9):.3f})"
        )
    print("moving time per stretch / reference's (median, 10-90 %):")
    for kind in ("again", "late-start", "slowed"):
        x = np.exp(ratio[kind])
        print(
            f"  {kind:<12} {np.median(x):.3f} ({np.quantile(x, 0.1):.3f}-"
            f"{np.quantile(x, 0.9):.3f}), {len(x)} stretches"
        )
    e = np.exp(error)
    print(
        f"  slowed against its true ratio: median {np.median(e):.3f} "
        f"({np.quantile(e, 0.1):.3f}-{np.quantile(e, 0.9):.3f})"
    )
    floor = np.quantile(np.exp(ratio["again"] + ratio["late-start"]), 0.9)
    m = np.array(last)
    print(
        f"  last stretch of slowed: median {np.median(m[:, 0]):.3f} (true "
        f"{np.median(m[:, 1]):.3f}); above the noise floor's 90 % ({floor:.3f}) "
        f"in {np.mean(m[:, 0] > floor):.0%}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
