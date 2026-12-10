"""Pacing of a stored activity (Phase 15.2, ADR-033): CLI, JSON, API."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.pacing import pacing_of
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.helpers import LAT0
from tests.integration.test_baseline import FIXTURES, add

# add(): 1 km due north climbing 50 m at a steady pace, one point every 10 s.


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    add(ws, "walk", 1.0)
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    edit_track(ws, plan.tracks[0].id, kind=TrackKind.PLANNED)
    ws.close()
    return tmp_path


def test_view_of_an_activity_and_a_plan(stored: Path) -> None:
    ws = Workspace(stored)
    walk = pacing_of(ws, 1)
    plan = pacing_of(ws, 2)
    ws.close()
    assert walk.pacing is not None and walk.unknown_reason is None
    s = walk.analysis.summary
    assert s.moving_time_s is not None
    assert walk.pacing.moving_s == pytest.approx(s.moving_time_s, abs=10)
    assert [round(x.distance_m) for x in walk.pacing.parts] == [350, 300, 350]
    # A steady pace on a uniform climb: every part has the same factor.
    factors = [x.speed_factor for x in walk.pacing.parts]
    assert all(f is not None for f in factors)
    assert walk.pacing.last_to_first == pytest.approx(1.0, abs=0.05)
    assert plan.pacing is None and plan.unknown_reason is not None
    assert "planned route" in plan.unknown_reason


def test_cli_json_and_api(stored: Path) -> None:
    out = io.StringIO()
    assert main(["--data-dir", str(stored), "pacing", "1"], out=out) == EXIT_OK
    text = out.getvalue()
    assert "By gradient" in text and "Along the way (3 parts" in text
    assert "Last part against the first" in text

    out = io.StringIO()
    argv = ["--data-dir", str(stored), "pacing", "1", "--parts", "4", "--json"]
    assert main(argv, out=out) == EXIT_OK
    report = json.loads(out.getvalue())
    assert report["format_version"] == "42"
    assert report["provenance"] == "calculated"
    assert report["elevation_series"]["source"] == "recorded"
    assert report["params"] == {"parts": 4} and len(report["parts"]) == 4
    assert report["bands"][-1]["band"] == "unknown"
    assert f"{LAT0:.4f}" not in out.getvalue()  # no coordinates

    out = io.StringIO()
    assert main(["--data-dir", str(stored), "pacing", "2"], out=out) == EXIT_OK
    assert "Pacing unknown: a planned route has no recorded time" in out.getvalue()

    for bad in ("1", "11"):
        out = io.StringIO()
        argv = ["--data-dir", str(stored), "pacing", "1", "--parts", bad]
        assert main(argv, out=out) == EXIT_BAD_PARAMS

    with TestClient(create_app(stored)) as client:
        r = client.get("/tracks/1/pacing", params={"parts": 5})
        assert r.status_code == 200, r.text
        assert len(r.json()["parts"]) == 5
        r = client.get("/tracks/2/pacing")
        assert r.status_code == 200 and r.json()["parts"] == []
        assert client.get("/tracks/1/pacing", params={"parts": 1}).status_code == 422
        assert client.get("/tracks/99/pacing").status_code == 404
