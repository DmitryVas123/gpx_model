"""A planned route with its way back (Phase 15, ADR-035)."""

import io
import sqlite3
from datetime import UTC
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.export import export_plan
from alpha.application.scenarios import estimate_duration
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    delete_source_of_track,
    edit_track,
    import_file,
    show_track,
)
from alpha.cli import EXIT_OK, main
from alpha.domain.scenarios import din_assumptions
from alpha.domain.track import ReturnWay, TrackKind
from alpha.persistence import Database
from alpha.persistence.schema import SCHEMA_VERSION
from tests.helpers import DEG_PER_METRE, LAT0, LON0, gpx_doc, trk, trkpt

LAT_TEXT = f"{LAT0:.3f}"
EAST = 50 * DEG_PER_METRE  # the way down runs 50 m east of the way up


def up() -> bytes:
    """2 km due north, climbing 200 m (one way)."""
    pts = [trkpt(LAT0 + i * 10 * DEG_PER_METRE, ele=500 + i) for i in range(201)]
    return gpx_doc(trk(pts, name="Up"))


def down(drawn_upwards: bool) -> bytes:
    """A way down near the way up, drawn from the top (or from the bottom)."""
    order = range(201) if drawn_upwards else range(200, -1, -1)
    pts = [
        trkpt(LAT0 + i * 10 * DEG_PER_METRE, lon=LON0 + EAST, ele=500 + i)
        for i in order
    ]
    return gpx_doc(trk(pts, name="Down"))


def plan(ws: Workspace, name: str, data: bytes) -> int:
    track_id = import_file(ws, name, data).tracks[0].id
    edit_track(ws, track_id, kind=TrackKind.PLANNED)
    return track_id


def test_same_way_back_covers_the_whole_hike(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    one = show_track(ws, p)
    assert one.route is not None and one.route.return_way is None
    assert one.route.end_to_start_m == pytest.approx(2000, rel=0.01)
    one_way_s = estimate_duration(ws, p, din_assumptions()).result

    record = edit_track(ws, p, return_way=ReturnWay.SAME)
    assert record.return_way is ReturnWay.SAME and record.return_track_id is None
    both = show_track(ws, p)
    s, s1 = both.analysis.summary, one.analysis.summary
    assert s.distance_m == pytest.approx(2 * s1.distance_m, rel=1e-6)
    assert s.descent_m == pytest.approx(s1.ascent_m, abs=1)
    r = both.route
    assert r is not None and r.return_way is ReturnWay.SAME
    assert r.turnaround_distance_m == pytest.approx(s1.distance_m, rel=1e-6)
    assert [leg.reversed for leg in r.legs] == [False, True]
    assert r.legs[1].summary.descent_m == pytest.approx(s1.ascent_m, abs=1)

    result = estimate_duration(ws, p, din_assumptions()).result
    kinds = [pt.kind for pt in result.timeline]
    assert kinds[0] == "start" and "turnaround" in kinds and kinds[-1] == "back"
    assert (
        result.scenarios[1].breakdown.moving_s
        > one_way_s.scenarios[1].breakdown.moving_s
    )

    # Switched off: the one-way values again (the cache was cleared).
    edit_track(ws, p, clear_return=True)
    again = show_track(ws, p).analysis.summary
    assert again.distance_m == pytest.approx(s1.distance_m)
    ws.close()


@pytest.mark.parametrize("drawn_upwards", [False, True])
def test_another_plan_as_the_way_back(tmp_path: Path, drawn_upwards: bool) -> None:
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    q = plan(ws, "down.gpx", down(drawn_upwards))
    edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=q)
    view = show_track(ws, p)
    r = view.route
    assert r is not None and r.return_track_id == q
    assert r.back_reversed is drawn_upwards
    assert r.gap_m is not None and 20 < r.gap_m < 50  # not counted
    assert r.legs[1].track_id == q and r.legs[1].reversed is drawn_upwards
    s = view.analysis.summary
    assert s.distance_m == pytest.approx(
        sum(leg.summary.distance_m for leg in r.legs), rel=1e-3
    )
    assert s.descent_m == pytest.approx(200, abs=2)
    # Plan q itself is unchanged.
    assert show_track(ws, q).analysis.summary.distance_m < s.distance_m / 1.9
    ws.close()


