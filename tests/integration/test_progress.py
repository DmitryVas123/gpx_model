"""Progress over stored activities (ADR-026): CLI, JSON, API."""

import io
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.progress import progress
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.route_groups import RouteGroupParams
from alpha.domain.track import TrackKind
from tests.helpers import DEG_PER_METRE, LAT0, LON0, gpx_doc, trk, trkpt
from tests.integration.test_baseline import FIXTURES, START, add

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
    # Both walked the same line, the same way (ADR-032).
    (line,) = view.same_line
    assert [(m.track_id, m.same_direction) for m in line.members] == [
        (1, True),
        (2, True),
    ]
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
    assert "Same line, by shape: 1 (each follows the other by at least 80%)" in text

    out = io.StringIO()
    assert main(["--data-dir", str(stored), "progress", "--json"], out=out) == EXIT_OK
    report = json.loads(out.getvalue())
    assert report["format_version"] == "39"
    assert report["fitted"]["status"] == "not enough data"
    assert [a["track_id"] for a in report["activities"]] == [1, 2]
    assert report["months"][0]["month"] == "2026-06"
    (line,) = report["same_line_routes"]
    assert line["provenance"] == "calculated" and line["min_share"] == 1.0
    members = [(a["track_id"], a["direction"], a["route"]) for a in line["activities"]]
    assert members == [(1, "same", 4), (2, "same", 4)]
    assert any("No band" in n for n in report["notes"])
    assert f"{LAT0:.4f}" not in out.getvalue()  # no coordinates

    out = io.StringIO()
    argv = ["--data-dir", str(stored), "progress", "--min-climb-gain-m", "0"]
    assert main(argv, out=out) == EXIT_BAD_PARAMS

    with TestClient(create_app(stored)) as client:
        r = client.get("/progress", params={"min_climb_gain_m": 40})
        assert r.status_code == 200, r.text
        assert r.json()["params"] == {
            "min_climb_gain_m": 40.0,
            "same_line_min_share": 0.8,
            "same_line_max_distance_m": 50.0,
        }
        assert r.json()["repeated_routes"][0]["route"] == 4
        assert client.get("/progress", params={"effort": "nope"}).status_code == 422


def walk(name: str, norths: list[float], east_m: float = 0.0) -> bytes:
    """A walk along a north-south line at 1 m/s, one point every 10 m."""
    east = LON0 + east_m * DEG_PER_METRE / np.cos(np.radians(LAT0))
    points = [
        trkpt(
            LAT0 + n * DEG_PER_METRE,
            east,
            ele=500.0,
            time=(START + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        for i, n in enumerate(norths)
    ]
    return gpx_doc(trk(points, name=name, type_="hiking"))


def test_same_line_without_a_plan_and_the_other_way_round(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    there = [10.0 * i for i in range(201)]  # 2 km north
    for name, norths, east in (
        ("out", there, 0.0),
        ("back", there[::-1], 20.0),  # the same line southwards, 20 m beside it
        ("half", there[:101], 0.0),  # half of it: not the same route
        ("elsewhere", there, 400.0),
    ):
        track_id = import_file(ws, f"{name}.gpx", walk(name, norths, east)).tracks[0].id
        edit_track(ws, track_id, kind=TrackKind.ACTIVITY)
    view = progress(ws)
    assert view.repeated == ()  # nothing is linked to a plan
    (line,) = view.same_line
    assert [(m.track_id, m.same_direction) for m in line.members] == [
        (1, True),
        (2, False),
    ]
    loose = progress(ws, route_group_params=RouteGroupParams(min_share=0.5))
    assert [[m.track_id for m in g.members] for g in loose.same_line] == [[1, 2, 3]]
    ws.close()
