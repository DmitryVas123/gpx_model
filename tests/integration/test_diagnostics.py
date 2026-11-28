"""Trend checks and extrapolation flags end to end (ADR-024): use case, JSON,
CLI text, and explanation caveats."""

import io
from pathlib import Path
from typing import Any

from alpha.application.baseline import personal_baseline
from alpha.application.scenarios import estimate_personal
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import render
from alpha.domain.track import TrackKind
from alpha.explain import RewriteError, explain
from alpha.explain.templates import LONGER_CAVEAT, STEEPER_CAVEAT
from alpha.report import baseline_report, scenario_report, stored_track_ref
from tests.integration.test_baseline import LOOSE
from tests.integration.test_explain_adversarial import _climb


def _workspace(tmp_path: Path) -> tuple[Workspace, int, int]:
    ws = Workspace(tmp_path)
    for name, length, climb, speed in (
        ("a", 2000, 100, 1.0),
        ("b", 3000, 200, 1.1),
        ("c", 2500, 150, 0.9),
        ("d", 1800, 120, 1.0),
    ):
        rec = import_file(ws, f"{name}.gpx", _climb(name, length, climb, speed)).tracks[
            0
        ]
        edit_track(ws, rec.id, kind=TrackKind.ACTIVITY)
    steep = import_file(ws, "steep.gpx", _climb("steep", 1500, 400, 1.0)).tracks[0].id
    long = import_file(ws, "long.gpx", _climb("long", 9000, 400, 1.0)).tracks[0].id
    for plan in (steep, long):  # plans, so they are not part of the fit
        edit_track(ws, plan, kind=TrackKind.PLANNED)
    return ws, steep, long


def _report(ws: Workspace, track_id: int) -> dict[str, Any]:
    sv = estimate_personal(ws, track_id, baseline_params=LOOSE)
    r = sv.record
    return scenario_report(
        stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        sv.result,
        sv.observed,
        sv.dem,
        sv.personal,
    )


def test_steeper_and_longer_routes_are_flagged(tmp_path: Path) -> None:
    ws, steep, long = _workspace(tmp_path)
    try:
        steep_report = _report(ws, steep)
        long_report = _report(ws, long)
        inside_report = _report(ws, 1)
    finally:
        ws.close()

    e = steep_report["personal"]["extrapolation"]
    assert e["steeper_than_fitted"] is True and e["provenance"] == "calculated"
    assert (
        e["route_vertical_horizontal_ratio"] > e["max_fitted_vertical_horizontal_ratio"]
    )
    assert any(
        "steeper than every route" in n for n in steep_report["uncertainty_notes"]
    )
    assert long_report["personal"]["extrapolation"]["longer_than_fitted"] is True
    inside = inside_report["personal"]["extrapolation"]
    assert not inside["steeper_than_fitted"] and not inside["longer_than_fitted"]
    assert not any("extrapolates" in n for n in inside_report["uncertainty_notes"])

    sent: list[str] = []

    def rewrite(system: str, user: str) -> str:
        sent.append(user)
        raise RewriteError("no model in tests")

    explained = explain("scenarios", steep_report, rewrite)
    caveats = [s.text for s in explained.statements if s.caveat]
    assert STEEPER_CAVEAT in caveats and LONGER_CAVEAT not in caveats
    assert sent and STEEPER_CAVEAT not in sent[0]  # caveats never reach a model
    assert LONGER_CAVEAT in [
        s.text for s in explain("scenarios", long_report).statements
    ]


def test_baseline_report_and_cli_show_the_trend_checks(tmp_path: Path) -> None:
    ws, _, _ = _workspace(tmp_path)
    try:
        view = personal_baseline(ws, baseline_params=LOOSE)
    finally:
        ws.close()
    trends = baseline_report(view)["diagnostics"]["trends"]
    assert [t["against"] for t in trends] == ["steepness", "length"]
    assert all(t["n_routes"] == 4 and t["provenance"] == "calculated" for t in trends)
    out = io.StringIO()
    render.baseline(view, out)
    assert "Your factor against route steepness: Spearman rho" in out.getvalue()
