"""OpenStreetMap path data (ADR-025): reader on a synthetic OSM file, region
choice on a synthetic index, verified downloads, and get-osm / paths end to
end. No network: urlopen and the Geofabrik functions are patched."""

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import osmium
import pytest
from fastapi.testclient import TestClient
from osmium.osm.mutable import Node, Way

from alpha.api import create_app
from alpha.application.tracks import Workspace, edit_track, import_file
from alpha.basemap import Box
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, EXIT_UNAVAILABLE, main
from alpha.domain.track import TrackKind
from alpha.osm import (
    OsmDownloadError,
    covering,
    download,
    load,
    read_ways,
    regions_from_index,
    save,
)
from tests.helpers import LAT0, LON0
from tests.integration.test_baseline import hike

# hike() runs 1 km due north from LAT0/LON0.


def _write_osm(path: Path) -> None:
    """A path along the hike (with a difficulty tag that must be dropped), a
    track far away, and a building next to the hike."""
    w = osmium.SimpleWriter(str(path))
    nodes = {
        1: (LON0, LAT0 - 0.0005),
        2: (LON0, LAT0 + 0.0095),
        3: (LON0 + 0.5, LAT0 + 0.5),
        4: (LON0 + 0.501, LAT0 + 0.5),
        5: (LON0 + 0.0001, LAT0),
        6: (LON0 + 0.0002, LAT0),
    }
    for i, (lon, lat) in nodes.items():
        w.add_node(Node(id=i, location=(lon, lat), tags={}))
    w.add_way(
        Way(
            id=10,
            nodes=[1, 2],
            tags={"highway": "path", "surface": "gravel", "sac_scale": "alpine_hiking"},
        )
    )
    w.add_way(Way(id=11, nodes=[3, 4], tags={"highway": "track"}))
    w.add_way(Way(id=12, nodes=[5, 6], tags={"building": "yes"}))
    w.close()


def test_reader_keeps_only_nearby_highways(tmp_path: Path) -> None:
    pbf = tmp_path / "test-latest.osm.pbf"
    _write_osm(pbf)
    box = Box(LON0 - 0.01, LAT0 - 0.01, LON0 + 0.01, LAT0 + 0.02)
    net = read_ways([pbf, pbf], [box])  # the same file twice: ways kept once
    assert net.highway == ("path",) and net.surface == ("gravel",)
    assert len(net.way) == 1
    save(net, tmp_path / "osm", {"regions": [{"id": "test", "name": "Test"}]})
    loaded = load(tmp_path / "osm")
    assert loaded is not None
    again, info = loaded
    assert again.highway == ("path",) and info["regions"][0]["id"] == "test"
    text = (tmp_path / "osm" / "paths.json").read_text(encoding="utf-8")
    assert "sac_scale" not in text and "alpine" not in text  # difficulty dropped
    assert load(tmp_path / "nothing") is None


# --- region choice ------------------------------------------------------------


def _square(west: float, south: float, east: float, north: float) -> list[list[float]]:
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def _index() -> dict[str, Any]:
    def feature(rid: str, ring: list[list[float]], url: str) -> dict[str, Any]:
        return {
            "type": "Feature",
            "properties": {"id": rid, "name": rid.title(), "urls": {"pbf": url}},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }

    base = "https://download.geofabrik.de/test/"
    return {
        "features": [
            feature("big", _square(0, 40, 20, 60), base + "big-latest.osm.pbf"),
            feature(
                "small", _square(7, 45, 9, 47), base + "small/small-latest.osm.pbf"
            ),
            feature("evil", _square(7, 45, 9, 47), "https://evil.example/x.osm.pbf"),
        ]
    }


def test_smallest_covering_regions() -> None:
    regions = regions_from_index(_index())
    assert [r.id for r in regions] == ["big", "small"]  # foreign URL dropped
    inside = Box(LON0, LAT0, LON0 + 0.1, LAT0 + 0.1)
    assert [r.id for r in covering(regions, [inside])] == ["small"]
    across = Box(8.5, 46.5, 9.5, 46.9)  # half outside "small"
    assert [r.id for r in covering(regions, [across])] == ["big", "small"]


