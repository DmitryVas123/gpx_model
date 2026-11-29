"""Small profiles for the track list: GET /previews (Phase 11)."""

from pathlib import Path

from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.tracks import Workspace, import_file
from tests.helpers import LAT0
from tests.integration.test_baseline import FIXTURES, add


def test_previews_of_all_tracks(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    hike = add(ws, "h", 1.0)  # 1 km climbing 50 m from 500 m
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    ws.close()
    with TestClient(create_app(tmp_path)) as client:
        r = client.get("/previews", params={"points": 5})
        assert r.status_code == 200, r.text
        body = r.json()
        assert (body["points"], body["elevation"]) == (5, "recorded")
        by_id = {t["track_id"]: t for t in body["tracks"]}
        assert set(by_id) == {hike, plan.tracks[0].id}
        rising = by_id[hike]["elevation_m"]
        assert len(rising) == 5 and rising[0] < rising[-1]
        assert rising[0] >= 499 and rising[-1] <= 551
        assert f"{LAT0:.4f}" not in r.text  # no coordinates

        # A DEM series no track has: no preview, not an error.
        dem = client.get("/previews", params={"elevation": "dem:COP30"}).json()
        assert all(t["elevation_m"] is None for t in dem["tracks"])

        assert client.get("/previews", params={"points": 1}).status_code == 422
        assert client.get("/previews", params={"points": 500}).status_code == 422
