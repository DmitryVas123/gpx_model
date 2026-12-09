"""Activities that follow the same line (Phase 15.1, ADR-032): repeated
routes found by shape, without a linked plan.

Two tracks match when each follows the other (``domain.overlap``) by at
least ``min_share``. Groups use complete linkage: every member matches
every other member, so a chain A ~ B ~ C never puts A with C on its own.
Groups are built by merging the pair of groups whose weakest match is the
strongest, ties by the lowest track IDs, until no pair reaches
``min_share``. The result does not depend on the order of the input.

The groups are descriptive. They are not the route grouping of the personal
speed models, which stays the linked plan (ADR-016, ADR-026).
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from alpha.domain.geodesy import EARTH_RADIUS_M
from alpha.domain.overlap import (
    OverlapParams,
    overlap,
    same_direction,
    sample_positions,
)
from alpha.domain.track import Track


@dataclass(frozen=True)
class RouteGroupParams:
    """Provisional thresholds (ADR-032); separate from AnalysisParams, as
    grouping compares analyses and does not change them."""

    max_distance_m: float = 50.0  # as plan suggestions (Phase 13.3)
    sample_spacing_m: float = 25.0
    min_share: float = 0.8  # both ways; stricter than a plan suggestion (0.6)
    direction_share: float = 0.7  # steps that must go one way along the other
    direction_min_steps: int = 4

    def __post_init__(self) -> None:
        if not (self.max_distance_m > 0 and self.sample_spacing_m > 0):
            raise ValueError("distances must be > 0")
        if not 0 < self.min_share <= 1:
            raise ValueError("min_share must be in (0, 1]")
        if not 0.5 < self.direction_share <= 1:
            raise ValueError("direction_share must be in (0.5, 1]")
        if self.direction_min_steps < 1:
            raise ValueError("direction_min_steps must be >= 1")

    @property
    def overlap_params(self) -> OverlapParams:
        return OverlapParams(self.max_distance_m, self.sample_spacing_m, self.min_share)


@dataclass(frozen=True)
class GroupMember:
    track_id: int
    # Relative to the group's first member: True same way, False the other
    # way round, None unclear (an out-and-back, or little in common).
    same_direction: bool | None


@dataclass(frozen=True)
class RouteGroup:
    members: tuple[GroupMember, ...]  # in the caller's order; the first is the
    # reference for the direction
    min_score: float  # the weakest match between two members (complete linkage)


@dataclass(frozen=True)
class _Footprint:
    """A track's samples as grid cells about the reach wide: the cells of
    each sample, and the cells within one cell of any sample."""

    samples: np.ndarray  # cell key per sample (int64)
    near: np.ndarray  # sorted unique keys of the cells around the samples


def _footprints(
    tracks: Sequence[tuple[int, Track]], params: RouteGroupParams
) -> dict[int, _Footprint]:
    """Cells of ``max_distance_m + sample_spacing_m`` (a point within reach of
    a line is within half a spacing more of one of its samples; the rest is
    slack for the projections). Two samples within that distance are at most
    one cell apart, in latitude and in longitude; the longitude cell is sized
    for the highest latitude of all tracks, so it is wide enough everywhere.
    """
    positions = {i: sample_positions(t, params.sample_spacing_m) for i, t in tracks}
    lats = [lat for lat, _ in positions.values() if lat.size]
    if not lats:
        return {}
    reach = params.max_distance_m + params.sample_spacing_m
    cell_lat = float(np.degrees(reach / EARTH_RADIUS_M))
    highest = float(np.abs(np.concatenate(lats)).max())
    cell_lon = cell_lat / max(float(np.cos(np.radians(highest))), 1e-6)
    out: dict[int, _Footprint] = {}
    for i, (lat, lon) in positions.items():
        if not lat.size:
            continue
        row = np.floor(lat / cell_lat).astype(np.int64)
        col = np.floor(lon / cell_lon).astype(np.int64)
        near = np.unique(
            np.concatenate(
                [_key(row + dr, col + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)]
            )
        )
        out[i] = _Footprint(_key(row, col), near)
    return out


def _key(row: np.ndarray, col: np.ndarray) -> np.ndarray:
    return np.asarray((row << 32) + (col + (1 << 31)), dtype=np.int64)


def _box(f: _Footprint) -> tuple[int, int, int, int]:
    """Lowest and highest row and column of a footprint's samples."""
    rows = f.samples >> 32
    cols = (f.samples & 0xFFFFFFFF) - (1 << 31)
    return int(rows.min()), int(rows.max()), int(cols.min()), int(cols.max())


def _share_bound(a: _Footprint, b: _Footprint) -> float:
    """At least the share of a's samples within reach of b."""
    return float(np.isin(a.samples, b.near, assume_unique=False).mean())


