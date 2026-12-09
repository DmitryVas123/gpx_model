"""Folders and likely duplicates on import (Phase 13.1)."""

import io
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.tracks import Workspace, import_file
from alpha.cli import EXIT_OK, EXIT_READ_ERROR, main
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt
from tests.integration.test_baseline import START

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def hike(name: str, metres: float = 2000, start_shift_s: float = 0) -> bytes:
    """A straight walk north, one point every 10 s at 1 m/s."""
    n = round(metres / 10)
    return gpx_doc(
        trk(
            [
                trkpt(
                    LAT0 + i * 10 * DEG_PER_METRE,
                    ele=500 + i,
                    time=(START + timedelta(seconds=start_shift_s + 10 * i)).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                )
                for i in range(n + 1)
            ],
            name=name,
            type_="hiking",
        )
    )


def test_the_same_hike_exported_twice_is_flagged(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    first = import_file(ws, "watch.gpx", hike("From the watch"))
    assert first.likely_duplicates == ()
    # Other bytes (name, 30 s later start, 1 % longer): a new file, same hike.
    second = import_file(ws, "app.gpx", hike("From the app", 2020, 30))
    assert second.created
    (d,) = second.likely_duplicates
    assert (d.track_id, d.of_track_id) == (second.tracks[0].id, first.tracks[0].id)
    assert d.start_difference_s == 30 and 0.005 < d.length_difference < 0.015

    # Not duplicates: another day, or clearly another length.
    later = import_file(ws, "later.gpx", hike("Later", 2000, 600))
    longer = import_file(ws, "longer.gpx", hike("Longer", 2400, 10))
    assert later.likely_duplicates == ()
    assert [x.of_track_id for x in longer.likely_duplicates] == []
    # A plan has no start time: never a duplicate.
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    assert plan.likely_duplicates == ()
    # Importing identical bytes again is "already imported", not a duplicate.
    again = import_file(ws, "watch.gpx", hike("From the watch"))
    assert not again.created and again.likely_duplicates == ()
    ws.close()


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli_imports_folders_with_one_summary(tmp_path: Path) -> None:
    folder = tmp_path / "export"
    (folder / "2026").mkdir(parents=True)
    (folder / "a.gpx").write_bytes(hike("A"))
    (folder / "2026" / "b.GPX").write_bytes(hike("B", 2010, 20))  # duplicate of A
    (folder / "2026" / "c.gpx").write_bytes(hike("C", 3000, 7200))
    (folder / "notes.txt").write_text("not a track", encoding="utf-8")
    (folder / "broken.gpx").write_bytes(b"<gpx")
    data = tmp_path / "data"

    code, text = run(data, "import", str(folder))
    assert code == EXIT_READ_ERROR  # one file failed; the others are stored
    assert "4 files: 3 new, 0 already stored, 1 failed" in text
    assert "likely duplicate: #3 starts 0 min from #1" in text  # 2026/b first
    assert "notes.txt" not in text

    code, text = run(data, "import", str(folder / "a.gpx"), str(folder / "2026"))
    assert code == EXIT_OK
    assert "3 files: 0 new, 3 already stored, 0 failed" in text

    empty = tmp_path / "empty"
    empty.mkdir()
    code, text = run(data, "import", str(empty))
    assert code == EXIT_READ_ERROR and "No GPX or FIT files found" in text


def test_api_reports_likely_duplicates(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        first = client.post("/files?filename=a.gpx", content=hike("A"))
        assert first.status_code == 201 and first.json()["likely_duplicates"] == []
        second = client.post("/files?filename=b.gpx", content=hike("B", 2000, 45))
        assert second.status_code == 201
        (d,) = second.json()["likely_duplicates"]
        assert d["of_track_id"] == first.json()["tracks"][0]["id"]
        assert d["start_difference_s"] == 45


def test_a_duplicate_of_an_edited_track_is_still_found(tmp_path: Path) -> None:
    from alpha.application.tracks import edit_track
    from alpha.domain.track import TrackKind

    ws = Workspace(tmp_path)
    first = import_file(ws, "watch.gpx", hike("From the watch")).tracks[0].id
    edit_track(ws, first, kind=TrackKind.ACTIVITY)  # drops its cached analysis
    second = import_file(ws, "app.gpx", hike("From the app", 2000, 20))
    assert [d.of_track_id for d in second.likely_duplicates] == [first]
    ws.close()
