"""A planned route as GPX with estimated times as waypoints (Phase 14.5)."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.export import export_plan
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_OK, main
from alpha.domain.track import TrackKind
from alpha.gpx.reader import read_gpx
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt

LAT_TEXT = f"{LAT0:.3f}"


def hill() -> bytes:
    """1 km up 100 m, then 1 km down 100 m, due north, without times."""
    points = [
        trkpt(LAT0 + i * 10 * DEG_PER_METRE, ele=500 + (i if i <= 100 else 200 - i))
        for i in range(201)
    ]
    return gpx_doc(trk(points, name="Hill &amp; &lt;plan&gt;"))


def build(base: Path) -> tuple[int, int]:
    ws = Workspace(base)
    p = import_file(ws, "hill.gpx", hill()).tracks[0].id
    edit_track(ws, p, kind=TrackKind.PLANNED)
    other = import_file(
        ws, "other.gpx", gpx_doc(trk([trkpt(LAT0, ele=1), trkpt(LAT0 + 0.01, ele=2)]))
    )
    q = other.tracks[0].id
    edit_track(ws, q, kind=TrackKind.ACTIVITY)
    ws.close()
    return p, q


def test_waypoints_are_the_timeline(tmp_path: Path) -> None:
    p, _ = build(tmp_path)
    ws = Workspace(tmp_path)
    result = export_plan(ws, p)
    ws.close()
    names = [w.name.split(",")[0] for w in result.waypoints]
    assert names == ["Top of climb 1", "Bottom of descent 1", "End"]
    top = result.waypoints[0]
    # The top is about 1 km north of the start, at about 600 m.
    assert (top.lat_deg - LAT0) / DEG_PER_METRE == pytest.approx(1000, abs=60)
    assert top.ele_m == pytest.approx(600, abs=6)
    assert "about" in top.name and "An estimate, not a schedule." in top.description
    # The file reads back: the same points, no times, the waypoints, the name.
    doc = read_gpx(result.gpx)
    (source,) = doc.tracks
    assert source.track.point_count == 201
    assert source.track.name == "Hill & <plan>"
    assert b"<time>" not in result.gpx
    assert result.gpx.count(b"<wpt ") == len(result.waypoints)


def test_only_plans_and_no_silent_fallback(tmp_path: Path) -> None:
    p, q = build(tmp_path)
    with TestClient(create_app(tmp_path)) as client:
        r = client.get(f"/tracks/{p}/export.gpx")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/gpx+xml")
        assert f"alpha_plan_{p}_times.gpx" in r.headers["content-disposition"]
        assert b"Top of climb 1" in r.content
        bad = client.get(f"/tracks/{q}/export.gpx")
        assert bad.status_code == 409 and "not a planned route" in bad.text
        # One plan: no personal speeds, and no fallback to DIN.
        personal = client.get(
            f"/tracks/{p}/export.gpx", params={"assumptions": "personal"}
        )
        assert personal.json()["error"]["code"] == "BASELINE_NOT_FITTED"
        assert client.get("/tracks/99/export.gpx").status_code == 404


def test_cli_writes_the_file_and_prints_no_coordinates(tmp_path: Path) -> None:
    p, _ = build(tmp_path)
    target = tmp_path / "out" / "plan.gpx"
    args = ["--data-dir", str(tmp_path), "export-plan", str(p), "--out", str(target)]
    out = io.StringIO()
    assert main(args, out=out) == EXIT_OK
    text = out.getvalue()
    assert target.is_file() and b"<wpt " in target.read_bytes()
    assert "Top of climb 1" in text and "coordinates" in text
    assert LAT_TEXT not in text and "lat=" not in text
    # An existing file is kept unless --force.
    again = io.StringIO()
    assert main(args, out=again) != EXIT_OK and "--force" in again.getvalue()
    assert main([*args, "--force"], out=io.StringIO()) == EXIT_OK
