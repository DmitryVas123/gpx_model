"""Importing FIT activity files (Phase 16.4, ADR-041): use case, file store,
backup, CLI, API. Synthetic FIT files; a real one only when it is present."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.backup import create_backup
from alpha.application.tracks import Workspace, import_file, read_source, show_track
from alpha.cli import EXIT_OK, EXIT_READ_ERROR, main
from alpha.domain.track import TrackKind
from alpha.fit.reader import read_fit
from alpha.gpx.reader import GpxReadError, ReadErrorCode
from tests.fit_writer import fit_file
from tests.integration.test_fit_reader import walk
from tests.references import reference


def test_a_fit_file_is_stored_as_fit_and_analysed(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    data = fit_file(walk(n=120), compressed=True)
    outcome = import_file(ws, "morning.fit", data)
    again = import_file(ws, "copy.fit", data)
    (record,) = outcome.tracks
    view = show_track(ws, record.id)
    ws.close()
    assert outcome.created and not again.created  # deduplicated by hash
    assert outcome.source.stored_path.endswith(".fit")
    assert (tmp_path / outcome.source.stored_path).read_bytes() == data
    assert record.gpx_element == "fit" and record.kind is TrackKind.ACTIVITY
    assert record.activity_type == "hiking" and record.has_timestamps
    assert view.analysis.summary.distance_m == pytest.approx(119 * 5.0, rel=0.01)
    # The backup keeps the original FIT file too.
    backup = create_backup(tmp_path)
    assert backup.files_total == 1 and backup.files_copied == 1


def test_a_fit_name_without_a_fit_header_is_a_fit_error() -> None:
    with pytest.raises(GpxReadError) as error:
        read_source(b"<gpx/>", "watch.fit")
    assert error.value.code is ReadErrorCode.INVALID_FIT


def test_cli_imports_fit_files_from_a_folder(tmp_path: Path) -> None:
    folder = tmp_path / "watch"
    folder.mkdir()
    (folder / "a.fit").write_bytes(fit_file(walk(n=30)))
    (folder / "b.FIT").write_bytes(fit_file(walk(n=40), sport=11))
    (folder / "notes.txt").write_text("not a track")
    out = io.StringIO()
    argv = ["--data-dir", str(tmp_path / "data"), "import", str(folder)]
    assert main(argv, out=out) == EXIT_OK
    text = out.getvalue()
    assert "a.fit: imported" in text and "b.FIT: imported" in text

    out = io.StringIO()
    broken = tmp_path / "broken.fit"
    broken.write_bytes(fit_file(walk(n=10))[:-5])
    argv = ["--data-dir", str(tmp_path / "data"), "import", str(broken)]
    assert main(argv, out=out) == EXIT_READ_ERROR
    assert "INVALID_FIT" in out.getvalue() and "truncated" in out.getvalue()

    out = io.StringIO()
    assert main(["inspect", str(folder / "a.fit")], out=out) == EXIT_OK
    assert "FIT (Garmin)" in out.getvalue()


def test_api_upload(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        r = client.post(
            "/files?filename=walk.fit",
            content=fit_file(walk(n=30)),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r.status_code == 201
        (track,) = r.json()["tracks"]
        assert track["gpx_element"] == "fit"
        bad = client.post("/files?filename=bad.fit", content=b"not a fit file")
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_FIT"
        listed = json.dumps(client.get("/tracks").json())
        assert '"gpx_element": "fit"' in listed  # the list shows the FIT track


def test_a_real_fit_file_when_present() -> None:
    """Personal data: skipped unless data/local/references.json maps fit_a."""
    doc = read_fit(reference("fit_a").read_bytes())
    (source,) = doc.tracks
    assert source.track.point_count > 100
    assert source.track.has_timestamps
