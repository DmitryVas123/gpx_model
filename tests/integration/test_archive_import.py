"""Import from Strava- and Garmin-style export archives (Phase 13.2).
The archives are built here; no real export is used."""

import gzip
import io
import zipfile
from pathlib import Path

import pytest

from alpha.application import archive as archive_module
from alpha.application.archive import ArchiveError, import_archive
from alpha.application.tracks import Workspace
from alpha.cli import EXIT_OK, EXIT_READ_ERROR, main
from tests.fit_writer import fit_file
from tests.integration.test_bulk_import import hike
from tests.integration.test_fit_reader import walk


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buffer.getvalue()


def strava_like(path: Path) -> Path:
    path.write_bytes(
        zip_bytes(
            {
                "activities.csv": b"Activity ID,Activity Name,Filename\n",
                "activities/101.gpx": hike("Plain", 2000, 0),
                "activities/102.gpx.gz": gzip.compress(hike("Gzipped", 3000, 86400)),
                "activities/103.fit.gz": gzip.compress(fit_file(walk(n=20))),
                "activities/104.tcx.gz": b"TCX...",
                "activities/105.gpx": b"<gpx broken",
                "media/photo.jpg": b"\xff\xd8",
                "../escape.gpx": hike("Odd name", 1000, 3 * 86400),
            }
        )
    )
    return path


def test_strava_like_archive(tmp_path: Path) -> None:
    ws = Workspace(tmp_path / "data")
    result = import_archive(ws, strava_like(tmp_path / "export.zip"))
    names = sorted(n for n, _ in result.imported)
    # Labels only, no paths; FIT is read since Phase 16.4.
    assert names == ["101.gpx", "102.gpx", "103.fit", "escape.gpx"]
    assert result.new == 4 and result.known == 0
    assert [m for m, _ in result.failed] == ["105.gpx"]
    assert dict(result.unsupported) == {"tcx": 1}
    # Nothing was written outside the data directory.
    assert not (tmp_path / "escape.gpx").exists()
    again = import_archive(ws, tmp_path / "export.zip")
    assert again.new == 0 and again.known == 4
    ws.close()


def test_garmin_like_nested_archives(tmp_path: Path) -> None:
    inner = zip_bytes(
        {"a.gpx": hike("A"), "b.fit": fit_file(walk(n=20)), "c.zip": zip_bytes({})}
    )
    outer = tmp_path / "garmin.zip"
    outer.write_bytes(
        zip_bytes(
            {
                "DI_CONNECT/Uploaded-Files/UploadedFiles_0-_Part1.zip": inner,
                "DI_CONNECT/summary.json": b"{}",
            }
        )
    )
    ws = Workspace(tmp_path / "data")
    result = import_archive(ws, outer)
    ws.close()
    assert [n for n, _ in result.imported] == ["a.gpx", "b.fit"]
    assert dict(result.unsupported) == {}
    assert result.failed == [("c.zip", "nested deeper than one level")]


def test_size_limits_hold_for_compressed_members(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_module, "DEFAULT_MAX_BYTES", 10_000)
    bomb = gzip.compress(b"<gpx>" + b" " * 50_000)  # small packed, large unpacked
    path = tmp_path / "bomb.zip"
    path.write_bytes(zip_bytes({"x.gpx.gz": bomb, "y.gpx": b" " * 20_000}))
    ws = Workspace(tmp_path / "data")
    result = import_archive(ws, path)
    ws.close()
    reasons = dict(result.failed)
    assert set(reasons) == {"x.gpx.gz", "y.gpx"}
    assert "larger than" in reasons["x.gpx.gz"] and result.imported == []


def test_not_an_archive(tmp_path: Path) -> None:
    path = tmp_path / "fake.zip"
    path.write_bytes(b"not a zip")
    ws = Workspace(tmp_path / "data")
    with pytest.raises(ArchiveError, match="not a readable ZIP"):
        import_archive(ws, path)
    ws.close()


def test_cli(tmp_path: Path) -> None:
    export = strava_like(tmp_path / "export.zip")
    out = io.StringIO()
    code = main(["--data-dir", str(tmp_path / "data"), "import", str(export)], out=out)
    text = out.getvalue()
    assert code == EXIT_READ_ERROR  # one broken GPX; the rest is stored
    assert "export.zip: 5 GPX and FIT files: 4 new, 0 already stored, 1 failed" in text
    assert "failed: 105.gpx" in text
    assert "not read: 1 TCX files" in text

    clean = tmp_path / "clean.zip"
    clean.write_bytes(zip_bytes({"a.gpx": hike("Clean A", 2000, 9 * 86400)}))
    out = io.StringIO()
    assert (
        main(["--data-dir", str(tmp_path / "data"), "import", str(clean)], out=out)
        == EXIT_OK
    )
    assert "1 new" in out.getvalue()
