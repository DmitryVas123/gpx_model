"""Conditions and equipment noted for an activity (Phase 12.1): storage, edit
rules, the schema upgrade, CLI, and API."""

import io
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.progress import progress
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    delete_source_of_track,
    edit_track,
    import_file,
)
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import Condition, Effort, Equipment, Season, TrackKind
from alpha.persistence import Database
from alpha.persistence.schema import SCHEMA_VERSION
from alpha.report import progress_report, record_report
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt
from tests.integration.test_baseline import add

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ROUTE = (FIXTURES / "route_only.gpx").read_bytes()


@pytest.fixture
def ws(tmp_path: Path) -> Iterator[Workspace]:
    workspace = Workspace(tmp_path)
    yield workspace
    workspace.close()


def test_conditions_and_equipment_are_replaced_kept_and_cleared(ws: Workspace) -> None:
    track_id = add(ws, "a", 1.0)
    record = edit_track(
        ws,
        track_id,
        conditions=[Condition.SNOW, Condition.WET, Condition.WET],  # duplicate once
        equipment=[Equipment.TRACTION, Equipment.POLES],
    )
    # Stored once each, in the order of the lists.
    assert record.conditions == (Condition.WET, Condition.SNOW)
    assert record.equipment == (Equipment.POLES, Equipment.TRACTION)
    report = record_report(record)
    assert (report["conditions"], report["equipment"]) == (
        ["wet", "snow"],
        ["poles", "traction"],
    )

    # Other edits keep them; a new list replaces only its own category.
    record = edit_track(ws, track_id, effort=Effort.HARD)
    assert record.conditions == (Condition.WET, Condition.SNOW)
    record = edit_track(ws, track_id, conditions=[Condition.DRY])
    assert record.conditions == (Condition.DRY,)
    assert record.equipment == (Equipment.POLES, Equipment.TRACTION)

    # An empty list clears.
    record = edit_track(ws, track_id, conditions=[], equipment=[])
    assert (record.conditions, record.equipment) == ((), ())


def test_only_activities_and_cascade(ws: Workspace) -> None:
    plan = import_file(ws, "plan.gpx", ROUTE).tracks[0].id
    edit_track(ws, plan, kind=TrackKind.PLANNED)
    with pytest.raises(InvalidEditError, match="activities"):
        edit_track(ws, plan, conditions=[Condition.WET])
    with pytest.raises(InvalidEditError, match="activities"):
        edit_track(ws, plan, equipment=[Equipment.POLES])
    assert edit_track(ws, plan, conditions=[]).conditions == ()  # clearing is fine

    track_id = add(ws, "b", 1.0)
    edit_track(ws, track_id, conditions=[Condition.ICE])
    delete_source_of_track(ws, track_id, confirm=True)  # tags cascade
    with ws.db.transaction() as repo:
        assert repo.get_track(track_id) is None


