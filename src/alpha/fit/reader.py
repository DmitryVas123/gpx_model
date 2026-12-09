"""FIT activity bytes -> domain tracks (Phase 16.4, ADR-041).

A minimal reader of the FIT protocol (Garmin's binary activity format),
written for ALPHA instead of a library. It reads only what a GPX track holds:

-   ``record`` messages (global number 20): ``timestamp`` (253),
    ``position_lat`` (0) and ``position_long`` (1) in semicircles,
    ``enhanced_altitude`` (78), else ``altitude`` (2);
-   ``event`` messages (21) of the timer: a stop and a later start begin a
    new source segment, so no distance or elevation change is counted
    across a pause (as a new ``<trkseg>`` in GPX);
-   ``file_id`` (0): only activity files are read; the manufacturer names
    the creator;
-   ``session`` (18): the sport, as the activity type.

Everything else (heart rate, cadence, power, temperature, device and user
data, developer fields) is skipped by its declared size and never decoded.
The file and header checksums are checked: a damaged or truncated file is
refused, never read in part. Chained FIT files are read one after another.
The input bytes are never modified.
"""

import math
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

import numpy as np

from alpha.domain.classify import infer_elevation_source, infer_kind
from alpha.domain.quality import QualityWarning, WarningCode
from alpha.domain.track import Track
from alpha.gpx.reader import (
    DEFAULT_MAX_BYTES,
    GpxDocument,
    GpxReadError,
    ReadErrorCode,
    SourceElement,
    SourceTrack,
)

# Recorded with every import (provenance). Bump when the reader changes what
# it reads.
PARSER_NAME = "alpha.fit"
PARSER_VERSION = "1"

FIT_EPOCH_S = 631_065_600  # 1989-12-31 00:00:00 UTC in POSIX seconds
SEMICIRCLE_DEG = 180.0 / 2**31

MESG_FILE_ID, MESG_SESSION, MESG_RECORD, MESG_EVENT = 0, 18, 20, 21
FILE_TYPE_ACTIVITY = 4
EVENT_TIMER = 0
EVENT_TYPE_START, EVENT_TYPE_STOP, EVENT_TYPE_STOP_ALL = 0, 1, 4

# FIT sports (session field 5) as the activity types ALPHA uses in GPX.
SPORTS = {
    1: "running",
    2: "cycling",
    11: "walking",
    16: "mountaineering",
    17: "hiking",
}
# Common manufacturers (file_id field 1), for the creator only.
MANUFACTURERS = {
    1: "Garmin",
    23: "Suunto",
    32: "Wahoo",
    123: "Polar",
    265: "Strava",
    289: "Hammerhead",
    294: "Coros",
}

# Base types (low 5 bits of the base type byte): struct code and the value
# that means "invalid".
_BASE: dict[int, tuple[str, int]] = {
    0x00: ("B", 0xFF),  # enum
    0x01: ("b", 0x7F),  # sint8
    0x02: ("B", 0xFF),  # uint8
    0x03: ("h", 0x7FFF),  # sint16
    0x04: ("H", 0xFFFF),  # uint16
    0x05: ("i", 0x7FFFFFFF),  # sint32
    0x06: ("I", 0xFFFFFFFF),  # uint32
    0x0A: ("B", 0x00),  # uint8z
    0x0B: ("H", 0x0000),  # uint16z
    0x0C: ("I", 0x00000000),  # uint32z
}

_CRC_TABLE = (
    0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
    0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400,
)  # fmt: skip


def crc16(data: bytes, crc: int = 0) -> int:
    """The FIT checksum (CRC-16/ARC), four bits at a time as the protocol."""
    for byte in data:
        for nibble in (byte & 0x0F, byte >> 4):
            tmp = _CRC_TABLE[crc & 0x0F]
            crc = (crc >> 4) & 0x0FFF
            crc = crc ^ tmp ^ _CRC_TABLE[nibble]
    return crc


def is_fit(data: bytes) -> bool:
    """Does the file start with a FIT header (".FIT" at bytes 8-11)?"""
    return len(data) >= 12 and data[8:12] == b".FIT"


def _invalid(message: str) -> GpxReadError:
    return GpxReadError(ReadErrorCode.INVALID_FIT, message)


@dataclass(frozen=True)
class _Field:
    number: int
    size: int
    base: int


@dataclass(frozen=True)
class _Definition:
    global_number: int
    big_endian: bool
    fields: tuple[_Field, ...]
    developer_size: int  # bytes of developer fields, skipped

    @property
    def size(self) -> int:
        return sum(f.size for f in self.fields) + self.developer_size


