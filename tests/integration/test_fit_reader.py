"""The FIT reader (Phase 16.4, ADR-041) on synthetic FIT files whose content
is known: positions, elevation, times, pauses, and the protocol's options."""

import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from alpha.domain.analysis import analyse
from alpha.domain.track import TrackKind
from alpha.fit.reader import FIT_EPOCH_S, SEMICIRCLE_DEG, crc16, is_fit, read_fit
from alpha.gpx.reader import GpxReadError, ReadErrorCode, SourceElement, read_gpx
from tests.fit_writer import Point, fit_file
from tests.helpers import DEG_PER_METRE, LAT0, LON0, gpx_doc, trk, trkpt

T0 = 1_780_000_000.0  # a whole second after the FIT epoch


def walk(n: int = 60, step_s: float = 5.0) -> list[Point]:
    """Due north, 5 m every 5 s, climbing 0.5 m per point."""
    return [
        Point(LAT0 + 5 * k * DEG_PER_METRE, LON0, 600.0 + 0.5 * k, T0 + step_s * k)
        for k in range(n)
    ]


def as_read(deg: float) -> float:
    """A coordinate after the round trip through semicircles."""
    return round(deg / SEMICIRCLE_DEG) * SEMICIRCLE_DEG


def test_the_checksum_is_crc16_arc() -> None:
    # The standard check value of CRC-16/ARC, independent of this reader.
    assert crc16(b"123456789") == 0xBB3D


def test_a_walk_reads_back_point_by_point() -> None:
    points = walk()
    doc = read_fit(fit_file(points))
    (source,) = doc.tracks
    t = source.track
    assert source.element is SourceElement.FIT and source.index_in_element == 0
    assert doc.creator == "FIT (Garmin)" and doc.gpx_version is None
    assert t.point_count == len(points)
    assert t.lat_deg == pytest.approx([as_read(p.lat or 0) for p in points], abs=1e-12)
    assert t.lon_deg == pytest.approx([as_read(LON0)] * len(points), abs=1e-12)
    assert t.ele_raw_m == pytest.approx([p.ele for p in points], abs=0.1)  # 0.2 m steps
    assert t.time_utc_s.tolist() == [p.time_s for p in points]
    assert t.activity_type == "hiking"
    assert t.kind is TrackKind.ACTIVITY
    assert set(t.source_segment.tolist()) == {0}
    assert source.read_warnings == () and doc.warnings == ()


@pytest.mark.parametrize(
    "options",
    [
        {"compressed": True},
        {"big_endian": True},
        {"developer": True},
        {"plain_altitude": True},
        {"heart_rate": False},
        {"header_crc": False},
        {"compressed": True, "big_endian": True, "developer": True},
    ],
)
def test_protocol_options_read_the_same(options: dict[str, Any]) -> None:
    points = walk()
    plain = read_fit(fit_file(points)).tracks[0].track
    other = read_fit(fit_file(points, **options)).tracks[0].track
    for column in ("lat_deg", "lon_deg", "ele_raw_m", "time_utc_s", "source_segment"):
        assert getattr(other, column).tolist() == getattr(plain, column).tolist()


def test_compressed_timestamps_roll_over_32_seconds() -> None:
    # Steps of 7 s cross the five-bit boundary many times.
    points = walk(n=40, step_s=7.0)
    t = read_fit(fit_file(points, compressed=True)).tracks[0].track
    assert t.time_utc_s.tolist() == [p.time_s for p in points]


def test_a_timer_pause_starts_a_new_source_segment() -> None:
    points = walk(n=30)
    later = [Point(p.lat, p.lon, p.ele, p.time_s + 600) for p in points[15:]]
    t = read_fit(fit_file(points[:15] + later, pauses=[15])).tracks[0].track
    assert t.source_segment.tolist() == [0] * 15 + [1] * 15
    # No distance across the pause: the analysis never sums over it.
    assert analyse(t).summary.distance_m == pytest.approx(2 * 14 * 5.0, rel=0.01)


def test_records_without_a_position_are_excluded_and_reported() -> None:
    points = walk(n=10)
    points[0] = Point(None, None, 600.0, points[0].time_s)  # before a GPS fix
    points[4] = Point(None, None, 602.0, points[4].time_s)
    source = read_fit(fit_file(points)).tracks[0]
    assert source.track.point_count == 8
    (warning,) = source.read_warnings
    assert warning.code == "INVALID_COORDINATE" and warning.point_indices == (0, 4)


