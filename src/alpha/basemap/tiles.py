"""Web Mercator tile arithmetic for the basemap extract (ADR-023).

Pure functions on plain numbers: which tiles cover a few boxes around the
tracks, at every zoom level.
"""

import math
from dataclasses import dataclass

MAX_LAT = 85.0511287798  # Web Mercator limit
EARTH_M_PER_DEG = 111_320.0


@dataclass(frozen=True)
class Box:
    west: float
    south: float
    east: float
    north: float

    def __post_init__(self) -> None:
        if not (self.west <= self.east and self.south <= self.north):
            raise ValueError("box must have west <= east and south <= north")


def lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 1 << z
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tile_edges(x: int, y: int, z: int) -> Box:
    n = 1 << z

    def lat(row: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))

    return Box(x / n * 360.0 - 180.0, lat(y + 1), (x + 1) / n * 360.0 - 180.0, lat(y))


def expand(box: Box, margin_m: float) -> Box:
    """The box grown by ``margin_m`` on every side."""
    dlat = margin_m / EARTH_M_PER_DEG
    mid = math.radians((box.south + box.north) / 2)
    dlon = margin_m / (EARTH_M_PER_DEG * max(math.cos(mid), 0.01))
    return Box(
        max(box.west - dlon, -180.0),
        max(box.south - dlat, -MAX_LAT),
        min(box.east + dlon, 180.0),
        min(box.north + dlat, MAX_LAT),
    )


def snap(box: Box, z: int) -> Box:
    """The box grown to whole tiles of zoom ``z``: what a server can learn
    from the requests is then only which of those tiles are covered."""
    x0, y1 = lonlat_to_tile(box.west, box.south, z)
    x1, y0 = lonlat_to_tile(box.east, box.north, z)
    a, b = tile_edges(x0, y0, z), tile_edges(x1, y1, z)
    return Box(a.west, b.south, b.east, a.north)


def _overlap(a: Box, b: Box) -> bool:
    return not (
        a.east < b.west or b.east < a.west or a.north < b.south or b.north < a.south
    )


def merge(boxes: list[Box]) -> list[Box]:
    """Overlapping or touching boxes joined, until none overlap."""
    result = list(boxes)
    changed = True
    while changed:
        changed = False
        for i in range(len(result)):
            for j in range(i + 1, len(result)):
                a, b = result[i], result[j]
                if _overlap(a, b):
                    result[i] = Box(
                        min(a.west, b.west),
                        min(a.south, b.south),
                        max(a.east, b.east),
                        max(a.north, b.north),
                    )
                    del result[j]
                    changed = True
                    break
            if changed:
                break
    return sorted(result, key=lambda b: (b.west, b.south))


def tiles_in(box: Box, z: int) -> list[tuple[int, int]]:
    x0, y1 = lonlat_to_tile(box.west, box.south, z)
    x1, y0 = lonlat_to_tile(box.east, box.north, z)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def union_box(boxes: list[Box]) -> Box:
    return Box(
        min(b.west for b in boxes),
        min(b.south for b in boxes),
        max(b.east for b in boxes),
        max(b.north for b in boxes),
    )
