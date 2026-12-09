"""Elevation along the way in the scenario report (Phase 15.11)."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import main
from alpha.domain.track import TrackKind
from tests.integration.test_plan_vs_activity import plan


def build(base: Path) -> int:
    """6 km north, 500 m to 1100 m."""
    ws = Workspace(base)
    p = import_file(ws, "plan.gpx", plan(6000)).tracks[0].id
    edit_track(ws, p, kind=TrackKind.PLANNED)
    ws.close()
    return p


def test_bands_and_the_climb_in_the_report(tmp_path: Path) -> None:
    p = build(tmp_path)
    out = io.StringIO()
    main(["--data-dir", str(tmp_path), "scenarios", str(p), "--json"], out=out)
    report = json.loads(out.getvalue())
    h = report["heights"]
    assert h["provenance"] == "estimated" and h["band_m"] == 500
    assert [(b["from_m"], b["to_m"]) for b in h["bands"]] == [(1000, 1500), (500, 1000)]
    # 100 of the 600 m climb lie above 1000 m: a sixth of the distance.
    upper, lower = h["bands"]
    assert upper["distance_m"] == pytest.approx(1000, abs=60)
    assert upper["distance_m"] + lower["distance_m"] == pytest.approx(6000, abs=2)
    baseline = next(s for s in report["scenarios"] if s["label"] == "baseline")
    moving = baseline["breakdown_s"]["moving"]
    assert upper["moving_s"] + lower["moving_s"] == pytest.approx(moving, abs=2)
    (climb,) = h["stretches"]
    assert climb["ascent_m"] == pytest.approx(600, abs=2) and climb["descent_m"] == 0
    assert climb["moving_s"] == pytest.approx(moving, abs=2)


def test_cli_and_api(tmp_path: Path) -> None:
    p = build(tmp_path)
    out = io.StringIO()
    main(["--data-dir", str(tmp_path), "scenarios", str(p)], out=out)
    text = out.getvalue()
    assert "Elevation along the way" in text and "1000-1500 m" in text
    with TestClient(create_app(tmp_path)) as client:
        body = client.get(f"/tracks/{p}/scenarios").json()
    assert body["heights"]["stretches"][0]["from_elevation_m"] == 500