@dataclass
class _State:
    lat: list[float] = field(default_factory=list)
    lon: list[float] = field(default_factory=list)
    ele: list[float] = field(default_factory=list)
    time: list[float] = field(default_factory=list)
    segment: list[int] = field(default_factory=list)
    invalid: list[int] = field(default_factory=list)  # record index in the file
    records: int = 0
    current_segment: int = 0
    stopped: bool = False
    file_types: list[int | None] = field(default_factory=list)
    manufacturer: int | None = None
    sport: int | None = None


def _value(raw: bytes, f: _Field, big_endian: bool) -> int | None:
    """One integer field; None when invalid or of a type ALPHA never reads."""
    base = _BASE.get(f.base & 0x1F)
    if base is None:
        return None
    code, invalid = base
    width = struct.calcsize(code)
    if f.size != width:  # an array or an unexpected size: not a field we read
        return None
    value: int = struct.unpack((">" if big_endian else "<") + code, raw)[0]
    return None if value == invalid else value


def _messages(
    data: bytes, start: int, end: int
) -> Iterator[tuple[int, dict[int, int | None]]]:
    """(global message number, {field number: value}) for each data message
    in ``data[start:end]``; compressed timestamps are expanded into 253."""
    definitions: dict[int, _Definition] = {}
    last_time: int | None = None
    at = start
    while at < end:
        header = data[at]
        at += 1
        compressed = bool(header & 0x80)
        if not compressed and header & 0x40:  # a definition message
            if at + 5 > end:
                raise _invalid("a definition message runs past the end of the data")
            big_endian = data[at + 1] == 1
            number = struct.unpack(">H" if big_endian else "<H", data[at + 2 : at + 4])[
                0
            ]
            count = data[at + 4]
            at += 5
            if at + 3 * count > end:
                raise _invalid("a definition message runs past the end of the data")
            fields = tuple(
                _Field(data[at + 3 * k], data[at + 3 * k + 1], data[at + 3 * k + 2])
                for k in range(count)
            )
            at += 3 * count
            developer = 0
            if header & 0x20:  # developer fields: skipped by size
                dev_count = data[at]
                at += 1
                if at + 3 * dev_count > end:
                    raise _invalid("a definition message runs past the end of the data")
                developer = sum(data[at + 3 * k + 1] for k in range(dev_count))
                at += 3 * dev_count
            definitions[header & 0x0F] = _Definition(
                number, big_endian, fields, developer
            )
            continue
        local = (header >> 5) & 0x03 if compressed else header & 0x0F
        definition = definitions.get(local)
        if definition is None:
            raise _invalid(
                f"a data message uses local type {local} before its definition"
            )
        if at + definition.size > end:
            raise _invalid("a data message runs past the end of the data")
        values: dict[int, int | None] = {}
        offset = at
        for f in definition.fields:
            values[f.number] = _value(
                data[offset : offset + f.size], f, definition.big_endian
            )
            offset += f.size
        at += definition.size
        if compressed:
            if last_time is None:
                raise _invalid("a compressed timestamp comes before any full timestamp")
            time_offset = header & 0x1F
            expanded = (last_time & ~0x1F) + time_offset
            if time_offset < (last_time & 0x1F):
                expanded += 0x20  # the five bits rolled over
            values[253] = expanded
        full = values.get(253)
        if full is not None:
            last_time = full
        yield definition.global_number, values


def _handle(state: _State, number: int, values: dict[int, int | None]) -> None:
    if number == MESG_FILE_ID:
        state.file_types.append(values.get(0))
        if values.get(1) is not None:
            state.manufacturer = values.get(1)
    elif number == MESG_SESSION:
        if state.sport is None and values.get(5) is not None:
            state.sport = values.get(5)
    elif number == MESG_EVENT:
        if values.get(0) == EVENT_TIMER:
            kind = values.get(1)
            if kind in (EVENT_TYPE_STOP, EVENT_TYPE_STOP_ALL):
                state.stopped = True
            elif kind == EVENT_TYPE_START and state.stopped:
                state.stopped = False
                if state.time:  # a new source segment after a pause
                    state.current_segment += 1
    elif number == MESG_RECORD:
        index = state.records
        state.records += 1
        lat, lon = values.get(0), values.get(1)
        if lat is None or lon is None:
            state.invalid.append(index)
            return
        lat_deg, lon_deg = lat * SEMICIRCLE_DEG, lon * SEMICIRCLE_DEG
        if not (abs(lat_deg) <= 90 and abs(lon_deg) <= 180):
            state.invalid.append(index)
            return
        enhanced, plain = values.get(78), values.get(2)
        if enhanced is not None:
            ele = enhanced / 5.0 - 500.0
        elif plain is not None:
            ele = plain / 5.0 - 500.0
        else:
            ele = math.nan
        stamp = values.get(253)
        state.lat.append(lat_deg)
        state.lon.append(lon_deg)
        state.ele.append(ele)
        state.time.append(math.nan if stamp is None else float(stamp + FIT_EPOCH_S))
        state.segment.append(state.current_segment)


