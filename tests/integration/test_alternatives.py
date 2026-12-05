"""Routes side by side (Phase 14.3): values per track, never a ranking."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.alternatives import compare_alternatives
from alpha.application.tracks import (
    InvalidEditError,
    Workspace,
    edit_track,
    import_file,
)
from alpha.cli import EXIT_INVALID, EXIT_OK, main
from alpha.domain.track import TrackKind
from tests.integration.test_plan_vs_activity import plan


def build(base: Path) -> tuple[int, int]:
    ws = Workspace(base)
    short = import_file(ws, "short.gpx", plan(2000)).tracks[0].id
    long_ = import_file(ws, "long.gpx", plan(4000)).tracks[0].id
    for i in (short, long_):
        edit_track(ws, i, kind=TrackKind.PLANNED)
    ws.close()
    return short, long_


def test_values_side_by_side(tmp_path: Path) -> None:
    short, long_ = build(tmp_path)
    ws = Workspace(tmp_path)
    result = compare_alternatives(ws, tmp_path, [long_, short, long_])
    ws.close()
    assert [a.record.id for a in result.items] == [long_, short]  # order kept, once
    a_long, a_short = result.items
    assert a_long.distance_m == pytest.approx(2 * a_short.distance_m, rel=0.01)
    assert a_long.ascent_m is not None and a_short.ascent_m is not None
    assert a_long.ascent_m > a_short.ascent_m
    (din_long,), (din_short,) = a_long.estimates, a_short.estimates
    assert din_long.moving_s > din_short.moving_s and din_long.source == "preset"
    # 10 % gradient: nothing steeper than 25 %; one uphill climb each.
    assert a_short.steep_m == 0 and a_short.climbs == 1
    assert not result.osm_available and a_short.paths is None


def test_two_to_four(tmp_path: Path) -> None:
    short, _ = build(tmp_path)
    ws = Workspace(tmp_path)
    with pytest.raises(InvalidEditError, match="2 to 4"):
        compare_alternatives(ws, tmp_path, [short])
    with pytest.raises(InvalidEditError, match="2 to 4"):
        compare_alternatives(ws, tmp_path, [short, short])
    ws.close()


def test_cli_and_api(tmp_path: Path) -> None:
    short, long_ = build(tmp_path)
    out = io.StringIO()
    code = main(
        ["--data-dir", str(tmp_path), "alternatives", str(short), str(long_)], out=out
    )
    assert code == EXIT_OK
    assert "est. DIN standard" in out.getvalue() and "Not ranked" in out.getvalue()
    out = io.StringIO()
    main(
        ["--data-dir", str(tmp_path), "alternatives", str(short), str(long_), "--json"],
        out=out,
    )
    report = json.loads(out.getvalue())
    assert [i["track"]["id"] for i in report["items"]] == [short, long_]
    assert report["items"][0]["estimates"][0]["provenance"] == "estimated"
    out = io.StringIO()
    assert (
        main(["--data-dir", str(tmp_path), "alternatives", str(short)], out=out)
        == EXIT_INVALID
    )
    with TestClient(create_app(tmp_path)) as client:
        r = client.get(f"/alternatives?ids={short},{long_}")
        assert r.status_code == 200, r.text
        assert len(r.json()["items"]) == 2
        assert client.get("/alternatives?ids=x").status_code == 422
        assert client.get(f"/alternatives?ids={short}").status_code == 409
