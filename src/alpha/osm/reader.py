"""Read mapped ways near the tracks from OSM files (ADR-025).

Regional files are large (Bavarian districts about 100-300 MB). They are read
once, by ``alpha get-osm``, and only ways with a ``highway`` tag that come
near the areas around the tracks are kept, as a small cache
(``paths.npz``): segment columns, and per way its ``highway``,
``surface``, and ``tracktype``. No other tag is kept; in particular no
difficulty tags.
"""

import json
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import osmium

from alpha.basemap import Box
from alpha.domain.paths import PathNetwork

KEEP = ("highway", "surface", "tracktype")
CACHE = "paths.npz"
CACHE_INFO = "paths.json"


def _inside_any(lon: float, lat: float, boxes: list[Box]) -> bool:
    return any(b.west <= lon <= b.east and b.south <= lat <= b.north for b in boxes)


def read_ways(paths: list[Path], boxes: list[Box]) -> PathNetwork:
    """Ways with a highway tag that have a node inside one of ``boxes``.
    Ways present in two overlapping regions are kept once."""
    seen: set[int] = set()
    lon1: list[float] = []
    lat1: list[float] = []
    lon2: list[float] = []
    lat2: list[float] = []
    way: list[int] = []
    highway: list[str] = []
    surface: list[str | None] = []
    tracktype: list[str | None] = []
    for path in paths:
        processor = (
            osmium.FileProcessor(str(path))
            .with_locations()
            .with_filter(osmium.filter.KeyFilter("highway"))
        )
        for obj in processor:
            if not isinstance(obj, osmium.osm.Way) or obj.id in seen:
                continue
            try:
                coords = [(n.lon, n.lat) for n in obj.nodes]
            except osmium.InvalidLocationError:
                continue  # a node outside the regional file
            if len(coords) < 2 or not any(_inside_any(x, y, boxes) for x, y in coords):
                continue
            seen.add(obj.id)
            index = len(highway)
            tags = obj.tags
            highway.append(str(tags.get("highway")))
            surface.append(tags.get("surface"))
            tracktype.append(tags.get("tracktype"))
            for (a, b), (c, d) in pairwise(coords):
                lon1.append(a)
                lat1.append(b)
                lon2.append(c)
                lat2.append(d)
                way.append(index)
    return PathNetwork(
        np.asarray(lon1, dtype=np.float64),
        np.asarray(lat1, dtype=np.float64),
        np.asarray(lon2, dtype=np.float64),
        np.asarray(lat2, dtype=np.float64),
        np.asarray(way, dtype=np.int32),
        tuple(highway),
        tuple(surface),
        tuple(tracktype),
    )


def save(network: PathNetwork, directory: Path, info: dict[str, Any]) -> None:
    """Write the cache: arrays to ``paths.npz``, tags and the region outlines
    (coverage) to ``paths.json``. Both via temporary files."""
    directory.mkdir(parents=True, exist_ok=True)
    arrays = directory / (CACHE + ".part")
    with arrays.open("wb") as f:
        np.savez_compressed(
            f,
            lon1=network.lon1,
            lat1=network.lat1,
            lon2=network.lon2,
            lat2=network.lat2,
            way=network.way,
        )
    meta = {
        **info,
        "tags": {
            "highway": list(network.highway),
            "surface": list(network.surface),
            "tracktype": list(network.tracktype),
        },
        "coverage": [
            [ring.tolist() for ring in polygon] for polygon in network.coverage
        ],
    }
    text = directory / (CACHE_INFO + ".part")
    text.write_text(json.dumps(meta), encoding="utf-8", newline="\n")
    arrays.replace(directory / CACHE)
    text.replace(directory / CACHE_INFO)


def has_cache(directory: Path) -> bool:
    """Whether path data is stored, without loading it."""
    return (directory / CACHE).is_file() and (directory / CACHE_INFO).is_file()


def load(directory: Path) -> tuple[PathNetwork, dict[str, Any]] | None:
    """The cached network and its info, or None if there is none."""
    arrays, text = directory / CACHE, directory / CACHE_INFO
    if not (arrays.is_file() and text.is_file()):
        return None
    meta = json.loads(text.read_text(encoding="utf-8"))
    tags = meta.pop("tags")
    coverage = tuple(
        tuple(np.asarray(ring, dtype=float) for ring in polygon)
        for polygon in meta.pop("coverage")
    )
    with np.load(arrays) as data:
        network = PathNetwork(
            data["lon1"],
            data["lat1"],
            data["lon2"],
            data["lat2"],
            data["way"],
            tuple(tags["highway"]),
            tuple(tags["surface"]),
            tuple(tags["tracktype"]),
            coverage,
        )
    return network, meta
