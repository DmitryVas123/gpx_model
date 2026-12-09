"""The same climb on different activities, by shape (Phase 16.2, ADR-040).

Every uphill climb section is cut out of its track as its own line (the
points from the last one at or before its start to the first one at or after
its end, along the jitter-filtered distance of the profile). Two climb lines
are the same climb when each follows the other (``domain.overlap``) by at
least ``min_share`` and they are not walked opposite ways
(``same_direction`` is not False). Both are uphill sections, so the direction
is set by the elevation already; the check only refuses a pair whose
elevations disagree about it. "Unclear" (a climb with tight switchbacks runs
along itself) is accepted for the same reason.

Climbs group by complete linkage, as same-line groups (ADR-032): a climb that
is part of different routes is found too, but a short climb never joins a
long one it is only a part of (both shares must reach ``min_share``). A
climb walked twice on one activity (a lap) counts twice. Nothing is stored;
only track IDs, climb indices and shares leave this module.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.overlap import overlap, same_direction
from alpha.domain.profile import cumulative_distance_m
from alpha.domain.route_groups import RouteGroupParams, complete_linkage, pair_scores
from alpha.domain.track import Track


@dataclass(frozen=True, order=True)
class ClimbRef:
    track_id: int
    climb_index: int  # position in the analysis' climbs (up and down sections)


@dataclass(frozen=True)
class ClimbGroup:
    members: tuple[ClimbRef, ...]  # in the caller's order
    min_score: float  # the weakest match between two members


def climb_line(track: Track, climb: ClimbSection, min_step_m: float) -> Track:
    """The points of ``track`` that make up ``climb``: from the last point at
    or before its start to the first point at or after its end, along the
    jitter-filtered distance (``min_step_m``, as the profile). Source
    segments are kept, so nothing is joined across a gap."""
    distance = cumulative_distance_m(track, min_step_m)
    if distance.size == 0:
        return track
    first = int(np.searchsorted(distance, climb.start_distance_m, side="right")) - 1
    last = int(np.searchsorted(distance, climb.end_distance_m, side="left"))
    keep = slice(max(first, 0), min(last, distance.size - 1) + 1)
    return Track(
        track.name,
        track.kind,
        track.kind_inferred_by,
        track.elevation_source,
        track.elevation_source_inferred_by,
        track.activity_type,
        track.lat_deg[keep],
        track.lon_deg[keep],
        track.ele_raw_m[keep],
        track.time_utc_s[keep],
        track.source_segment[keep],
    )


def uphill_lines(
    track_id: int,
    track: Track,
    climbs: Sequence[ClimbSection],
    min_step_m: float,
) -> list[tuple[ClimbRef, Track]]:
    """The uphill climb sections of one track, each as its own line."""
    return [
        (ClimbRef(track_id, k), climb_line(track, c, min_step_m))
        for k, c in enumerate(climbs)
        if c.direction is Direction.UP
    ]


def _not_opposite(a: Track, b: Track, p: RouteGroupParams) -> bool:
    return (
        same_direction(
            a,
            b,
            p.overlap_params,
            share=p.direction_share,
            min_steps=p.direction_min_steps,
        )
        is not False
    )


def same_climbs(
    lines: Sequence[tuple[ClimbRef, Track]], params: RouteGroupParams | None = None
) -> tuple[ClimbGroup, ...]:
    """Groups of uphill climb lines that are the same climb, in the order of
    their first member in ``lines``; members keep that order too."""
    p = params or RouteGroupParams()
    refs = [r for r, _ in lines]
    if len(set(refs)) != len(refs):
        raise ValueError("climb references must be unique")
    numbered = [(k, t) for k, (_, t) in enumerate(lines)]
    scores = {
        pair: score
        for pair, score in pair_scores(numbered, p).items()
        if score >= p.min_share
        and _not_opposite(numbered[pair[0]][1], numbered[pair[1]][1], p)
    }
    out: list[ClimbGroup] = []
    for ids in complete_linkage(range(len(lines)), scores, p.min_share):
        weakest = min(
            scores.get((i, j), 0.0) for k, i in enumerate(ids) for j in ids[k + 1 :]
        )
        out.append(ClimbGroup(tuple(refs[i] for i in ids), weakest))
    return tuple(out)


def climbs_like(
    reference: Track,
    lines: Sequence[tuple[ClimbRef, Track]],
    params: RouteGroupParams | None = None,
) -> list[tuple[ClimbRef, float]]:
    """The climb lines that are the same climb as ``reference`` (pairwise,
    not a group), with their score, in the order of ``lines``."""
    p = params or RouteGroupParams()
    out: list[tuple[ClimbRef, float]] = []
    for ref, line in lines:
        score = overlap(reference, line, p.overlap_params).score
        if score >= p.min_share and _not_opposite(line, reference, p):
            out.append((ref, score))
    return out