def _files(data: bytes) -> Iterator[tuple[int, int]]:
    """(start, end) of the data records of each chained FIT file, after
    checking its header and checksums."""
    at = 0
    while at < len(data):
        if len(data) - at < 12:
            raise _invalid("trailing bytes after the last FIT file")
        size = data[at]
        if size not in (12, 14) or data[at + 8 : at + 12] != b".FIT":
            raise _invalid("not a FIT header")
        if size == 14 and len(data) - at >= 14:
            stored = struct.unpack("<H", data[at + 12 : at + 14])[0]
            if stored != 0 and stored != crc16(data[at : at + 12]):
                raise _invalid(
                    "the header checksum does not match: the file is damaged"
                )
        data_size = struct.unpack("<I", data[at + 4 : at + 8])[0]
        start, end = at + size, at + size + data_size
        if end + 2 > len(data):
            raise _invalid("the file is shorter than its header says: it is truncated")
        stored = struct.unpack("<H", data[end : end + 2])[0]
        if stored != crc16(data[at:end]):
            raise _invalid("the file checksum does not match: the file is damaged")
        yield start, end
        at = end + 2


def read_fit(data: bytes, max_bytes: int = DEFAULT_MAX_BYTES) -> GpxDocument:
    """Parse FIT bytes into one track. Raises :class:`GpxReadError` (code
    ``INVALID_FIT``) when the file cannot be read at all."""
    if len(data) == 0:
        raise GpxReadError(ReadErrorCode.EMPTY_FILE, "The file is empty.")
    if len(data) > max_bytes:
        raise GpxReadError(
            ReadErrorCode.FILE_TOO_LARGE,
            f"The file is {len(data)} bytes; the limit is {max_bytes}.",
        )
    state = _State()
    for start, end in _files(data):
        for number, values in _messages(data, start, end):
            _handle(state, number, values)
    types = {t for t in state.file_types if t is not None}
    if types and FILE_TYPE_ACTIVITY not in types:
        raise _invalid(
            f"FIT file type {sorted(types)[0]}: only activity files (type 4) are read"
        )

    creator = "FIT"
    if state.manufacturer is not None:
        name = MANUFACTURERS.get(state.manufacturer)
        creator = f"FIT ({name or f'manufacturer {state.manufacturer}'})"
    time_arr = np.array(state.time, dtype=np.float64)
    ele_arr = np.array(state.ele, dtype=np.float64)
    kind, kind_by = infer_kind(time_arr)
    ele_source, ele_by = infer_elevation_source(ele_arr, time_arr, creator)
    track = Track(
        name=None,
        kind=kind,
        kind_inferred_by=kind_by,
        elevation_source=ele_source,
        elevation_source_inferred_by=ele_by,
        activity_type=None if state.sport is None else SPORTS.get(state.sport),
        lat_deg=np.array(state.lat, dtype=np.float64),
        lon_deg=np.array(state.lon, dtype=np.float64),
        ele_raw_m=ele_arr,
        time_utc_s=time_arr,
        source_segment=np.array(state.segment, dtype=np.int32),
    )
    read_warnings: tuple[QualityWarning, ...] = ()
    if state.invalid:
        read_warnings = (
            QualityWarning(
                WarningCode.INVALID_COORDINATE,
                f"{len(state.invalid)} point(s) with out-of-range or missing "
                "coordinates were excluded. Indices refer to the order in the "
                "file, not to the track arrays.",
                tuple(state.invalid),
                len(state.invalid),
            ),
        )
    warnings: tuple[QualityWarning, ...] = ()
    if track.point_count == 0:
        warnings = (
            QualityWarning(
                WarningCode.NO_TRACKS,
                "The file contains no record with a valid position.",
            ),
        )
    return GpxDocument(
        creator=creator,
        gpx_version=None,
        waypoint_count=0,
        tracks=(SourceTrack(SourceElement.FIT, 0, track, read_warnings),),
        warnings=warnings,
    )
