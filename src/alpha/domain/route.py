"""A planned route with its way back (Phase 15, ADR-035).

The way back is the route itself reversed (15.5) or another planned route
the user chose (15.6). The result is one ``Track`` that the analysis treats
like any other, so the profile, climb sections, timeline, and scenarios
cover the whole hike.

-   **Same way back:** the reversed points follow the route, sharing the
    turnaround point (no step of zero length is added). The last source
    segment continues through the turnaround, so the elevation hysteresis
    does not restart at the top.
-   **Another plan:** its points follow as new source segments. The gap
    between the legs is therefore never counted as distance or elevation
    change (CLAUDE.md §5). The way back is reversed when its end, not its
    start, lies nearer the first leg's end.

Timestamps are dropped (NaN): a plan has none, and estimated times are not
clock times. Nothing here reads or writes files.
"""

from dataclasses import dataclass

import numpy as np

from alpha.domain.geodesy import geodesic_distances_m
from alpha.domain.track import Track


@dataclass(frozen=True)
class JoinedRoute:
    track: Track
    turnaround_index: int  # last point of the first leg
    back_reversed: bool  # the way back runs against its own direction
    gap_m: float  # straight line between the legs, not counted (0: same way)
    end_to_start_m: float  # straight line from the joined end to the start


def _distance(a: Track, i: int, b: Track, j: int) -> float:
    return float(
        geodesic_distances_m(
            a.lat_deg[i : i + 1],
            a.lon_deg[i : i + 1],
            b.lat_deg[j : j + 1],
            b.lon_deg[j : j + 1],
        )[0]
    )


def end_to_start_m(track: Track) -> float | None:
    """Straight-line distance from the last point to the first (None when
    the track is empty)."""
    if track.point_count == 0:
        return None
    return _distance(track, track.point_count - 1, track, 0)


def reversed_track(track: Track) -> Track:
    """The same points in the opposite order. Source segments keep their
    points and are renumbered so that the order stays non-decreasing."""
    segment = track.source_segment[::-1]
    top = int(segment.max()) if track.point_count else 0
    return Track(
        name=track.name,
        kind=track.kind,
        kind_inferred_by=track.kind_inferred_by,
        elevation_source=track.elevation_source,
        elevation_source_inferred_by=track.elevation_source_inferred_by,
        activity_type=track.activity_type,
        lat_deg=track.lat_deg[::-1],
        lon_deg=track.lon_deg[::-1],
        ele_raw_m=track.ele_raw_m[::-1],
        time_utc_s=np.full(track.point_count, np.nan),
        source_segment=top - segment,
    )


def _concat(first: Track, second: Track, segment_offset: int) -> Track:
    return Track(
        name=first.name,
        kind=first.kind,
        kind_inferred_by=first.kind_inferred_by,
        elevation_source=first.elevation_source,
        elevation_source_inferred_by=first.elevation_source_inferred_by,
        activity_type=first.activity_type,
        lat_deg=np.concatenate([first.lat_deg, second.lat_deg]),
        lon_deg=np.concatenate([first.lon_deg, second.lon_deg]),
        ele_raw_m=np.concatenate([first.ele_raw_m, second.ele_raw_m]),
        time_utc_s=np.full(first.point_count + second.point_count, np.nan),
        source_segment=np.concatenate(
            [first.source_segment, second.source_segment + segment_offset]
        ),
    )


def there_and_back(track: Track) -> JoinedRoute:
    """The route followed by itself reversed, back to its start."""
    if track.point_count < 2:
        raise ValueError("a way back needs a route of at least two points")
    back = reversed_track(track)
    # Drop the repeated turnaround point; the way back continues the last
    # source segment (reversed numbering: last segment -> 0).
    rest = Track(
        name=back.name,
        kind=back.kind,
        kind_inferred_by=back.kind_inferred_by,
        elevation_source=back.elevation_source,
        elevation_source_inferred_by=back.elevation_source_inferred_by,
        activity_type=back.activity_type,
        lat_deg=back.lat_deg[1:],
        lon_deg=back.lon_deg[1:],
        ele_raw_m=back.ele_raw_m[1:],
        time_utc_s=back.time_utc_s[1:],
        source_segment=back.source_segment[1:],
    )
    joined = _concat(track, rest, int(track.source_segment[-1]))
    return JoinedRoute(joined, track.point_count - 1, True, 0.0, 0.0)


def with_way_back(route: Track, back: Track) -> JoinedRoute:
    """``route`` followed by ``back`` (reversed when its end lies nearer the
    route's end than its start does), as new source segments."""
    if route.point_count < 2 or back.point_count < 2:
        raise ValueError("a way back needs two routes of at least two points")
    end = route.point_count - 1
    to_start = _distance(route, end, back, 0)
    to_end = _distance(route, end, back, back.point_count - 1)
    flip = to_end < to_start
    leg = reversed_track(back) if flip else back
    offset = int(route.source_segment[-1]) + 1 - int(leg.source_segment[0])
    joined = _concat(route, leg, offset)
    return JoinedRoute(
        joined,
        end,
        flip,
        min(to_start, to_end),
        _distance(joined, joined.point_count - 1, joined, 0),
    )
