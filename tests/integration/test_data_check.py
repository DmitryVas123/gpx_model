"""What to check in the stored data (Phase 13.5)."""

import io
import json
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.check import check_data
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.cli import EXIT_OK, main
from alpha.domain.track import Condition, Effort, TrackKind
from tests.helpers import DEG_PER_METRE, LAT0, gpx_doc, trk, trkpt
from tests.integration.test_baseline import START
from tests.integration.test_bulk_import import hike

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def with_gap() -> bytes:
    """A walk with a 5-minute recording gap (a recording note, not to fix)."""
    points = []
    for i in range(100):
        extra = 300 if i >= 50 else 0
        points.append(
            trkpt(
                LAT0 + i * 10 * DEG_PER_METRE,
                ele=500 + i,
                time=(START + timedelta(days=5, seconds=10 * i + extra)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
            )
        )
    return gpx_doc(trk(points, name="gap", type_="hiking"))


def build(base: Path) -> dict[str, int]:
    ws = Workspace(base)
    ids = {
        "a": import_file(ws, "a.gpx", hike("A")).tracks[0].id,  # kind guessed
        "dup": import_file(ws, "dup.gpx", hike("Dup", 2010, 30)).tracks[0].id,
        "gap": import_file(ws, "gap.gpx", with_gap()).tracks[0].id,
        "plan": import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
        .tracks[0]
        .id,
    }
    edit_track(ws, ids["dup"], kind=TrackKind.ACTIVITY, effort=Effort.NORMAL)
    edit_track(ws, ids["dup"], conditions=[Condition.DRY])
    edit_track(ws, ids["gap"], kind=TrackKind.ACTIVITY)
    edit_track(ws, ids["plan"], kind=TrackKind.PLANNED)
    ws.close()
    return ids


def test_what_to_fix_and_what_is_only_noted(tmp_path: Path) -> None:
    ids = build(tmp_path)
    ws = Workspace(tmp_path)
    c = check_data(ws)
    ws.close()
    assert c.tracks_checked == 4
    by = {i.track_id: i for i in c.items}
    codes = {tid: [(x.code, x.to_fix) for x in i.issues] for tid, i in by.items()}
    assert ("KIND_GUESSED", True) in codes[ids["a"]]
    assert ("LIKELY_DUPLICATE", True) in codes[ids["dup"]]
    assert ("RECORDING_GAP", False) in codes[ids["gap"]]
    assert ids["plan"] not in by  # a confirmed plan without problems
    # Not noted: no effort, or no condition/equipment (activities only).
    assert c.unnoted_activity_ids == (ids["a"], ids["gap"])


def test_cli_and_api(tmp_path: Path) -> None:
    ids = build(tmp_path)
    out = io.StringIO()
    assert main(["--data-dir", str(tmp_path), "check"], out=out) == EXIT_OK
    text = out.getvalue()
    assert "To check (2 tracks of 4):" in text
    assert "KIND_GUESSED" in text and "LIKELY_DUPLICATE" in text
    assert (
        f"Recording notes (usual for GPS; the analysis handles them): #{ids['gap']}"
        in text
    )
    assert f"alpha edit {ids['a']} {ids['gap']} --effort normal" in text

    with TestClient(create_app(tmp_path)) as client:
        r = client.get("/data-check")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["unnoted_activity_ids"] == [ids["a"], ids["gap"]]
        text = json.dumps(body)
        assert '"lat' not in text and '"lon' not in text and "46.0" not in text