def pair_scores(
    tracks: Sequence[tuple[int, Track]], params: RouteGroupParams
) -> dict[tuple[int, int], float]:
    """Overlap score of every pair (lower ID first) that can reach
    ``min_share``. Pairs whose grid cells already rule that out are left out
    (score below ``min_share``, taken as 0)."""
    feet = _footprints(tracks, params)
    ordered = sorted(tracks, key=lambda it: it[0])
    boxes = np.array(
        [_box(feet[i]) if i in feet else (0, -1, 0, -1) for i, _ in ordered],
        dtype=np.int64,
    ).reshape(-1, 4)
    out: dict[tuple[int, int], float] = {}
    for k, (i, a) in enumerate(ordered):
        if i not in feet:
            continue
        # Boxes more than one cell apart share nothing (cheap, before isin).
        rest = boxes[k + 1 :]
        near = (
            (rest[:, 0] <= boxes[k, 1] + 1)
            & (rest[:, 1] >= boxes[k, 0] - 1)
            & (rest[:, 2] <= boxes[k, 3] + 1)
            & (rest[:, 3] >= boxes[k, 2] - 1)
        )
        for m in np.flatnonzero(near):
            j, b = ordered[k + 1 + int(m)]
            fa, fb = feet.get(i), feet.get(j)
            if fa is None or fb is None:
                continue
            bound = min(_share_bound(fa, fb), _share_bound(fb, fa))
            if bound < params.min_share:
                continue
            out[(i, j)] = overlap(a, b, params.overlap_params).score
    return out


def followers(
    reference_id: int,
    tracks: Sequence[tuple[int, Track]],
    params: RouteGroupParams,
) -> list[tuple[int, float]]:
    """The other tracks that follow the reference's line, and that it follows,
    by at least ``min_share``, with their score, by ID (Phase 15.3)."""
    feet = _footprints(tracks, params)
    by_id = dict(tracks)
    ref = feet.get(reference_id)
    if ref is None:
        return []
    out: list[tuple[int, float]] = []
    for i, track in sorted(tracks, key=lambda it: it[0]):
        other = feet.get(i)
        if i == reference_id or other is None:
            continue
        if min(_share_bound(ref, other), _share_bound(other, ref)) < params.min_share:
            continue
        score = overlap(by_id[reference_id], track, params.overlap_params).score
        if score >= params.min_share:
            out.append((i, score))
    return out


def _linkage(
    a: tuple[int, ...], b: tuple[int, ...], scores: dict[tuple[int, int], float]
) -> float:
    return min(scores.get((min(i, j), max(i, j)), 0.0) for i in a for j in b)


def complete_linkage(
    ids: Sequence[int], scores: dict[tuple[int, int], float], min_share: float
) -> list[tuple[int, ...]]:
    """Groups of two or more IDs, each sorted, in order of their lowest ID."""
    group_of: dict[int, tuple[int, ...]] = {i: (i,) for i in set(ids)}
    # Only groups joined by a match can reach min_share together.
    matches = [pair for pair, s in scores.items() if s >= min_share]
    while True:
        pairs = {
            (min(a, b), max(a, b))
            for i, j in matches
            if i in group_of
            and j in group_of
            and (a := group_of[i]) != (b := group_of[j])
        }
        # Strongest weakest-match first; ties by the lower IDs (groups stay
        # sorted, so the input order does not matter).
        candidates = [
            (-link, a, b)
            for a, b in pairs
            if (link := _linkage(a, b, scores)) >= min_share
        ]
        if not candidates:
            break
        _, a, b = min(candidates)
        merged = tuple(sorted(a + b))
        for i in merged:
            group_of[i] = merged
    return sorted({g for g in group_of.values() if len(g) >= 2})


def route_groups(
    tracks: Sequence[tuple[int, Track]], params: RouteGroupParams | None = None
) -> tuple[RouteGroup, ...]:
    """Groups of activities that follow the same line.

    ``tracks`` are (track ID, track) pairs; within a group the members keep
    this order (e.g. by date) and the first is the reference for direction.
    """
    p = params or RouteGroupParams()
    if len({i for i, _ in tracks}) != len(tracks):
        raise ValueError("track IDs must be unique")
    scores = pair_scores(tracks, p)
    by_id = dict(tracks)
    position = {i: k for k, (i, _) in enumerate(tracks)}
    out: list[RouteGroup] = []
    for ids in complete_linkage(list(by_id), scores, p.min_share):
        ordered = sorted(ids, key=position.__getitem__)
        first = ordered[0]
        members = [GroupMember(first, True)]
        for i in ordered[1:]:
            members.append(
                GroupMember(
                    i,
                    same_direction(
                        by_id[i],
                        by_id[first],
                        p.overlap_params,
                        share=p.direction_share,
                        min_steps=p.direction_min_steps,
                    ),
                )
            )
        weakest = min(
            scores.get((i, j), 0.0) for k, i in enumerate(ids) for j in ids[k + 1 :]
        )
        out.append(RouteGroup(tuple(members), weakest))
    out.sort(key=lambda g: position[g.members[0].track_id])
    return tuple(out)
