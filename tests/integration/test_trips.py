"""Trips of several days (Phase 17.3, ADR-042): storage, order of days,
estimates with the same assumptions, totals, dates and daylight, CLI, API."""

import io
import json
import math
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.baseline import BaselineNotFittedError
from alpha.application.scenarios import estimate_duration
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    delete_source_of_track,
    edit_track,
    import_file,
)
from alpha.application.trips import (
    TripDayNotFoundError,
    TripNotFoundError,
    add_day,
    create_trip,
    delete_trip,
    edit_day,
    edit_trip,
    get_trip,
    list_trips,
    move_day,
    remove_day,
    trip_view,
)
from alpha.cli import EXIT_INVALID, EXIT_NOT_FOUND, EXIT_OK, main
from alpha.domain.scenarios import DEFAULT_SPEED_MULTIPLIERS, DIN_33466_STANDARD
from alpha.domain.track import TrackKind
from alpha.persistence import Database
from alpha.report import REPORT_FORMAT_VERSION, trip_report
from tests.helpers import DEG_PER_METRE, LAT0, LON0, gpx_doc, trk, trkpt

START = datetime(2026, 7, 10, 8, 0, tzinfo=UTC)


def gpx(name: str, length_m: float, gain_m: float, timed: bool, lat0: float) -> bytes:
    """Straight north, a point every 10 m, climbing evenly; 1 m/s when timed."""
    n = round(length_m / 10)
    points = []
    for i in range(n + 1):
        time = None
        if timed:
            time = (START + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lat = lat0 + 10 * i * DEG_PER_METRE
        points.append(trkpt(lat, LON0, ele=1000 + gain_m * i / n, time=time))
    return gpx_doc(trk(points, name=name, type_="hiking"))


def add(ws: Workspace, name: str, content: bytes, kind: TrackKind) -> int:
    track_id = import_file(ws, f"{name}.gpx", content).tracks[0].id
    edit_track(ws, track_id, kind=kind)
    return track_id


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    planned, activity = TrackKind.PLANNED, TrackKind.ACTIVITY
    p1 = add(ws, "day one", gpx("day one", 6000, 600, False, LAT0), planned)  # 1
    p2 = add(ws, "day two", gpx("day two", 4000, 200, False, LAT0 + 0.1), planned)
    a1 = add(ws, "walk one", gpx("walk one", 6000, 600, True, LAT0), activity)  # 3
    edit_track(ws, a1, planned_track_id=p1)
    add(ws, "walk two", gpx("walk two", 3000, 100, True, LAT0 + 0.2), activity)  # 4
    assert (p1, p2) == (1, 2)
    ws.close()
    return tmp_path


def ws_of(base: Path) -> Workspace:
    return Workspace(base)


def test_days_in_order_insert_move_remove(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "  Hut   tour ", date(2026, 7, 10))
    assert trip.name == "Hut tour" and trip.days == ()
    add_day(ws, trip.id, planned_track_id=1, activity_track_id=3, start_s=8 * 3600)
    add_day(ws, trip.id, planned_track_id=2)
    add_day(ws, trip.id, activity_track_id=4, position=1)  # before the others
    days = get_trip(ws, trip.id).days
    assert [(d.position, d.planned_track_id, d.activity_track_id) for d in days] == [
        (1, None, 4),
        (2, 1, 3),
        (3, 2, None),
    ]
    move_day(ws, trip.id, 1, 3)
    assert [d.activity_track_id for d in get_trip(ws, trip.id).days] == [3, None, 4]
    remove_day(ws, trip.id, 2)
    days = get_trip(ws, trip.id).days
    assert [(d.position, d.planned_track_id) for d in days] == [(1, 1), (2, None)]
    edit_day(ws, trip.id, 1, clear_start=True, clear_activity=True)
    day = get_trip(ws, trip.id).days[0]
    assert (day.start_s, day.activity_track_id, day.planned_track_id) == (None, None, 1)
    renamed = edit_trip(ws, trip.id, name="Tour", clear_first_date=True)
    assert (renamed.name, renamed.first_date) == ("Tour", None)
    assert [t.id for t in list_trips(ws)] == [trip.id]
    ws.close()


def test_refused_edits(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T")
    with pytest.raises(InvalidEditError, match="needs a name"):
        create_trip(ws, "   ")
    with pytest.raises(InvalidEditError, match="planned route, an activity, or both"):
        add_day(ws, trip.id)
    with pytest.raises(InvalidEditError, match="track 3 is activity, not planned"):
        add_day(ws, trip.id, planned_track_id=3)
    with pytest.raises(InvalidEditError, match="track 1 is planned, not activity"):
        add_day(ws, trip.id, activity_track_id=1)
    with pytest.raises(InvalidEditError, match="within one day"):
        add_day(ws, trip.id, planned_track_id=1, start_s=24 * 3600)
    add_day(ws, trip.id, planned_track_id=1)
    with pytest.raises(InvalidEditError, match="remove the day instead"):
        edit_day(ws, trip.id, 1, clear_plan=True)
    with pytest.raises(InvalidEditError, match="move to 1 to 1"):
        move_day(ws, trip.id, 1, 2)
    with pytest.raises(TripDayNotFoundError):
        remove_day(ws, trip.id, 5)
    with pytest.raises(TripNotFoundError):
        trip_view(ws, 99)
    ws.close()


def test_deleting_a_track_empties_its_slot_and_a_trip_keeps_tracks(
    stored: Path,
) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T")
    add_day(ws, trip.id, planned_track_id=2, activity_track_id=4)
    delete_source_of_track(ws, 4, confirm=True)
    (day,) = get_trip(ws, trip.id).days
    assert (day.planned_track_id, day.activity_track_id) == (2, None)
    delete_trip(ws, trip.id)
    assert list_trips(ws) == []
    view = estimate_duration(ws, 2, DIN_33466_STANDARD)  # the track is still there
    assert view.record.id == 2
    ws.close()


def test_each_day_estimated_alone_with_the_same_assumptions(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T", date(2026, 7, 10))
    add_day(ws, trip.id, planned_track_id=1, activity_track_id=3, start_s=8 * 3600)
    add_day(ws, trip.id, planned_track_id=2)
    add_day(ws, trip.id, activity_track_id=4)
    view = trip_view(ws, trip.id)
    alone = [
        estimate_duration(ws, i, DIN_33466_STANDARD, DEFAULT_SPEED_MULTIPLIERS)
        for i in (1, 2)
    ]
    ws.close()
    one, two, three = view.days
    for day, single in zip((one, two), alone, strict=True):
        assert day.estimate is not None
        assert day.estimate.result.scenarios == single.result.scenarios
    assert [d.date for d in view.days] == [
        date(2026, 7, 10),
        date(2026, 7, 11),
        date(2026, 7, 12),
    ]
    assert one.daylight is not None and one.daylight.day == date(2026, 7, 10)
    assert three.daylight is None  # no plan on that day
    assert one.follows_plan and not three.follows_plan
    assert one.recorded is not None and one.recorded.moving_time_s is not None
    baseline = {s.label: s for s in alone[0].result.scenarios}["baseline"]
    assert one.recorded_minus_estimate_s == pytest.approx(
        one.recorded.moving_time_s - baseline.breakdown.moving_s
    )

    t = view.totals
    assert t.estimated_days == 2 and t.recorded_days == 2
    assert t.distance_m.value == pytest.approx(
        math.fsum(a.result.inputs.distance_m for a in alone)
    )
    assert t.distance_m.days == 2
    for label in ("faster", "baseline", "slower"):
        assert t.moving_s[label] == pytest.approx(
            math.fsum(
                s.breakdown.moving_s
                for a in alone
                for s in a.result.scenarios
                if s.label == label
            )
        )
    assert t.moving_s["faster"] < t.moving_s["baseline"] < t.moving_s["slower"]

    report = trip_report(view)
    assert report["format_version"] == REPORT_FORMAT_VERSION
    first = report["days"][0]
    duration = first["estimate"]["duration_s"]["baseline"]
    assert first["start_time"] == "08:00"
    assert first["estimate"]["end_clock_s"]["baseline"] == 8 * 3600 + duration
    assert first["estimate"]["end_light"]["baseline"] == "day"
    assert report["totals"]["recorded"]["moving_time_s"]["days"] == 2
    assert report["personal"] is None and report["assumptions"]["source"] == "preset"
    text = json.dumps(report)
    assert f"{LAT0:.4f}" not in text and f"{LON0:.4f}" not in text


def test_without_a_first_date_no_dates_and_no_daylight(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T")
    add_day(ws, trip.id, planned_track_id=1)
    view = trip_view(ws, trip.id)
    ws.close()
    assert view.days[0].date is None and view.days[0].daylight is None


def test_personal_speeds_never_fall_back(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T")
    add_day(ws, trip.id, planned_track_id=1)
    with pytest.raises(BaselineNotFittedError):
        trip_view(ws, trip.id, personal=True)
    ws.close()
    code, out = run(stored, "trip", "show", str(trip.id), "--personal")
    assert code == EXIT_INVALID and "error:" in out


def test_a_missing_dem_is_named_per_day(stored: Path) -> None:
    ws = ws_of(stored)
    trip = create_trip(ws, "T")
    add_day(ws, trip.id, planned_track_id=1, activity_track_id=3)
    from alpha.domain.analysis import AnalysisParams

    view = trip_view(ws, trip.id, AnalysisParams(elevation="dem:cop30"))
    ws.close()
    (day,) = view.days
    assert day.estimate is None and "cop30" in (day.estimate_problem or "")
    assert day.recorded is None and "cop30" in (day.recorded_problem or "")
    assert view.totals.estimated_days == 0 and view.totals.distance_m.value is None


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli(stored: Path) -> None:
    code, out = run(stored, "trip", "create", "Hut tour", "--first-date", "2026-07-10")
    assert code == EXIT_OK and "#1 Hut tour (0 days, from 2026-07-10)" in out
    run(
        stored, "trip", "add", "1", "--plan", "1", "--activity", "3", "--start", "08:00"
    )
    code, out = run(stored, "trip", "add", "1", "--plan", "2")
    assert "day 2: plan #2" in out
    code, out = run(stored, "trip", "show", "1")
    assert code == EXIT_OK
    assert "Day 1, 2026-07-10, start 08:00" in out
    assert "Planned, 2 of 2 days" in out and "Recorded, 1 of 2 days" in out
    assert "tiredness or recovery" in out
    code, out = run(stored, "trip", "show", "1", "--json")
    assert json.loads(out)["totals"]["estimated"]["days"] == 2
    code, out = run(stored, "trip", "move", "1", "2", "--to", "1")
    assert "day 1: plan #2" in out
    code, out = run(stored, "trip", "add", "1", "--plan", "3")
    assert code == EXIT_INVALID and "not planned" in out
    code, out = run(stored, "trip", "show", "7")
    assert code == EXIT_NOT_FOUND and "no trip with id 7" in out
    code, out = run(stored, "trip", "remove", "1", "9")
    assert code == EXIT_NOT_FOUND
    code, out = run(stored, "trip", "delete", "1")
    assert code == EXIT_OK and "Add --yes" in out
    code, out = run(stored, "trip", "delete", "1", "--yes")
    assert "its tracks stay" in out
    code, out = run(stored, "trip", "list")
    assert "No trips yet" in out


def test_api(stored: Path) -> None:
    with TestClient(create_app(stored)) as client:
        r = client.post("/trips", json={"name": "Hut tour", "first_date": "2026-07-10"})
        assert r.status_code == 201, r.text
        trip_id = r.json()["id"]
        r = client.post(
            f"/trips/{trip_id}/days",
            json={"planned_track_id": 1, "activity_track_id": 3, "start_time": "08:00"},
        )
        assert r.status_code == 201 and r.json()["days"] == 1
        client.post(f"/trips/{trip_id}/days", json={"planned_track_id": 2})
        r = client.get(f"/trips/{trip_id}")
        assert r.status_code == 200, r.text
        body = r.json()
        assert [d["date"] for d in body["days"]] == ["2026-07-10", "2026-07-11"]
        assert body["days"][0]["daylight"]["date"] == "2026-07-10"
        r = client.post(f"/trips/{trip_id}/days/2/move", params={"to": 1})
        assert [d["planned_track_id"] for d in r.json()["day_tracks"]] == [2, 1]
        r = client.patch(f"/trips/{trip_id}/days/1", json={"start_time": "07:30"})
        assert r.status_code == 200
        r = client.patch(f"/trips/{trip_id}", json={"name": "Tour"})
        assert r.json()["name"] == "Tour"
        assert client.get("/trips").json()["trips"][0]["days"] == 2
        # Errors: wrong kind, bad time, unknown trip or day, no fitted speeds.
        r = client.post(f"/trips/{trip_id}/days", json={"planned_track_id": 3})
        assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_EDIT"
        r = client.post(
            f"/trips/{trip_id}/days",
            json={"planned_track_id": 1, "start_time": "25:00"},
        )
        assert r.status_code == 422
        assert client.get("/trips/99").json()["error"]["code"] == "TRIP_NOT_FOUND"
        r = client.delete(f"/trips/{trip_id}/days/9")
        assert r.json()["error"]["code"] == "TRIP_DAY_NOT_FOUND"
        r = client.get(f"/trips/{trip_id}", params={"assumptions": "personal"})
        assert r.json()["error"]["code"] == "BASELINE_NOT_FITTED"
        r = client.get(f"/trips/{trip_id}", params={"assumptions": "mine"})
        assert r.status_code == 422
        r = client.delete(f"/trips/{trip_id}")
        assert r.json() == {"trip_id": trip_id, "deleted": True}
        assert client.get("/trips").json()["trips"] == []


def test_a_schema_7_database_gains_trips(stored: Path) -> None:
    path = stored / "alpha.db"
    db = sqlite3.connect(path)
    db.execute("drop table trip_days")
    db.execute("drop table trips")
    db.execute("update meta set value = '7'")
    db.commit()
    db.close()
    Database(path).close()
    ws = ws_of(stored)
    trip = create_trip(ws, "after the upgrade")
    add_day(ws, trip.id, planned_track_id=1)
    assert len(get_trip(ws, trip.id).days) == 1
    assert ws.db.path.parent == stored
    ws.close()
