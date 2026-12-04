"""Progress over stored activities (ADR-026): CLI, JSON, API."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.progress import progress
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.helpers import LAT0
from tests.integration.test_baseline import FIXTURES, add

# hike(): 1 km north climbing 50 m. DIN 33466 standard: 1000 m at 4 km/h is
# 900 s, 50 m at 300 m/h is 600 s; moving time = 900 + 600 / 2 = 1200 s.


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    a = add(ws, "a", 1.0)
    b = add(ws, "b", 1.25)
    add(ws, "ride", 1.1, type_="cycling")
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    plan_id = plan.tracks[0].id
    edit_track(ws, plan_id, kind=TrackKind.PLANNED)
    for activity in (a, b):
        edit_track(ws, activity, planned_track_id=plan_id)
    ws.close()
    return tmp_path


def test_points_months_routes_and_left_out(stored: Path) -> None:
    ws = Workspace(stored)
    view = progress(ws)
    ws.close()
    assert [p.track_id for p in view.points] == [1, 2]
    slow, fast = view.points
    # Observed factor = 1200 s / own moving time (about 1000 s and 800 s).
    assert slow.moving_time_s is not None
    assert slow.speed_factor == pytest.approx(1200 / slow.moving_time_s, rel=1e-3)
    assert fast.speed_factor is not None and slow.speed_factor is not None
    assert fast.speed_factor > slow.speed_factor
    assert not slow.in_fit  # two routes: the model is not fitted
    (month,) = view.months
    assert (month.period, month.activities) == ("2026-06", 2)
    (year,) = view.years
    assert (year.period, year.activities) == ("2026", 2)
    assert month.distance_m == pytest.approx(2000, rel=0.01)
    (route,) = view.repeated
    assert route.route == 4 and [p.track_id for p in route.activities] == [1, 2]
    assert [(x.track_id, "cycling" in x.reason) for x in view.left_out] == [(3, True)]
    keys = [b.key for b in view.bests]
    assert keys == [
        "longest",
        "most_ascent",
        "highest",
        "longest_moving",
    ]  # no 100 m climb


def test_cli_json_and_api(stored: Path) -> None:
    out = io.StringIO()
    assert main(["--data-dir", str(stored), "progress"], out=out) == EXIT_OK
    text = out.getvalue()
    assert "Progress: 2 activities" in text and "No fitted band" in text
    assert "Repeated routes: 1" in text and "does not claim a trend" in text

    out = io.StringIO()
    assert main(["--data-dir", str(stored), "progress", "--json"], out=out) == EXIT_OK
    report = json.loads(out.getvalue())
    assert report["format_version"] == "21"
    assert report["fitted"]["status"] == "not enough data"
    assert [a["track_id"] for a in report["activities"]] == [1, 2]
    assert report["months"][0]["month"] == "2026-06"
    assert any("No band" in n for n in report["notes"])
    assert f"{LAT0:.4f}" not in out.getvalue()  # no coordinates

    out = io.StringIO()
    argv = ["--data-dir", str(stored), "progress", "--min-climb-gain-m", "0"]
    assert main(argv, out=out) == EXIT_BAD_PARAMS

    with TestClient(create_app(stored)) as client:
        r = client.get("/progress", params={"min_climb_gain_m": 40})
        assert r.status_code == 200, r.text
        assert r.json()["params"] == {"min_climb_gain_m": 40.0}
        assert r.json()["repeated_routes"][0]["route"] == 4
        assert client.get("/progress", params={"effort": "nope"}).status_code == 422
