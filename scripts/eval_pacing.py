"""Does pacing's "last part against the first" (Phase 15.2, ADR-033) recover a
known slowdown?

Invented loops (``synthetic_hikes``, no personal data) walked by a hiker
whose speed falls linearly along the distance, to ``1 - fatigue`` of the
start's at the end, with everything else the generator adds: local pace
changes, 2-4 stops, GPS noise (~3 m) and barometer noise (~0.3 m). Each hike
is analysed on its recorded elevation with the default parameters.

The true ratio of the last third's speed factor to the first's follows from
the slowdown alone: the time per metre grows as 1 / (1 - fatigue * f) at the
fraction f of the distance, so a part's factor is inversely proportional to
the mean of that over the part (terrain enters both DIN and the recorded
time, and cancels). With ``--fatigue 0`` the spread is the noise floor: how
far from 1 the ratio lands when nothing changes.

``--kh`` / ``--kv`` are the hiker's true flat and climbing factors (default:
the generator's, 1.3 and 1.6). When they differ, a climbing part and a
descending part get different factors even without a slowdown: DIN's ratio
of flat to vertical time is not the hiker's (ADR-024), so one standard
cannot cancel the terrain. ``--min-speed`` sets the moving threshold
(ADR-007): a slow hiker on steep climbs drops below 0.3 m/s.

    python scripts/eval_pacing.py --hikes 40 --seed 3
"""

import argparse
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from synthetic_hikes import invented_path, sample_points, schedule

from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.pacing import PacingParams, pacing
from alpha.domain.track import ElevationSource, Inference, Track, TrackKind


def true_ratio(fatigue: float, parts: int) -> float:
    """Speed factor of the last part / of the first, from the slowdown."""
    if fatigue == 0:
        return 1.0

    def mean_weight(a: float, b: float) -> float:
        return -math.log((1 - fatigue * b) / (1 - fatigue * a)) / (fatigue * (b - a))

    return mean_weight(0, 1 / parts) / mean_weight(1 - 1 / parts, 1)


def hike(
    fatigue: float, rng: np.random.Generator, kh: float = 1.3, kv: float = 1.6
) -> Track:
    path = invented_path(rng)
    moving_at, *_ = schedule(path, kh, kv, 1.0, rng, fatigue)
    points, _ = sample_points(path, moving_at, 2.0, rng)
    lat, lon, ele, t = (np.array(c) for c in zip(*points, strict=True))
    return Track(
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hikes", type=int, default=40, help="per fatigue level")
    parser.add_argument("--fatigue", default="0,0.1,0.2,0.3")
    parser.add_argument("--parts", type=int, default=3)
    parser.add_argument("--seed", type=int, default=3)
    parser.add_argument("--kh", type=float, default=1.3, help="true flat factor")
    parser.add_argument("--kv", type=float, default=1.6, help="true climbing factor")
    parser.add_argument("--min-speed", type=float, default=0.3, help="m/s, ADR-007")
    args = parser.parse_args(argv)
    rng = np.random.default_rng(args.seed)
    pp = PacingParams(parts=args.parts)
    params = AnalysisParams(moving_min_speed_m_s=args.min_speed)
    print(
        f"{args.hikes} invented hikes per level, {args.parts} parts, seed "
        f"{args.seed}; hiker kh {args.kh}, kv {args.kv}; moving above "
        f"{args.min_speed} m/s; recorded (noisy) elevation"
    )
    print(
        "fatigue  true ratio  median  10-90 % range      median error  "
        "below 0.95  unknown"
    )
    for fatigue in (float(f) for f in args.fatigue.split(",")):
        ratios = []
        unknown = 0
        for _ in range(args.hikes):
            track = hike(fatigue, rng, args.kh, args.kv)
            p = pacing(track, analyse(track, params), pp)
            r = None if p is None else p.last_to_first
            if r is None:
                unknown += 1
            else:
                ratios.append(r)
        truth = true_ratio(fatigue, args.parts)
        a = np.array(ratios)
        low, mid, high = np.quantile(a, [0.1, 0.5, 0.9])
        print(
            f"{fatigue:7.2f}  {truth:10.3f}  {mid:6.3f}  {low:6.3f} - {high:6.3f}"
            f"      {mid - truth:+.3f}      {np.mean(a < 0.95):6.0%}  {unknown:7d}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