def test_missing_elevation_is_nan_never_zero() -> None:
    points = walk(n=5)
    points[2] = Point(points[2].lat, points[2].lon, None, points[2].time_s)
    t = read_fit(fit_file(points)).tracks[0].track
    assert math.isnan(t.ele_raw_m[2]) and not np.isnan(np.delete(t.ele_raw_m, 2)).any()


@pytest.mark.parametrize(
    ("sport", "expected"), [(17, "hiking"), (11, "walking"), (5, None), (None, None)]
)
def test_the_sport_is_the_activity_type(
    sport: int | None, expected: str | None
) -> None:
    t = read_fit(fit_file(walk(n=5), sport=sport)).tracks[0].track
    assert t.activity_type == expected


def test_chained_files_are_read_one_after_another() -> None:
    first, second = walk(n=10), walk(n=10)
    second = [Point(p.lat, p.lon, p.ele, p.time_s + 3600) for p in second]
    t = read_fit(fit_file(first) + fit_file(second)).tracks[0].track
    assert t.point_count == 20
    assert t.time_utc_s[10] == second[0].time_s


def test_an_unknown_manufacturer_is_named_by_number() -> None:
    assert read_fit(fit_file(walk(n=3), manufacturer=999)).creator == (
        "FIT (manufacturer 999)"
    )


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda b: b[:-10], "truncated"),
        (lambda b: b[:40] + bytes([b[40] ^ 0xFF]) + b[41:], "file checksum"),
        (lambda b: b[:2] + b"\x99" + b[3:], "header checksum"),
        (lambda b: b + b"\x00\x01", "trailing bytes"),
    ],
)
def test_a_damaged_file_is_refused_never_read_in_part(
    damage: Callable[[bytes], bytes], message: str
) -> None:
    with pytest.raises(GpxReadError, match=message) as error:
        read_fit(damage(fit_file(walk(n=10))))
    assert error.value.code is ReadErrorCode.INVALID_FIT


def test_only_activity_files_are_read() -> None:
    with pytest.raises(GpxReadError, match="only activity files"):
        read_fit(fit_file(walk(n=5), file_type=6))  # a course


def test_empty_and_too_large() -> None:
    with pytest.raises(GpxReadError) as error:
        read_fit(b"")
    assert error.value.code is ReadErrorCode.EMPTY_FILE
    with pytest.raises(GpxReadError) as error:
        read_fit(fit_file(walk(n=5)), max_bytes=100)
    assert error.value.code is ReadErrorCode.FILE_TOO_LARGE


def test_a_file_without_positions_has_no_track_points() -> None:
    points = [Point(None, None, 600.0, T0 + k) for k in range(5)]
    doc = read_fit(fit_file(points))
    assert doc.tracks[0].track.point_count == 0
    assert doc.warnings[0].code == "NO_TRACKS"


def test_is_fit_looks_at_the_header_not_the_name() -> None:
    assert is_fit(fit_file(walk(n=3)))
    assert not is_fit(gpx_doc(trk([trkpt(LAT0)])))
    assert not is_fit(b".FIT")


def test_a_fit_walk_analyses_as_its_gpx_twin() -> None:
    """The same points as FIT and as GPX give the same analysis."""
    points = walk(n=200)
    fit_track = read_fit(fit_file(points, compressed=True)).tracks[0].track
    gpx = gpx_doc(
        trk(
            [
                trkpt(float(la), float(lo), ele=float(el), time=_iso(t))
                for la, lo, el, t in zip(
                    fit_track.lat_deg,
                    fit_track.lon_deg,
                    fit_track.ele_raw_m,
                    fit_track.time_utc_s,
                    strict=True,
                )
            ],
            type_="hiking",
        )
    )
    gpx_track = read_gpx(gpx).tracks[0].track
    a, b = analyse(fit_track), analyse(gpx_track)
    assert a.summary == b.summary
    assert a.climbs == b.climbs and a.profile == b.profile


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_the_fit_epoch_is_the_last_day_of_1989() -> None:
    assert datetime(1989, 12, 31, tzinfo=UTC).timestamp() == FIT_EPOCH_S