# --- verified downloads (urlopen patched) ---------------------------------------


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


URL = "https://download.geofabrik.de/test/small/small-latest.osm.pbf"


def _serve(monkeypatch: pytest.MonkeyPatch, body: bytes, md5: str) -> list[str]:
    seen: list[str] = []

    def urlopen(request: Any, timeout: float) -> FakeResponse:
        seen.append(request.full_url)
        assert request.get_header("User-agent") == "ALPHA-osm/1.0"
        if request.full_url.endswith(".md5"):
            return FakeResponse(f"{md5}  small-latest.osm.pbf\n".encode())
        return FakeResponse(body)

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return seen


def test_download_is_verified(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    body = b"pbf bytes"
    seen = _serve(monkeypatch, body, hashlib.md5(body).hexdigest())
    path, md5 = download(URL, tmp_path)
    assert path.read_bytes() == body and md5 == hashlib.md5(body).hexdigest()
    assert seen == [URL + ".md5", URL]

    (tmp_path / "small-latest.osm.pbf").write_bytes(b"old")
    _serve(monkeypatch, b"tampered", hashlib.md5(body).hexdigest())
    with pytest.raises(OsmDownloadError, match="checksum mismatch"):
        download(URL, tmp_path)
    assert (tmp_path / "small-latest.osm.pbf").read_bytes() == b"old"
    assert not list(tmp_path.glob("*.part"))

    with pytest.raises(OsmDownloadError, match="refusing"):
        download("https://evil.example/small-latest.osm.pbf", tmp_path)
    with pytest.raises(OsmDownloadError, match="not a region file"):
        download("https://download.geofabrik.de/x/../../etc.osm.pbf", tmp_path)


# --- get-osm and paths, end to end -------------------------------------------


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out), out.getvalue()


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    ws = Workspace(tmp_path)
    rec = import_file(ws, "h.gpx", hike("h", 1.0)).tracks[0]
    edit_track(ws, rec.id, kind=TrackKind.ACTIVITY)
    ws.close()
    return tmp_path


def _fake_geofabrik(monkeypatch: pytest.MonkeyPatch, source: Path) -> None:
    _write_osm(source)

    def fake_download(url: str, directory: Path) -> tuple[Path, str]:
        directory.mkdir(parents=True, exist_ok=True)
        out = directory / url.rsplit("/", 1)[-1]
        out.write_bytes(source.read_bytes())
        return out, hashlib.md5(out.read_bytes()).hexdigest()

    monkeypatch.setattr("alpha.cli.app.osm_index", _index)
    monkeypatch.setattr("alpha.cli.app.osm_file_size", lambda url: 1000)
    monkeypatch.setattr("alpha.cli.app.osm_download", fake_download)


