"""Cut a PMTiles extract from a large archive with range requests (ADR-023).

Only the archive's header, the directories that cover the wanted tiles, and
those tiles' bytes are read. ``plan`` reads the directories first, so the
exact download size is known before any tile is fetched; ``write`` fetches
the tiles in a few coalesced requests, checks each one, and writes a new
archive.
"""

import gzip
import json
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pmtiles.tile import (
    Compression,
    Entry,
    deserialize_directory,
    deserialize_header,
    find_tile,
    zxy_to_tileid,
)
from pmtiles.writer import Writer

from alpha.basemap.tiles import Box, tiles_in, union_box

# (offset, length) -> bytes; raises on anything but exactly those bytes.
GetBytes = Callable[[int, int], bytes]

HEADER_AND_ROOT = 16_384  # PMTiles v3 keeps header + root directory here
MAX_GAP = 64 * 1024  # join tile ranges closer than this into one request
MAX_REQUEST = 8 * 1024 * 1024


class ExtractError(Exception):
    """The archive or a response is not what was expected."""


@dataclass(frozen=True)
class TileRef:
    tile_id: int
    offset: int  # absolute, in the source archive
    length: int


@dataclass(frozen=True)
class ExtractPlan:
    header: dict[str, Any]  # source header
    metadata: dict[str, Any]  # source metadata (attribution, layers)
    boxes: tuple[Box, ...]
    min_zoom: int
    max_zoom: int
    tiles: tuple[TileRef, ...]  # sorted by tile id; only tiles that exist
    directory_bytes: int  # read while planning

    @property
    def tile_bytes(self) -> int:
        """Bytes to download (identical tiles are fetched once)."""
        return sum(length for _, length in self._ranges())

    @property
    def requests(self) -> int:
        return len(_coalesce(self._ranges()))

    def _ranges(self) -> list[tuple[int, int]]:
        return sorted({(t.offset, t.length) for t in self.tiles})


def _decompress(data: bytes, compression: Compression) -> bytes:
    if compression == Compression.GZIP:
        return gzip.decompress(data)
    if compression == Compression.NONE:
        return data
    raise ExtractError(f"unsupported internal compression {compression}")


def wanted_tiles(boxes: Iterable[Box], min_zoom: int, max_zoom: int) -> list[int]:
    """Sorted tile IDs covering ``boxes`` at every zoom (no network)."""
    box_list = tuple(boxes)
    return sorted(
        {
            zxy_to_tileid(z, x, y)
            for z in range(min_zoom, max_zoom + 1)
            for box in box_list
            for x, y in tiles_in(box, z)
        }
    )


def plan(get: GetBytes, boxes: Iterable[Box], max_zoom: int) -> ExtractPlan:
    """Which tiles of the archive cover ``boxes`` at zoom 0..max_zoom."""
    box_list = tuple(boxes)
    if not box_list:
        raise ValueError("no area to extract")
    first = get(0, HEADER_AND_ROOT)
    try:
        header: dict[str, Any] = dict(deserialize_header(first[:127]))
    except Exception as exc:  # magic number or version
        raise ExtractError(f"not a PMTiles v3 archive: {exc}") from None
    compression = header["internal_compression"]
    top = min(max_zoom, int(header["max_zoom"]))
    bottom = int(header["min_zoom"])
    wanted = wanted_tiles(box_list, bottom, top)

    root_end = header["root_offset"] + header["root_length"]
    root_bytes = (
        first[header["root_offset"] : root_end]
        if root_end <= len(first)
        else get(header["root_offset"], header["root_length"])
    )
    if compression != Compression.GZIP:  # deserialize_directory gunzips itself
        raise ExtractError(f"unsupported directory compression {compression}")
    root = deserialize_directory(root_bytes)
    directory_bytes = len(first)
    leaves: dict[tuple[int, int], list[Entry]] = {}

    def leaf(offset: int, length: int) -> list[Entry]:
        nonlocal directory_bytes
        key = (header["leaf_directory_offset"] + offset, length)
        if key not in leaves:
            raw = get(*key)
            directory_bytes += len(raw)
            leaves[key] = deserialize_directory(raw)
        return leaves[key]

    found: list[TileRef] = []
    for tile_id in wanted:
        directory = root
        for _ in range(4):  # the spec allows at most 3 leaf levels
            entry = find_tile(directory, tile_id)
            if entry is None:
                break  # no such tile in the archive (e.g. empty ocean)
            if entry.run_length == 0:
                directory = leaf(entry.offset, entry.length)
                continue
            found.append(
                TileRef(
                    tile_id, header["tile_data_offset"] + entry.offset, entry.length
                )
            )
            break
        else:
            raise ExtractError("directory deeper than the PMTiles spec allows")

    metadata_raw = get(header["metadata_offset"], header["metadata_length"])
    directory_bytes += len(metadata_raw)
    try:
        metadata = json.loads(_decompress(metadata_raw, compression))
    except (ValueError, OSError, zlib.error) as exc:
        raise ExtractError(f"unreadable metadata: {exc}") from None
    return ExtractPlan(
        header,
        metadata if isinstance(metadata, dict) else {},
        box_list,
        bottom,
        top,
        tuple(found),
        directory_bytes,
    )


def _coalesce(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    joined: list[tuple[int, int]] = []
    for offset, length in ranges:
        if joined:
            start, size = joined[-1]
            end = start + size
            if offset - end <= MAX_GAP and offset + length - start <= MAX_REQUEST:
                joined[-1] = (start, max(end, offset + length) - start)
                continue
        joined.append((offset, length))
    return joined


def write(
    get: GetBytes,
    extract: ExtractPlan,
    out: Path,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Download the planned tiles and write the extract to ``out`` (via a
    temporary file, so a failed download never leaves half an archive).
    Returns the number of tiles written."""
    if not extract.tiles:
        raise ExtractError("no tiles of the archive cover this area")
    blocks = _coalesce(extract._ranges())
    data: dict[tuple[int, int], bytes] = {}
    done = 0
    for start, size in blocks:
        chunk = get(start, size)
        for offset, length in extract._ranges():
            if start <= offset and offset + length <= start + size:
                data[(offset, length)] = chunk[offset - start : offset - start + length]
        done += size
        if progress is not None:
            progress(done, sum(s for _, s in blocks))

    tile_compression = extract.header["tile_compression"]
    for (offset, _), tile in data.items():
        try:
            _decompress(tile, tile_compression)
        except (OSError, EOFError, zlib.error) as exc:
            raise ExtractError(f"tile at byte {offset} is damaged: {exc}") from None

    area = union_box(list(extract.boxes))
    header = {
        "tile_type": extract.header["tile_type"],
        "tile_compression": tile_compression,
        "min_lon_e7": int(area.west * 1e7),
        "min_lat_e7": int(area.south * 1e7),
        "max_lon_e7": int(area.east * 1e7),
        "max_lat_e7": int(area.north * 1e7),
        "center_zoom": min(extract.max_zoom, 12),
        "center_lon_e7": int((area.west + area.east) / 2 * 1e7),
        "center_lat_e7": int((area.south + area.north) / 2 * 1e7),
    }
    partial = out.with_suffix(out.suffix + ".part")
    out.parent.mkdir(parents=True, exist_ok=True)
    with partial.open("wb") as f:
        writer = Writer(f)  # type: ignore[no-untyped-call]
        for t in extract.tiles:
            writer.write_tile(t.tile_id, data[(t.offset, t.length)])  # type: ignore[no-untyped-call]
        writer.finalize(header, extract.metadata)  # type: ignore[no-untyped-call]
    partial.replace(out)
    return len(extract.tiles)
