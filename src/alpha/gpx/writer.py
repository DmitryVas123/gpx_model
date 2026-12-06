"""Domain track + waypoints -> GPX 1.1 bytes (Phase 14.5, ADR-031).

Writes the track's points as read (recorded elevation, no timestamps: a
plan has none, and estimated times are not clock times) and named
waypoints. Names and descriptions are escaped by gpxpy; nothing from the
original file but the track's name is copied.
"""

import math
from dataclasses import dataclass

import gpxpy
import gpxpy.gpx
import numpy as np

from alpha.domain.track import Track

CREATOR = "ALPHA (alpha-gpx)"


@dataclass(frozen=True)
class Waypoint:
    lat_deg: float
    lon_deg: float
    ele_m: float | None
    name: str
    description: str


def write_gpx(
    track: Track,
    waypoints: tuple[Waypoint, ...],
    name: str | None = None,
    description: str | None = None,
) -> bytes:
    """One ``<trk>`` with a ``<trkseg>`` per source segment, then the waypoints."""
    doc = gpxpy.gpx.GPX()
    doc.creator = CREATOR
    doc.name = name
    doc.description = description
    for w in waypoints:
        doc.waypoints.append(
            gpxpy.gpx.GPXWaypoint(
                w.lat_deg,
                w.lon_deg,
                elevation=w.ele_m,
                name=w.name,
                description=w.description,
            )
        )
    trk = gpxpy.gpx.GPXTrack(name=name)
    doc.tracks.append(trk)
    for segment in np.unique(track.source_segment):
        seg = gpxpy.gpx.GPXTrackSegment()
        for i in np.flatnonzero(track.source_segment == segment):
            ele = float(track.ele_raw_m[i])
            seg.points.append(
                gpxpy.gpx.GPXTrackPoint(
                    float(track.lat_deg[i]),
                    float(track.lon_deg[i]),
                    elevation=ele if math.isfinite(ele) else None,
                )
            )
        trk.segments.append(seg)
    return doc.to_xml(version="1.1").encode("utf-8")