def test_get_osm_and_paths(
    stored: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_network(*args: object, **kwargs: object) -> object:
        raise AssertionError("no network without --yes")

    monkeypatch.setattr("urllib.request.urlopen", no_network)
    code, text = run(stored, "get-osm")
    assert code == EXIT_OK and "Repeat with --yes" in text
    code, text = run(stored, "paths", "1")
    assert code == EXIT_UNAVAILABLE and "alpha get-osm" in text

    _fake_geofabrik(monkeypatch, tmp_path_factory.mktemp("src") / "s.osm.pbf")
    code, text = run(stored, "get-osm", "--yes")
    assert code == EXIT_OK, text
    assert "small" in text and "Kept 1 mapped ways" in text

    code, text = run(stored, "paths", "1")
    assert code == EXIT_OK, text
    assert "path 1.00 km (100%)" in text and "unpaved" in text
    assert "Not a difficulty or safety rating" in text

    code, text = run(stored, "paths", "1", "--json")
    report = json.loads(text)
    assert report["provenance"] == "as mapped"
    assert report["total"]["by_category_m"] == {"path": pytest.approx(1000, rel=1e-3)}
    assert report["source"]["regions"] == [{"id": "small", "name": "Small"}]
    groups = {b["surface_group"] for b in report["bins"] if b["status"] == "matched"}
    assert groups == {"unpaved"}  # the page colours the map by it
    others = [b["surface_group"] for b in report["bins"] if b["status"] != "matched"]
    assert all(g is None for g in others)
    assert f"{LAT0 + 0.0001:.4f}" not in text  # no coordinates in the report

    code, text = run(stored, "explain", "paths", "1")
    assert code == EXIT_OK, text
    assert "follow ways mapped in OpenStreetMap" in text and "footpaths" in text
    assert "OpenStreetMap contributors have mapped" in text  # the caveat

    with TestClient(create_app(stored)) as client:
        e = client.get("/tracks/1/explanation", params={"topic": "paths"})
        assert e.status_code == 200, e.text
        assert e.json()["topic"] == "paths" and e.json()["source"] == "template"
        r = client.get("/tracks/1/paths", params={"max_distance_m": 5})
        assert r.status_code == 200, r.text
        assert r.json()["params"] == {"max_distance_m": 5.0}
        bad = client.get("/tracks/1/paths", params={"max_distance_m": 0})
        assert bad.status_code == 422


def test_paths_of_plan_and_activity(
    stored: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = Workspace(stored)
    import_file(ws, "h2.gpx", hike("h2", 1.25))  # the same 1 km route
    ws.close()
    _fake_geofabrik(monkeypatch, tmp_path_factory.mktemp("src") / "s.osm.pbf")
    assert run(stored, "get-osm", "--yes")[0] == EXIT_OK

    code, text = run(stored, "paths", "1", "2")
    assert code == EXIT_OK, text
    assert "B #2 against A #1" in text and "path" in text and "unpaved" in text
    assert "Not a difficulty or safety rating" in text
    code, text = run(stored, "paths", "1", "2", "3")
    assert code == EXIT_BAD_PARAMS and "two (A B)" in text

    code, text = run(stored, "paths", "1", "2", "--json")
    report = json.loads(text)
    assert (report["a"]["id"], report["b"]["id"]) == (1, 2)
    assert report["provenance"] == "as mapped"
    (row,) = report["by_category"]
    assert row["key"] == "path"
    assert row["a_m"] == pytest.approx(1000, rel=1e-3)
    assert row["delta_m"] == pytest.approx(0, abs=5)
    assert row["a_share"] == pytest.approx(1, abs=0.01)
    assert report["coverage"]["b"]["matched_m"] == pytest.approx(1000, rel=1e-3)
    assert f"{LAT0 + 0.0001:.4f}" not in text  # no coordinates in the report

    with TestClient(create_app(stored)) as client:
        r = client.get("/comparisons/paths", params={"a": 1, "b": 2})
        assert r.status_code == 200, r.text
        assert r.json()["by_surface_group"][0]["key"] == "unpaved"
        missing = client.get("/comparisons/paths", params={"a": 1, "b": 9})
        assert missing.status_code == 404


def test_api_without_osm_data(stored: Path) -> None:
    with TestClient(create_app(stored)) as client:
        r = client.get("/tracks/1/paths")
        assert (r.status_code, r.json()["error"]["code"]) == (409, "OSM_DATA_MISSING")
        r = client.get("/comparisons/paths", params={"a": 1, "b": 1})
        assert (r.status_code, r.json()["error"]["code"]) == (409, "OSM_DATA_MISSING")


def test_unknown_region_is_refused(
    stored: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_geofabrik(monkeypatch, tmp_path_factory.mktemp("src") / "s.osm.pbf")
    code, text = run(stored, "get-osm", "--yes", "--regions", "atlantis")
    assert code != EXIT_OK and "unknown Geofabrik region" in text


def test_over_the_limit_downloads_nothing(
    stored: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_geofabrik(monkeypatch, tmp_path_factory.mktemp("src") / "s.osm.pbf")
    code, text = run(stored, "get-osm", "--yes", "--max-mb", "0.0001")
    assert code != EXIT_OK and "larger than --max-mb" in text
    assert not (stored / "osm").exists()
