"""Every walk up a climb (Phase 16.3, ADR-040): use case, Progress, CLI, JSON,
API. Hand-made hikes over one shared climb, reached from two sides."""

import io
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.climbs import climbs_of
from alpha.application.progress import progress
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_OK, main
from alpha.domain.climb_performance import CLIMB_CHANCE
from alpha.domain.track import TrackKind
from tests.helpers import DEG_PER_METRE, LAT0, LON0, gpx_doc, trk, trkpt

START = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
EAST = DEG_PER_METRE / math.cos(math.radians(LAT0))
CLIMB_M, GAIN_M = 1000.0, 150.0  # 15 %


def path(side: int, step_m: float) -> list[tuple[float, float, float]]:
    """(x, y, elevation) every ``step_m``: 500 m flat from the west (side -1)
    or the east (+1) to the foot, 1 km north at 15 %, 300 m flat on."""
    s = [i * step_m for i in range(round(1800 / step_m) + 1)]
    out = []
    for d in s:
        if d <= 500:
            out.append((side * (500 - d), 0.0, 500.0))
        elif d <= 1500:
            out.append((0.0, d - 500, 500 + GAIN_M * (d - 500) / CLIMB_M))
        else:
            out.append((0.0, d - 500, 500 + GAIN_M))
    return out


def gpx(name: str, side: int, speed: float | None, day: int, lat0: float) -> bytes:
    """One point every 10 s at ``speed`` m/s; without speed, no times."""
    step = (speed or 1.0) * 10
    points = []
    for i, (x, y, ele) in enumerate(path(side, step)):
        time = None
        if speed is not None:
            at = START + timedelta(days=day, seconds=10 * i)
            time = at.strftime("%Y-%m-%dT%H:%M:%SZ")
        points.append(
            trkpt(lat0 + y * DEG_PER_METRE, LON0 + x * EAST, ele=ele, time=time)
        )
    return gpx_doc(trk(points, name=name, type_="hiking"))


def add(ws: Workspace, name: str, content: bytes, kind: TrackKind) -> int:
    track_id = import_file(ws, f"{name}.gpx", content).tracks[0].id
    edit_track(ws, track_id, kind=kind)
    return track_id


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    activity = TrackKind.ACTIVITY
    add(ws, "west", gpx("west", -1, 1.0, 0, LAT0), activity)  # 1
    add(ws, "east fast", gpx("east", 1, 1.25, 1, LAT0), activity)  # 2
    add(ws, "far away", gpx("far", -1, 1.0, 2, LAT0 + 1.0), activity)  # 3
    add(ws, "plan", gpx("plan", -1, None, 0, LAT0), TrackKind.PLANNED)  # 4
    add(ws, "no times", gpx("untimed", 1, None, 0, LAT0), activity)  # 5
    ws.close()
    return tmp_path


def test_the_same_climb_from_two_sides(stored: Path) -> None:
    ws = Workspace(stored)
    view = climbs_of(ws, 1)
    ws.close()
    (walks,) = view.climbs
    assert walks.climb.elevation_change_m == pytest.approx(GAIN_M, abs=5)
    mine, fast = walks.attempts
    assert (mine.track_id, fast.track_id) == (1, 2)
    assert mine.score == 1.0 and fast.score >= 0.8
    # The climb takes 1000 s at 1 m/s and 800 s at 1.25 m/s (10 s points).
    assert mine.moving_s == pytest.approx(CLIMB_M / 1.0, abs=20)
    assert fast.moving_s == pytest.approx(CLIMB_M / 1.25, abs=20)
    assert mine.rate_m_h == pytest.approx(GAIN_M / 1000 * 3600, rel=0.03)
    assert mine.speed_factor is not None and fast.speed_factor is not None
    assert fast.speed_factor / mine.speed_factor == pytest.approx(1.25, rel=0.03)
    # The far hike is skipped on its position; the untimed one is reported.
    assert view.activities_compared == 3
    assert [(x.track_id, x.reason) for x in view.left_out] == [(5, "no timestamps")]
    assert set(view.records) == {1, 2}


def test_a_plans_climb_and_the_walks_up_it(stored: Path) -> None:
    ws = Workspace(stored)
    view = climbs_of(ws, 4)
    ws.close()
    (walks,) = view.climbs
    assert [a.track_id for a in walks.attempts] == [4, 1, 2]  # the plan, by date
    assert walks.attempts[0].moving_s is None  # a plan has no time


def test_repeated_climbs_on_progress(stored: Path) -> None:
    ws = Workspace(stored)
    view = progress(ws)
    ws.close()
    (climb,) = view.climbs
    assert [a.track_id for a in climb.attempts] == [1, 2]
    # The whole hikes share only the climb and what follows: not one line
    # (#5 is #2's line without times).
    assert [[m.track_id for m in g.members] for g in view.same_line] == [[2, 5]]


def test_cli_json_and_api(stored: Path) -> None:
    out = io.StringIO()
    assert main(["--data-dir", str(stored), "climbs", "1"], out=out) == EXIT_OK
    text = out.getvalue()
    assert "walked up on 1 other occasion" in text
    assert "#2 east (" in text and "min faster (beyond chance)" in text
    assert "left out: #5" in text

    out = io.StringIO()
    argv = ["--data-dir", str(stored), "climbs", "1", "--json"]
    assert main(argv, out=out) == EXIT_OK
    report = json.loads(out.getvalue())
    assert report["format_version"] == "41"
    assert report["provenance"] == "calculated"
    assert report["chance_range"] == list(CLIMB_CHANCE)
    (climb,) = report["climbs"]
    mine, fast = climb["attempts"]
    assert mine["reference"] and mine["vs_reference_s"] is None
    assert fast["vs_reference_s"] < 0 and fast["beyond_chance"] is True
    assert fast["ascent_rate_m_h"] > mine["ascent_rate_m_h"]
    assert f"{LAT0:.4f}" not in out.getvalue()  # no coordinates

    out = io.StringIO()
    assert main(["--data-dir", str(stored), "progress", "--json"], out=out) == 0
    repeated = json.loads(out.getvalue())["repeated_climbs"]
    assert [a["track_id"] for a in repeated[0]["attempts"]] == [1, 2]

    with TestClient(create_app(stored)) as client:
        r = client.get("/tracks/4/climbs")
        assert r.status_code == 200
        body = r.json()
        assert body["kind"] == "planned"
        assert [a["track_id"] for a in body["climbs"][0]["attempts"]] == [4, 1, 2]
        assert body["climbs"][0]["attempts"][1]["vs_reference_s"] is None
        assert client.get("/tracks/99/climbs").status_code == 404
        assert client.get("/progress").json()["repeated_climbs"]