def test_way_back_is_checked(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    q = plan(ws, "down.gpx", down(False))
    far = (
        import_file(
            ws,
            "far.gpx",
            gpx_doc(trk([trkpt(LAT0 + 1, ele=1), trkpt(LAT0 + 1.01, ele=2)])),
        )
        .tracks[0]
        .id
    )
    edit_track(ws, far, kind=TrackKind.PLANNED)
    act = import_file(ws, "act.gpx", down(True)).tracks[0].id  # other bytes
    edit_track(ws, act, kind=TrackKind.ACTIVITY)

    with pytest.raises(InvalidEditError, match="planned routes"):
        edit_track(ws, act, return_way=ReturnWay.SAME)
    with pytest.raises(InvalidEditError, match="not 'planned'"):
        edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=act)
    with pytest.raises(InvalidEditError, match="more than 1000 m"):
        edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=far)
    with pytest.raises(InvalidEditError, match="'same'"):
        edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=p)
    with pytest.raises(InvalidEditError, match="track id"):
        edit_track(ws, p, return_way=ReturnWay.PLAN)
    with pytest.raises(InvalidEditError, match="at once"):
        edit_track(ws, p, return_way=ReturnWay.SAME, clear_return=True)

    # The way back goes when its plan stops being one, or is deleted.
    edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=q)
    long = show_track(ws, p).analysis.summary.distance_m
    edit_track(ws, q, kind=TrackKind.ACTIVITY)
    record = show_track(ws, p)
    assert record.record.return_way is None
    assert record.analysis.summary.distance_m < long / 1.9
    edit_track(ws, q, kind=TrackKind.PLANNED)
    edit_track(ws, p, return_way=ReturnWay.PLAN, return_track_id=q)
    assert show_track(ws, p).analysis.summary.distance_m == pytest.approx(long)
    delete_source_of_track(ws, q, confirm=True)
    after = show_track(ws, p)
    assert after.record.return_way is None
    assert after.analysis.summary.distance_m < long / 1.9
    # A plan that becomes an activity loses its own way back.
    edit_track(ws, p, return_way=ReturnWay.SAME)
    assert edit_track(ws, p, kind=TrackKind.ACTIVITY).return_way is None
    ws.close()


