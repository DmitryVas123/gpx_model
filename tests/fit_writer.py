"""Synthetic FIT files for tests (Phase 16.4): written from plain numbers by
the FIT protocol, with the options the reader must handle (compressed
timestamps, big-endian definitions, developer fields, timer pauses, fields
ALPHA skips, chained files). Not a general FIT writer.
"""

import struct
from collections.abc import Sequence
from dataclasses import dataclass

from alpha.fit.reader import FIT_EPOCH_S, crc16

SEMICIRCLES_PER_DEG = 2**31 / 180.0


@dataclass(frozen=True)
class Point:
    lat: float | None  # None: no position (indoor, before a GPS fix)
    lon: float | None
    ele: float | None
    time_s: float  # POSIX seconds, whole


def semicircles(deg: float) -> int:
    return round(deg * SEMICIRCLES_PER_DEG)


def _definition(
    local: int,
    number: int,
    fields: Sequence[tuple[int, int, int]],
    big_endian: bool = False,
    developer: Sequence[tuple[int, int, int]] = (),
) -> bytes:
    header = 0x40 | local | (0x20 if developer else 0)
    out = bytes([header, 0, 1 if big_endian else 0])
    out += struct.pack(">H" if big_endian else "<H", number) + bytes([len(fields)])
    for f in fields:
        out += bytes(f)
    if developer:
        out += bytes([len(developer)])
        for d in developer:
            out += bytes(d)
    return out


def fit_file(
    points: Sequence[Point],
    *,
    sport: int | None = 17,  # hiking
    file_type: int = 4,  # activity
    manufacturer: int = 1,  # Garmin
    pauses: Sequence[int] = (),  # timer stop before these point indices
    compressed: bool = False,  # compressed timestamps where the step allows
    big_endian: bool = False,
    developer: bool = False,  # one developer field of 2 bytes per record
    plain_altitude: bool = False,  # field 2 (uint16) instead of 78 (uint32)
    heart_rate: bool = True,  # field 3, skipped by the reader
    header_crc: bool = True,
) -> bytes:
    e = ">" if big_endian else "<"
    body = b""
    # file_id: type (enum), manufacturer (uint16), time_created (uint32)
    body += _definition(0, 0, [(0, 1, 0x00), (1, 2, 0x84), (4, 4, 0x86)], big_endian)
    first = int(points[0].time_s) - FIT_EPOCH_S if points else 0
    body += bytes([0]) + struct.pack(e + "BHI", file_type, manufacturer, first)
    # event: timestamp, event (enum), event_type (enum)
    body += _definition(1, 21, [(253, 4, 0x86), (0, 1, 0x00), (1, 1, 0x00)], big_endian)

    def event(time_s: float, kind: int) -> bytes:
        return bytes([1]) + struct.pack(e + "IBB", int(time_s) - FIT_EPOCH_S, 0, kind)

    altitude = (2, 2, 0x84) if plain_altitude else (78, 4, 0x86)
    fields = [(253, 4, 0x86), (0, 4, 0x85), (1, 4, 0x85), altitude]
    if heart_rate:
        fields.append((3, 1, 0x02))
    dev = [(0, 2, 0)] if developer else []
    body += _definition(2, 20, fields, big_endian, dev)
    # The same record without its timestamp, for compressed headers.
    body += _definition(3, 20, fields[1:], big_endian, dev)

    def values(p: Point) -> bytes:
        lat = 0x7FFFFFFF if p.lat is None else semicircles(p.lat)
        lon = 0x7FFFFFFF if p.lon is None else semicircles(p.lon)
        if plain_altitude:
            alt = struct.pack(
                e + "H", 0xFFFF if p.ele is None else round((p.ele + 500) * 5)
            )
        else:
            alt = struct.pack(
                e + "I", 0xFFFFFFFF if p.ele is None else round((p.ele + 500) * 5)
            )
        out = struct.pack(e + "ii", lat, lon) + alt
        if heart_rate:
            out += bytes([120])
        if developer:
            out += b"\x12\x34"
        return out

    body += event(points[0].time_s if points else FIT_EPOCH_S, 0)  # timer start
    last: int | None = None
    for k, p in enumerate(points):
        if k in pauses:
            body += event(points[k - 1].time_s, 4)  # stop all
            body += event(p.time_s, 0)  # start
            last = int(p.time_s) - FIT_EPOCH_S
        stamp = int(p.time_s) - FIT_EPOCH_S
        if compressed and last is not None and 0 <= stamp - last < 32:
            body += bytes([0x80 | (3 << 5) | (stamp & 0x1F)]) + values(p)
        else:
            body += bytes([2]) + struct.pack(e + "I", stamp) + values(p)
        last = stamp
    if sport is not None:
        # session: sport (enum)
        body += _definition(4, 18, [(5, 1, 0x00)], big_endian)
        body += bytes([4, sport])
    header = (
        bytes([14, 0x20])
        + struct.pack("<H", 2132)
        + struct.pack("<I", len(body))
        + b".FIT"
    )
    header += struct.pack("<H", crc16(header) if header_crc else 0)
    data = header + body
    return data + struct.pack("<H", crc16(data))
