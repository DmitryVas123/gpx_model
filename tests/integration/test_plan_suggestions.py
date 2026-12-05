"""Suggesting the plan an activity followed (Phase 13.3)."""

import io
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.plans import suggest_plans
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    edit_track,
    import_file,
)
from alpha.cli import EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt
from tests.integration.test_bulk_import import hike

EAST = DEG_PER_METRE * 1.44  # about a metre of longitude at LAT0, roughly


def plan(name: str, metres: float, east_m: float = 0.0) -> bytes:
    """A planned line north (no times), optionally shifted east."""
    return gpx_doc(
        trk(
            [
                trkpt(
                    LAT0 + i * 50 * DEG_PER_METRE, lon=8.0 + east_m * EAST, ele=500 + i
                )
                for i in range(round(metres / 50) + 1)
            ],
            name=name,
        )
    )


@pytest.fixture
def ws(tmp_path: Path) -> Iterator[Workspace]:
    workspace = Workspace(tmp_path)
    yield workspace
    workspace.close()


def _store(ws: Workspace, name: str, data: bytes, kind: TrackKind) -> int:
    track_id = import_file(ws, f"{name}.gpx", data).tracks[0].id
    edit_track(ws, track_id, kind=kind)
    return track_id


def test_the_followed_plan_is_suggested_first(ws: Workspace) -> None:
    activity = _store(ws, "walk", hike("Walk", 2000), TrackKind.ACTIVITY)
    same = _store(ws, "same", plan("Same line", 2000, east_m=15), TrackKind.PLANNED)
    longer = _store(ws, "longer", plan("Longer", 4000), TrackKind.PLANNED)
    _store(ws, "elsewhere", plan("Elsewhere", 2000, east_m=500), TrackKind.PLANNED)

    view = suggest_plans(ws, activity)
    assert view.plans_compared == 3 and view.linked_plan_id is None
    best, *rest = view.suggestions
    assert best.plan_id == same and best.activity_on_plan == 1.0
    assert best.plan_walked > 0.95 and not best.linked
    # The longer plan holds the whole walk, but only half of it was walked:
    # below the 60 % needed both ways, so it is not suggested.
    assert longer not in [s.plan_id for s in rest]

    edit_track(ws, activity, planned_track_id=same)
    assert suggest_plans(ws, activity).suggestions[0].linked


def test_only_for_activities(ws: Workspace) -> None:
    p = _store(ws, "p", plan("P", 2000), TrackKind.PLANNED)
    with pytest.raises(InvalidEditError, match="activities"):
        suggest_plans(ws, p)


def test_cli_and_api(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    activity = _store(ws, "walk", hike("Walk", 2000), TrackKind.ACTIVITY)
    same = _store(ws, "same", plan("Same line", 2000), TrackKind.PLANNED)
    ws.close()
    out = io.StringIO()
    assert (
        main(["--data-dir", str(tmp_path), "suggest-plan", str(activity)], out=out)
        == EXIT_OK
    )
    text = out.getvalue()
    assert f"plan #{same} Same line: 100% of the activity on it" in text
    assert f"alpha edit {activity} --planned-track {same}" in text
    out = io.StringIO()
    main(
        ["--data-dir", str(tmp_path), "suggest-plan", str(activity), "--json"], out=out
    )
    report = json.loads(out.getvalue())
    assert report["suggestions"][0]["plan_id"] == same
    assert (
        '"lat' not in out.getvalue() and "46.0" not in out.getvalue()
    )  # no coordinates

    with TestClient(create_app(tmp_path)) as client:
        r = client.get(f"/tracks/{activity}/plan-suggestions")
        assert r.status_code == 200, r.text
        assert r.json()["suggestions"][0]["plan_id"] == same
        assert client.get(f"/tracks/{same}/plan-suggestions").status_code == 409
