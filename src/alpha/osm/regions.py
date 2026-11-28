"""Which Geofabrik regions cover the areas around the tracks (ADR-025).

The Geofabrik index (``index-v1.json``) lists every region with its outline
and download URLs. Regions overlap (``alps`` and ``dach`` span countries),
so for each sample point of an area the region with the smallest outline
that contains it is taken; together those cover the area with the smallest
downloads. No network here: the index is passed in.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from alpha.basemap import Box
from alpha.domain.paths import covered

PBF_PREFIX = "https://download.geofabrik.de/"


@dataclass(frozen=True)
class Region:
    id: str
    name: str
    pbf_url: str
    polygons: tuple[tuple[np.ndarray, ...], ...]  # (lon, lat) rings


class RegionIndexError(ValueError):
    """The index is not what Geofabrik publishes."""


def _polygons(geometry: dict[str, Any]) -> tuple[tuple[np.ndarray, ...], ...]:
    if geometry["type"] == "Polygon":
        raw = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        raw = geometry["coordinates"]
    else:
        raise RegionIndexError(f"unexpected geometry {geometry['type']}")
    return tuple(
        tuple(np.asarray(ring, dtype=float)[:, :2] for ring in polygon)
        for polygon in raw
    )


def _area(polygons: tuple[tuple[np.ndarray, ...], ...]) -> float:
    """Outline area in square degrees (only for comparing regions)."""
    total = 0.0
    for polygon in polygons:
        for k, ring in enumerate(polygon):
            x, y = ring[:, 0], ring[:, 1]
            a = abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2
            total += a if k == 0 else -a
    return total


def regions_from_index(index: dict[str, Any]) -> list[Region]:
    """Regions with a .osm.pbf download on Geofabrik's own host."""
    out = []
    for feature in index.get("features", []):
        props = feature.get("properties", {})
        url = str(props.get("urls", {}).get("pbf", ""))
        rid = str(props.get("id", ""))
        if not (url.startswith(PBF_PREFIX) and url.endswith(".osm.pbf")):
            continue  # untrusted list: only Geofabrik's own .osm.pbf files
        if not rid or not feature.get("geometry"):
            continue
        out.append(
            Region(
                rid, str(props.get("name", rid)), url, _polygons(feature["geometry"])
            )
        )
    return out


def _contains(region: Region, lon: float, lat: float) -> bool:
    return bool(covered(np.array([lon]), np.array([lat]), region.polygons)[0])


def covering(regions: list[Region], boxes: list[Box], samples: int = 9) -> list[Region]:
    """Smallest regions that cover every sample point of every box. Points in
    no region (open sea) are skipped."""
    areas = {r.id: _area(r.polygons) for r in regions}
    chosen: dict[str, Region] = {}
    for box in boxes:
        for lon in np.linspace(box.west, box.east, samples):
            for lat in np.linspace(box.south, box.north, samples):
                hits = [r for r in regions if _contains(r, float(lon), float(lat))]
                if hits:
                    best = min(hits, key=lambda r: areas[r.id])
                    chosen[best.id] = best
    return sorted(chosen.values(), key=lambda r: r.id)
