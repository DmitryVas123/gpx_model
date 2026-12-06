"""The plan's estimated moving time next to the recorded one (Phase 14.2)."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.scenarios import plan_against_activity
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt
from tests.integration.test_bulk_import import hike


def plan(metres: float = 2000) -> bytes:
    """The same line as ``hike`` (north, 1 m up per 10 m), without times."""
    return gpx_doc(
        trk(
            [
                trkpt(LAT0 + i * 10 * DEG_PER_METRE, ele=500 + i)
                for i in range(round(metres / 10) + 1)
            ],
            name="Plan",
        )
    )


def build(base: Path) -> tuple[int, int, int]:
    ws = Workspace(base)
    p = import_file(ws, "plan.gpx", plan()).tracks[0].id
    a = import_file(ws, "walk.gpx", hike("Walk")).tracks[0].id
    other = import_file(ws, "other.gpx", hike("Other", 2000, 86400)).tracks[0].id
    edit_track(ws, p, kind=TrackKind.PLANNED)
    for i in (a, other):
        edit_track(ws, i, kind=TrackKind.ACTIVITY)
    ws.close()
    return p, a, other


def test_estimate_next_to_recorded(tmp_path: Path) -> None:
    p, a, other = build(tmp_path)
    ws = Workspace(tmp_path)
    result = plan_against_activity(ws, p, a)
    assert result is not None and (result.plan_id, result.activity_id) == (p, a)
    # The same in either order; two activities give nothing.
    swapped = plan_against_activity(ws, a, p)
    assert swapped is not None and swapped.plan_id == p
    assert plan_against_activity(ws, a, other) is None
    ws.close()
    (din,) = result.estimates  # no personal model fitted on two hikes
    assert din.source == "preset" and din.label == "DIN 33466 standard"
    # 2 km, 200 m up at 4 km/h and 300 m/h: max(30, 40) + 30 / 2 = 55 min.
    assert din.moving_s == pytest.approx(55 * 60, rel=0.05)
    lo, hi = din.range_s
    assert lo < din.moving_s < hi
    assert result.recorded_moving_s is not None and result.recorded_moving_s > 0


def test_report_cli_and_api(tmp_path: Path) -> None:
    p, a, _ = build(tmp_path)
    out = io.StringIO()
    assert (
        main(["--data-dir", str(tmp_path), "compare", str(p), str(a)], out=out)
        == EXIT_OK
    )
    text = out.getvalue()
    assert f"Plan #{p} against activity #{a}" in text
    assert "estimated, DIN 33466 standard:" in text
    out = io.StringIO()
    main(["--data-dir", str(tmp_path), "compare", str(p), str(a), "--json"], out=out)
    report = json.loads(out.getvalue())["plan_against_activity"]
    assert report["recorded"]["provenance"] == "observed"
    assert report["estimates"][0]["provenance"] == "estimated"
    with TestClient(create_app(tmp_path)) as client:
        body = client.get(f"/comparisons?a={p}&b={a}").json()
        assert body["plan_against_activity"]["plan_id"] == p
        both = client.get(f"/comparisons?a={a}&b={a}").json()
        assert both["plan_against_activity"] is None