def test_version_4_database_gains_the_tag_table(tmp_path: Path) -> None:
    path = tmp_path / "alpha.db"
    ws = Workspace(tmp_path)
    track_id = add(ws, "c", 1.0)
    edit_track(ws, track_id, effort=Effort.HARD)
    ws.close()
    connection = sqlite3.connect(path)
    connection.execute("drop table track_tags")
    connection.execute("update meta set value = '4'")
    connection.commit()
    connection.close()

    Database(path).close()  # upgrades in place
    connection = sqlite3.connect(path)
    version = connection.execute("select value from meta").fetchone()[0]
    tables = {r[0] for r in connection.execute("select name from sqlite_master")}
    connection.close()
    assert version == str(SCHEMA_VERSION) and "track_tags" in tables

    ws = Workspace(tmp_path)
    record = edit_track(ws, track_id, conditions=[Condition.MUD])
    ws.close()
    assert record.effort is Effort.HARD  # earlier annotations survive
    assert record.conditions == (Condition.MUD,)


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli_and_api(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    track_id = add(ws, "d", 1.0)
    ws.close()

    code, text = run(tmp_path, "edit", str(track_id), "--conditions", "wet, Mud")
    assert code == EXIT_OK, text
    assert "[wet, mud]" in text
    code, text = run(
        tmp_path, "edit", str(track_id), "--equipment", "poles,heavy_boots"
    )
    assert code == EXIT_OK and "poles, heavy_boots" in text
    code, text = run(tmp_path, "edit", str(track_id), "--conditions", "foggy")
    assert code == EXIT_BAD_PARAMS and "'foggy' is not one of" in text
    code, text = run(tmp_path, "edit", str(track_id), "--conditions", "none")
    assert code == EXIT_OK and "wet" not in text

    with TestClient(create_app(tmp_path)) as client:
        r = client.patch(
            f"/tracks/{track_id}",
            json={"conditions": ["snow", "cold"], "equipment": []},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["conditions"], body["equipment"]) == (["snow", "cold"], [])
        listed = client.get("/tracks").json()[0]["record"]
        assert listed["conditions"] == ["snow", "cold"]
        bad = client.patch(f"/tracks/{track_id}", json={"conditions": ["foggy"]})
        assert bad.status_code == 422


def _dated_hike(lat0: float, start: datetime) -> bytes:
    points = [
        trkpt(
            lat0 + i * 10 * DEG_PER_METRE,
            ele=500 + i,
            time=(start + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        for i in range(30)
    ]
    return gpx_doc(trk(points, name="s", type_="hiking"))


def test_season_from_start_date_and_hemisphere(ws: Workspace, tmp_path: Path) -> None:
    july = datetime(2026, 7, 10, 8, 0, tzinfo=UTC)
    north = import_file(ws, "n.gpx", _dated_hike(LAT0, july)).tracks[0].id
    south = import_file(ws, "s.gpx", _dated_hike(-LAT0, july)).tracks[0].id
    plan = import_file(ws, "plan.gpx", ROUTE).tracks[0].id  # no time
    for tid in (north, south):
        edit_track(ws, tid, kind=TrackKind.ACTIVITY, conditions=[Condition.HOT])
    with ws.db.transaction() as repo:
        listed = {r.id: r for r in repo.list_tracks()}
        single = repo.get_track(south)
    assert listed[north].season is Season.SUMMER
    assert listed[south].season is Season.WINTER
    assert single is not None and single.season is Season.WINTER
    assert listed[plan].season is None  # undated
    report = record_report(listed[south])
    assert report["season"] == "winter"
    assert "lat" not in json.dumps(report)  # the hemisphere is not output

    # Progress carries the season and the notes for colouring and filtering.
    view = progress(ws)
    by_id = {a.track_id: a for a in view.points}
    assert by_id[north].season is Season.SUMMER
    assert by_id[south].conditions == (Condition.HOT,)
    activity = {a["track_id"]: a for a in progress_report(view)["activities"]}[south]
    assert (activity["season"], activity["conditions"], activity["equipment"]) == (
        "winter",
        ["hot"],
        [],
    )
    with TestClient(create_app(tmp_path)) as client:
        body = client.get("/progress").json()
        assert {a["season"] for a in body["activities"]} == {"summer", "winter"}
        listed_api = {
            i["record"]["id"]: i["record"] for i in client.get("/tracks").json()
        }
        assert (listed_api[north]["season"], listed_api[plan]["season"]) == (
            "summer",
            None,
        )


def test_context_factors_in_the_baseline_report_cli_and_api(tmp_path: Path) -> None:
    """Six routes, three muddy and 20 % slower (Phase 12.4): the fit, the
    report, the CLI section, and the API schema."""
    from alpha.application.baseline import personal_baseline
    from alpha.modelling import BaselineParams, ContextParams
    from alpha.report import baseline_report

    ws = Workspace(tmp_path)
    ids = []
    for i in range(6):
        muddy = i % 2 == 0
        track_id = add(ws, f"r{i}", 1.0 * (0.8 if muddy else 1.0))
        if muddy:
            edit_track(ws, track_id, conditions=[Condition.MUD])
        ids.append(track_id)
    loose = ContextParams(min_with=2, min_with_routes=2, min_without_routes=2)
    view = personal_baseline(
        ws,
        baseline_params=BaselineParams(min_groups=2, min_moving_s=0),
        context_params=loose,
    )
    ws.close()
    assert view.context is not None
    (mud,) = view.context.factors
    assert mud.note == "condition:mud" and mud.factor == pytest.approx(0.8, rel=0.03)
    report = baseline_report(view)["context_factors"]
    assert report["provenance"] == "fitted" and report["factors"][0]["n_with"] == 3

    # The CLI section; the hikes are under 30 min, so here they come from the
    # loose view (the CLI's defaults would leave them out).
    from alpha.cli import render

    out = io.StringIO()
    render.baseline(view, out)
    assert (
        "Context factors" in out.getvalue() and "mud           x0.80" in out.getvalue()
    )

    # Defaults: not enough data. The API carries the section either way.
    with TestClient(create_app(tmp_path)) as client:
        r = client.get("/baseline")
        assert r.status_code == 200, r.text
        assert r.json()["context_factors"]["status"] == "not enough data"


def test_snow_and_ice_are_one_winter_note(tmp_path: Path) -> None:
    """Phase 15.7: snow on some hikes and ice on others are fitted together
    as "snow or ice"; other notes keep their own keys."""
    from alpha.application.baseline import WINTER_NOTE, personal_baseline, record_notes
    from alpha.cli import render
    from alpha.modelling import BaselineParams, ContextParams

    ws = Workspace(tmp_path)
    for i in range(6):
        winter = [Condition.SNOW] if i in (0, 2) else [Condition.ICE] if i == 4 else []
        track_id = add(ws, f"w{i}", 0.75 if winter else 1.0)
        record = edit_track(ws, track_id, conditions=[*winter, Condition.COLD])
        notes = record_notes(record)
        assert (WINTER_NOTE in notes) == bool(winter)
        assert "condition:snow" not in notes and "condition:ice" not in notes
        assert "condition:cold" in notes
    loose = ContextParams(min_with=2, min_with_routes=2, min_without_routes=2)
    view = personal_baseline(
        ws,
        baseline_params=BaselineParams(min_groups=2, min_moving_s=0),
        context_params=loose,
    )
    ws.close()
    assert view.context is not None
    by = {f.note: f for f in view.context.factors}
    winter_factor = by[WINTER_NOTE]
    assert winter_factor.n_with == 3 and winter_factor.n_with_routes == 3
    assert winter_factor.factor == pytest.approx(0.75, rel=0.03)
    out = io.StringIO()
    render.baseline(view, out)
    assert "snow or ice" in out.getvalue()
