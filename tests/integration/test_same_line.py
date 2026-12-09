"""Walks of the same line of a stored activity (Phase 15.3, ADR-034): CLI,
JSON, API."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.same_line import same_line_of
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.helpers import LAT0
from tests.integration.test_baseline import FIXTURES, add

# add(): 1 km due north climbing 50 m at a steady pace, one point every 10 s;
# "fast" walks it 20 % faster.


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    add(ws, "walk", 1.0)  # 1
    add(ws, "fast", 1.2)  # 2
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    edit_track(ws, plan.tracks[0].id, kind=TrackKind.PLANNED)  # 3
    ws.close()
    return tmp_path


def test_a_faster_walk_of_the_same_line(stored: Path) -> None:
    ws = Workspace(stored)
    view = same_line_of(ws, 1)
    plan = same_line_of(ws, 3)
    ws.close()
    assert view.unknown_reason is None and view.activities_compared == 1
    c = view.comparison
    assert c is not None
    ref, fast = c.walks
    assert (ref.track_id, fast.track_id) == (1, 2)
    assert not fast.reversed and fast.score == pytest.approx(1.0)
    assert fast.moving_s == pytest.approx(ref.moving_s / 1.2, rel=0.03)
    for mine, theirs in zip(ref.stretches, fast.stretches, strict=True):
        assert theirs.vs_reference_s is not None
        # Within one 10 s point of 1/1.2 of the time.
        assert theirs.vs_reference_s == pytest.approx(
            mine.moving_s / 1.2 - mine.moving_s, abs=10
        )
    assert plan.comparison is None and plan.unknown_reason is not None
    assert "planned route" in plan.unknown_reason


def test_cli_json_and_api(stored: Path) -> None:
    out = io.StringIO()
    assert main(["--data-dir", str(stored), "same-line", "1"], out=out) == EXIT_OK
    text = out.getvalue()
    assert "Walks of this line" in text and "5 stretches" in text
    assert "same way, 100% shared" in text
    # 200 m stretches: the 20 % faster walk is under a minute ahead on some.
    assert "min faster than this activity" in text or "same time as" in text

    out = io.StringIO()
    argv = ["--data-dir", str(stored), "same-line", "2", "--stretches", "4", "--json"]
    assert main(argv, out=out) == EXIT_OK
    report = json.loads(out.getvalue())
    assert report["format_version"] == "37"
    assert report["provenance"] == "calculated"
    assert report["params"]["stretches"] == 4 and len(report["stretches"]) == 4
    assert [w["track_id"] for w in report["walks"]] == [2, 1]
    assert [w["reference"] for w in report["walks"]] == [True, False]
    assert report["walks"][1]["direction"] == "same"
    assert report["chance_range"] is None  # not measured for 4 stretches
    # The minutes are the difference of the times as shown (whole minutes,
    # half up), so the page's cells add up.
    ref, other = (w["stretches"] for w in report["walks"])
    for mine, theirs in zip(ref, other, strict=True):
        shown = [int(s / 60 + 0.5) for s in (theirs["moving_s"], mine["moving_s"])]
        assert theirs["vs_reference_min"] == shown[0] - shown[1]
    assert len(report["walks"][1]["stretches"]) == 4
    assert f"{LAT0:.4f}" not in out.getvalue()  # no coordinates

    out = io.StringIO()
    assert main(["--data-dir", str(stored), "same-line", "3"], out=out) == EXIT_OK
    assert "No comparison: a planned route has no recorded time" in out.getvalue()

    for bad in ("1", "21"):
        out = io.StringIO()
        argv = ["--data-dir", str(stored), "same-line", "1", "--stretches", bad]
        assert main(argv, out=out) == EXIT_BAD_PARAMS

    with TestClient(create_app(stored)) as client:
        r = client.get("/tracks/1/same-line", params={"stretches": 3})
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["stretches"]) == 3 and len(body["walks"]) == 2
        assert str(LAT0) not in r.text
        r = client.get("/tracks/3/same-line")
        assert r.status_code == 200 and r.json()["walks"] == []
        assert client.get("/tracks/1/same-line?stretches=0").status_code == 422
        assert client.get("/tracks/99/same-line").status_code == 404


def test_an_activity_alone_on_its_line(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    add(ws, "walk", 1.0)
    view = same_line_of(ws, 1)
    ws.close()
    assert view.unknown_reason == "no other activity follows its line"
    assert view.comparison is not None and len(view.comparison.walks) == 1