def test_api_cli_and_export(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    q = plan(ws, "down.gpx", down(False))
    ws.close()
    with TestClient(create_app(tmp_path)) as client:
        body = client.get(f"/tracks/{p}").json()
        assert body["route"]["return_way"] is None
        assert body["route"]["end_to_start_m"] == pytest.approx(2000, rel=0.01)
        edited = client.patch(f"/tracks/{p}", json={"return_way": "same"})
        assert edited.status_code == 200 and edited.json()["return_way"] == "same"
        body = client.get(f"/tracks/{p}").json()
        assert len(body["route"]["legs"]) == 2
        assert body["route"]["end_to_start_m"] == 0
        kinds = [
            pt["kind"]
            for pt in client.get(f"/tracks/{p}/scenarios").json()["timeline"]["points"]
        ]
        assert "turnaround" in kinds and kinds[-1] == "back"
        gpx = client.get(f"/tracks/{p}/export.gpx").content
        assert b"Turnaround, about" in gpx and b"Back at the start, about" in gpx
        bad = client.patch(f"/tracks/{q}", json={"return_way": "plan"})
        assert bad.status_code == 409
        assert client.get(f"/tracks/{q}").json()["route"]["legs"] == []
        # Geometry follows the profile: out and back.
        geometry = client.get(f"/tracks/{p}/geometry").json()
        ends = [part["distance_m"][-1] for part in geometry["parts"]]
        assert max(ends) == pytest.approx(
            body["summary"]["distance_m"]["value"], rel=0.01
        )

    def cli(*argv: str) -> tuple[int, str]:
        out = io.StringIO()
        return main(["--data-dir", str(tmp_path), *argv], out=out), out.getvalue()

    code, text = cli("edit", str(p), "--return", str(q))
    assert code == EXIT_OK and f"way back: planned route #{q}" in text
    code, text = cli("show", str(p))
    assert code == EXIT_OK and "There and back" in text and "gap between" in text
    assert LAT_TEXT not in text
    code, text = cli("edit", str(p), "--return", "uphill")
    assert code != EXIT_OK and "--return takes" in text
    code, text = cli("edit", str(p), str(q), "--return", "same")
    assert code != EXIT_OK and "one track at a time" in text
    code, text = cli("edit", str(p), "--return", "none")
    assert code == EXIT_OK
    code, text = cli("show", str(p))
    assert "One way" in text and f"alpha edit {p} --return same" in text

    ws = Workspace(tmp_path)
    edit_track(ws, p, return_way=ReturnWay.SAME)
    names = [w.name.split(",")[0] for w in export_plan(ws, p).waypoints]
    ws.close()
    assert "Turnaround" in names and names[-1] == "Back at the start"


def test_version_6_database_gains_the_way_back_table(tmp_path: Path) -> None:
    path = tmp_path / "alpha.db"
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    ws.close()
    connection = sqlite3.connect(path)
    connection.execute("drop table plan_returns")
    connection.execute("update meta set value = '6'")
    connection.commit()
    connection.close()

    Database(path).close()  # upgrades in place, after a backup
    connection = sqlite3.connect(path)
    version = connection.execute("select value from meta").fetchone()[0]
    tables = {r[0] for r in connection.execute("select name from sqlite_master")}
    connection.close()
    assert version == str(SCHEMA_VERSION) and "plan_returns" in tables
    assert any((tmp_path / "backups").iterdir())
    ws = Workspace(tmp_path)
    assert edit_track(ws, p, return_way=ReturnWay.SAME).return_way is ReturnWay.SAME
    ws.close()


def test_start_time_gives_clock_times(tmp_path: Path) -> None:
    """Phase 15.8: a start time adds clock times to the timeline, the CLI,
    and the exported waypoints; breaks are spread along."""
    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    edit_track(ws, p, return_way=ReturnWay.SAME)
    ws.close()
    with TestClient(create_app(tmp_path)) as client:
        plain = client.get(f"/tracks/{p}/scenarios").json()["timeline"]
        assert plain["start_time"] is None and plain["points"][0]["clock_s"] is None
        r = client.get(
            f"/tracks/{p}/scenarios", params={"start": "10:00", "break_min": 30}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        timeline = body["timeline"]
        assert timeline["start_time"] == "10:00" and timeline["clock_note"]
        assert timeline["points"][0]["clock_s"]["baseline"] == 36_000
        base = next(s for s in body["scenarios"] if s["label"] == "baseline")
        end = timeline["points"][-1]["clock_s"]["baseline"]
        assert end == pytest.approx(36_000 + base["estimated_duration_s"], abs=60)
        bad = client.get(f"/tracks/{p}/scenarios", params={"start": "25:00"})
        assert bad.status_code == 422 and "HH:MM" in bad.text
        gpx = client.get(
            f"/tracks/{p}/export.gpx", params={"start": "10:00", "break_min": 30}
        ).content
        assert b"Back at the start, about 1" in gpx and b"for a start at 10:00" in gpx

    out = io.StringIO()
    args = ["--data-dir", str(tmp_path), "scenarios", str(p), "--start", "08:15"]
    assert main(args, out=out) == EXIT_OK
    assert (
        "08:15 / 08:15 / 08:15" in out.getvalue() and "Start 08:15." in out.getvalue()
    )
    with pytest.raises(SystemExit):  # argparse rejects a bad --start
        main([*args[:-1], "8"], out=io.StringIO())

    ws = Workspace(tmp_path)
    late = export_plan(ws, p, start_s=23 * 3600.0)
    ws.close()
    assert late.waypoints[-1].name.endswith("+1 d")


def test_daylight_at_the_start(tmp_path: Path) -> None:
    """Phase 15.9: sunrise and sunset at the route's start for a date, and
    timeline points tagged with the light at their clock time."""
    from datetime import date

    from alpha.application.daylight import daylight_at_start

    ws = Workspace(tmp_path)
    p = plan(ws, "up.gpx", up())
    edit_track(ws, p, return_way=ReturnWay.SAME)
    d = daylight_at_start(ws, p, date(2026, 12, 20), UTC)
    ws.close()
    # 46 N 8 E in December: sunrise about 07:06 UTC, sunset about 15:45 UTC.
    assert d is not None and d.sunrise_s is not None and d.sunset_s is not None
    assert d.sunrise_s == pytest.approx(7 * 3600 + 6 * 60, abs=300)
    assert d.sunset_s == pytest.approx(15 * 3600 + 45 * 60, abs=300)

    with TestClient(create_app(tmp_path)) as client:
        plain = client.get(f"/tracks/{p}/scenarios").json()
        assert (
            plain["daylight"] is None
            and plain["timeline"]["points"][0]["light"] is None
        )
        late = client.get(
            f"/tracks/{p}/scenarios", params={"start": "12:00", "date": "2026-12-20"}
        ).json()
        day = late["daylight"]
        assert day["date"] == "2026-12-20" and day["polar"] is None
        assert day["sunrise_s"] < day["sunset_s"] < day["civil_dusk_s"]
        assert day["utc_offset"][0] in "+-" and "sea-level horizon" in day["note"]
        assert late["timeline"]["points"][0]["light"]["baseline"] == "day"
        night = client.get(
            f"/tracks/{p}/scenarios", params={"start": "23:00", "date": "2026-12-20"}
        ).json()
        assert night["timeline"]["points"][-1]["light"]["baseline"] == "dark"
        # Only a date: daylight without clock times.
        only = client.get(f"/tracks/{p}/scenarios", params={"date": "2026-06-21"})
        assert only.json()["daylight"]["date"] == "2026-06-21"
        assert only.json()["timeline"]["points"][0]["light"] is None
        assert (
            client.get(
                f"/tracks/{p}/scenarios", params={"date": "2026-13-01"}
            ).status_code
            == 422
        )
        text = str(late)
        assert LAT_TEXT not in text  # times only, never the place

    out = io.StringIO()
    args = ["--data-dir", str(tmp_path), "scenarios", str(p), "--start", "15:00"]
    assert main([*args, "--date", "2026-12-20"], out=out) == EXIT_OK
    assert "Daylight on 2026-12-20" in out.getvalue() and "sunset" in out.getvalue()
