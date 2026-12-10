"""Data export (Phase 17.2): every track's values as CSV and its report as
JSON, from the CLI and the API, without coordinates."""

import csv
import io
import json
import math
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.data_export import export_data
from alpha.application.tracks import Workspace, edit_track, import_file, show_track
from alpha.application.trips import add_day, create_trip
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import Condition, Effort, Equipment, TrackKind
from alpha.report import (
    DATA_EXPORT_COLUMNS,
    REPORT_FORMAT_VERSION,
    TRIP_EXPORT_COLUMNS,
    data_export_files,
    data_export_zip,
)
from tests.helpers import DEG_PER_METRE, gpx_doc, trk, trkpt

# Distinctive digits, so a coordinate in an exported file cannot hide among
# other numbers.
LAT, LON = 46.123457, 8.234561
EAST = DEG_PER_METRE / math.cos(math.radians(LAT))
START = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
CREATED = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def points(timed: bool) -> list[tuple[float, float, float, str | None]]:
    """2 km north, 200 m up, a point every 10 m (10 s apart when timed)."""
    out = []
    for i in range(201):
        time = None
        if timed:
            time = (START + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lat = LAT + 10 * i * DEG_PER_METRE
        lon = LON + (i % 3) * EAST  # a little sideways, so lon varies
        out.append((lat, lon, 500.0 + i, time))
    return out


def gpx(name: str, timed: bool) -> bytes:
    pts = [trkpt(la, lo, ele=e, time=t) for la, lo, e, t in points(timed)]
    return gpx_doc(trk(pts, name=name, type_="hiking"))


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    plan = import_file(ws, "plan.gpx", gpx("Plän", False)).tracks[0].id  # 1
    edit_track(ws, plan, kind=TrackKind.PLANNED)
    walk = import_file(ws, "walk.gpx", gpx("Walk", True)).tracks[0].id  # 2
    edit_track(
        ws,
        walk,
        kind=TrackKind.ACTIVITY,
        planned_track_id=plan,
        effort=Effort.NORMAL,
        conditions=[Condition.WET, Condition.COLD],
        equipment=[Equipment.POLES],
    )
    ws.close()
    return tmp_path


def rows(data: bytes) -> list[dict[str, str]]:
    assert data.startswith(b"\xef\xbb\xbf")  # UTF-8 with BOM for spreadsheets
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def test_one_row_per_track_with_notes_and_values(stored: Path) -> None:
    ws = Workspace(stored)
    export = export_data(ws)
    walk = show_track(ws, 2).analysis.summary
    ws.close()
    files = data_export_files(export, CREATED)
    plan, activity = rows(files["tracks.csv"])
    assert list(activity) == list(DATA_EXPORT_COLUMNS)
    assert plan["name"] == "Plän" and plan["kind"] == "planned"
    assert activity["kind"] == "activity" and activity["planned_track_id"] == "1"
    assert activity["effort"] == "normal"
    assert activity["conditions"] == "wet;cold"
    assert activity["equipment"] == "poles"
    assert activity["source_type"] == "trk"
    assert activity["started_at_utc"] == "2026-06-01T08:00:00+00:00"
    assert activity["elevation_series"] == "recorded"
    assert float(activity["distance_m"]) == round(walk.distance_m, 1)
    assert walk.moving_time_s is not None
    assert int(activity["moving_time_s"]) == round(walk.moving_time_s)
    assert float(activity["speed_factor_din"]) > 0
    assert activity["recording_gap_s"] == "0" and activity["warning_count"] != ""
    # Unknown is empty, never 0: a planned route has no times.
    for column in ("elapsed_time_s", "moving_time_s", "speed_factor_din", "effort"):
        assert plan[column] == ""
    assert plan["distance_m"] != ""


def test_reports_and_manifest(stored: Path) -> None:
    ws = Workspace(stored)
    files = data_export_files(export_data(ws), CREATED)
    ws.close()
    assert set(files) == {
        "manifest.json",
        "tracks.csv",
        "trips.csv",
        "reports/track_1.json",
        "reports/track_2.json",
    }
    manifest = json.loads(files["manifest.json"])
    assert manifest["format_version"] == REPORT_FORMAT_VERSION
    assert manifest["created_at_utc"] == "2026-12-09T12:00:00+00:00"
    assert manifest["tracks"] == 2 and manifest["without_values"] == []
    assert manifest["columns"] == list(DATA_EXPORT_COLUMNS)
    report = json.loads(files["reports/track_2.json"])
    assert report["stored"]["id"] == 2


def test_no_coordinates_anywhere(stored: Path) -> None:
    """No exported file contains a coordinate of any point, at any common
    precision, nor a coordinate-like key."""
    ws = Workspace(stored)
    files = data_export_files(export_data(ws), CREATED)
    ws.close()
    text = "\n".join(data.decode("utf-8-sig") for data in files.values())
    for lat, lon, _, _ in points(True):
        for value in (lat, lon):
            for decimals in (4, 5, 6, 7):
                assert f"{value:.{decimals}f}" not in text
    for key in ('"lat', '"lon', "bbox", "<trkpt", "lat_deg", "lon_deg"):
        assert key not in text


def test_a_track_without_the_chosen_dem_keeps_its_row(stored: Path) -> None:
    assert (
        main(
            [
                "--data-dir",
                str(stored),
                "export-data",
                "--out",
                str(stored / "out"),
                "--elevation",
                "dem:cop30",
            ],
            out := io.StringIO(),
        )
        == EXIT_OK
    ), out.getvalue()
    assert "No track has values: no cop30 elevation stored" in out.getvalue()
    plan, activity = rows((stored / "out" / "tracks.csv").read_bytes())
    assert plan["values_missing_reason"] == "no cop30 elevation stored (alpha enrich)"
    assert plan["distance_m"] == "" and activity["kind"] == "activity"
    assert not (stored / "out" / "reports").exists()
    manifest = json.loads((stored / "out" / "manifest.json").read_text("utf-8"))
    assert [x["track_id"] for x in manifest["without_values"]] == [1, 2]


def test_cli_folder_zip_and_no_silent_overwrite(stored: Path) -> None:
    folder, archive = stored / "export", stored / "export.zip"
    args = ["--data-dir", str(stored), "export-data", "--out"]
    assert main([*args, str(folder)], out := io.StringIO()) == EXIT_OK
    assert "2 tracks in tracks.csv, 0 trips in trips.csv, 5 files" in out.getvalue()
    assert (folder / "reports" / "track_2.json").is_file()
    assert main([*args, str(folder)], out := io.StringIO()) == EXIT_BAD_PARAMS
    assert "add --force" in out.getvalue()
    assert main([*args, str(folder), "--force"], io.StringIO()) == EXIT_OK
    assert main([*args, str(archive)], io.StringIO()) == EXIT_OK
    names = zipfile.ZipFile(archive).namelist()
    assert "export/tracks.csv" in names and "export/reports/track_1.json" in names
    assert main([*args, str(archive)], io.StringIO()) == EXIT_BAD_PARAMS
    nested = stored / "exports" / "new" / "hikes.zip"  # parents are created
    assert main([*args, str(nested)], io.StringIO()) == EXIT_OK
    assert zipfile.ZipFile(nested).namelist()


def test_the_zip_is_the_same_for_the_same_data(stored: Path) -> None:
    ws = Workspace(stored)
    export = export_data(ws)
    ws.close()
    first = data_export_zip(data_export_files(export, CREATED), "x")
    assert first == data_export_zip(data_export_files(export, CREATED), "x")


def test_api_download(stored: Path) -> None:
    with TestClient(create_app(stored)) as client:
        response = client.get("/export.zip", params={"elevation": "recorded"})
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        disposition = response.headers["content-disposition"]
        assert disposition.startswith('attachment; filename="alpha_export_')
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        folder = archive.namelist()[0].split("/")[0]
        plan, activity = rows(archive.read(f"{folder}/tracks.csv"))
        assert (plan["track_id"], activity["track_id"]) == ("1", "2")
        bad = client.get("/export.zip", params={"elevation": "nonsense"})
        assert bad.status_code == 422


def test_trip_days_in_trips_csv(stored: Path) -> None:
    ws = Workspace(stored)
    trip = create_trip(ws, "Hüttentour", date(2027, 7, 10))
    add_day(ws, trip.id, planned_track_id=1, start_s=8 * 3600)
    add_day(ws, trip.id, activity_track_id=2)
    files = data_export_files(export_data(ws), CREATED)
    ws.close()
    first, second = rows(files["trips.csv"])
    assert list(first) == list(TRIP_EXPORT_COLUMNS)
    assert first == {
        "trip_id": "1",
        "trip_name": "Hüttentour",
        "first_date": "2027-07-10",
        "day": "1",
        "date": "2027-07-10",
        "start_time": "08:00",
        "planned_track_id": "1",
        "activity_track_id": "",
    }
    assert (second["date"], second["activity_track_id"]) == ("2027-07-11", "2")
    assert json.loads(files["manifest.json"])["trips"] == 1


def test_cli_refuses_a_file_and_a_folder_of_other_files(stored: Path) -> None:
    args = ["--data-dir", str(stored), "export-data", "--force", "--out"]
    (stored / "notes.txt").write_text("mine", encoding="utf-8")
    assert (
        main([*args, str(stored / "notes.txt")], out := io.StringIO())
        == EXIT_BAD_PARAMS
    )
    assert "is a file" in out.getvalue()
    other = stored / "other"
    other.mkdir()
    (other / "mine.txt").write_text("mine", encoding="utf-8")
    assert main([*args, str(other)], out := io.StringIO()) == EXIT_BAD_PARAMS
    assert "other files" in out.getvalue() and (other / "mine.txt").is_file()


def test_force_replaces_the_reports_of_an_earlier_export(stored: Path) -> None:
    folder = stored / "export"
    args = ["--data-dir", str(stored), "export-data", "--out", str(folder)]
    assert main(args, io.StringIO()) == EXIT_OK
    assert (folder / "reports" / "track_1.json").is_file()
    assert (
        main([*args, "--force", "--elevation", "dem:cop30"], io.StringIO()) == EXIT_OK
    )
    assert not list((folder / "reports").glob("*.json"))
