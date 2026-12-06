"""Track geometry for the map (ADR-022): the only response with coordinates."""

import hashlib
import json
import logging
import re
import shutil
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from tests.helpers import DEG_PER_METRE, gpx_doc, trk, trkpt

# Distinctive coordinates, so any leak into another response is findable.
LAT, LON = 47.4321987, 11.6543219
START = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)


def _hike(name: str, metres: float, climb: float) -> bytes:
    n = int(metres / 10)
    points = [
        trkpt(
            LAT + i * 10 * DEG_PER_METRE,
            LON + (i % 7) * 0.00001,
            ele=900 + climb * i / n,
            time=(START + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        for i in range(n + 1)
    ]
    return gpx_doc(trk(points, name=name, type_="hiking"))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path)) as c:
        for name, metres, climb in (("a", 2000, 300), ("b", 1500, 100)):
            r = c.post(
                "/files",
                params={"filename": f"{name}.gpx"},
                content=_hike(name, metres, climb),
            )
            assert r.status_code == 201, r.text
            track_id = r.json()["tracks"][0]["id"]
            c.patch(f"/tracks/{track_id}", json={"kind": "activity"})
        yield c


def test_geometry_matches_the_profile(client: TestClient) -> None:
    g = client.get("/tracks/1/geometry").json()
    assert g["track"]["id"] == 1
    (part,) = g["parts"]
    assert len(part["lat_deg"]) == len(part["lon_deg"]) == len(part["distance_m"])
    assert 2 <= g["point_count"] < g["point_count_raw"]  # simplified
    assert part["lat_deg"][0] == pytest.approx(LAT, abs=1e-6)
    west, south, east, north = g["bbox_deg"]
    eps = 1e-6  # coordinates are rounded to 6 decimals (~0.1 m)
    assert west - eps <= LON <= east + eps and south - eps <= LAT <= north + eps
    profile = client.get("/tracks/1").json()["profile"]
    assert part["distance_m"][-1] == pytest.approx(
        profile[-1]["end_distance_m"], abs=0.1
    )
    tight = client.get("/tracks/1/geometry", params={"tolerance_m": 0}).json()
    assert tight["point_count"] >= g["point_count"]


def test_geometry_errors(client: TestClient) -> None:
    assert client.get("/tracks/99/geometry").status_code == 404
    bad = client.get("/tracks/1/geometry", params={"tolerance_m": -1})
    assert (bad.status_code, bad.json()["error"]["code"]) == (422, "INVALID_PARAMS")


def test_no_other_response_contains_coordinates(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Exit criterion of Phase 9: coordinates leave only through /geometry
    (and the GPX export a user asks for, ADR-031)."""
    lat_text, lon_text = f"{LAT:.3f}", f"{LON:.3f}"
    caplog.set_level(logging.INFO)
    paths = [
        "/health",
        "/profiles",
        "/tracks",
        "/tracks/1",
        "/tracks/1/scenarios",
        "/comparisons?a=1&b=2",
        "/baseline",
        "/tracks/1/explanation?topic=scenarios",
        "/comparisons/explanation?a=1&b=2",
        "/baseline/explanation",
        "/tracks/1/weather",
        "/tracks/1/plan-suggestions",
        "/data-check",
        "/progress",
        "/openapi.json",
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        text = json.dumps(response.json())
        assert lat_text not in text and lon_text not in text, path
    client.get("/tracks/1/geometry")
    # The other file with coordinates, on request (ADR-031): not logged either.
    client.patch("/tracks/1", json={"kind": "planned"})
    assert client.get("/tracks/1/export.gpx").status_code == 200
    logged = caplog.text
    assert lat_text not in logged and lon_text not in logged


# --- static files and the offline basemap --------------------------------------

STATIC = Path(__file__).resolve().parents[2] / "src" / "alpha" / "api" / "static"


def test_map_files_are_served_locally(client: TestClient) -> None:
    js = client.get("/static/vendor/maplibre-gl/maplibre-gl.mjs")
    assert js.status_code == 200
    assert js.headers["content-type"].startswith("text/javascript")
    assert client.get("/static/map.js").status_code == 200
    font = "/static/vendor/basemaps-assets/fonts/Noto Sans Regular/0-255.pbf"
    assert client.get(font).status_code == 200


def _page_files() -> list[Path]:
    """ALPHA's own page files (not the vendored libraries)."""
    files = [STATIC / "index.html", STATIC / "app.css", STATIC / "map.js"]
    return files + sorted((STATIC / "js").glob("*.js"))


def test_page_and_map_module_load_nothing_from_the_internet() -> None:
    for path in _page_files():
        name = path.name
        text = path.read_text(encoding="utf-8")
        assert not re.search(
            r"""(?:src|href|from|import)\s*=?\s*\(?\s*["']https?://""", text
        ), name
        assert not re.search(r"""fetch\(\s*["'`]https?://""", text), name
        assert "innerHTML" not in text, name
        assert "outerHTML" not in text and "insertAdjacentHTML" not in text, name
        assert not re.search(r"""url\(\s*["']?https?://""", text), name
        assert "@import" not in text, name


def test_vendored_files_match_the_manifest() -> None:
    manifest = json.loads((STATIC / "vendor" / "MANIFEST.json").read_text("utf-8"))
    for path, digest in manifest["files"].items():
        data = (STATIC / "vendor" / path).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, path


def test_basemap_is_optional_and_served_with_ranges(
    client: TestClient, tmp_path: Path
) -> None:
    assert client.get("/map/info").json()["basemap"] is False
    missing = client.get("/map/basemap.pmtiles")
    assert (missing.status_code, missing.json()["error"]["code"]) == (
        404,
        "BASEMAP_MISSING",
    )
    (tmp_path / "map").mkdir()
    (tmp_path / "map" / "basemap.pmtiles").write_bytes(bytes(range(256)) * 4)
    info = client.get("/map/info").json()
    assert info["basemap"] is True and "OpenStreetMap" in info["attribution"]
    part = client.get("/map/basemap.pmtiles", headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == bytes(range(10, 20))


def test_glyph_url_tokens_stay_literal() -> None:
    """new URL() percent-encodes braces, which MapLibre rejects (live finding)."""
    text = (STATIC / "map.js").read_text(encoding="utf-8")
    assert '"{fontstack}/{range}.pbf"' in text
    assert not re.search(r"new URL\([^)]*\{fontstack\}", text)


def test_path_colours_are_defined_in_both_themes() -> None:
    """The map colours path type and surface with fixed page tokens (ADR-025)."""
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    light, dark = css.split("@media (prefers-color-scheme: dark)", 1)
    paths = (STATIC / "js" / "paths.js").read_text(encoding="utf-8")
    used = set(re.findall(r'"(--[ps]-[a-z]+)"', paths))
    assert {"--p-path", "--p-track", "--s-unpaved", "--p-none"} <= used
    for token in used:
        assert f"{token}:" in light and f"{token}:" in dark, token
    assert "colourTrack" in paths
    assert "export async function colourTrack" in (STATIC / "map.js").read_text("utf-8")


def test_every_colour_token_of_the_modules_is_defined() -> None:
    """Colours come from fixed tokens in app.css, in light and dark mode."""
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    light, dark = css.split("@media (prefers-color-scheme: dark)", 1)
    used: set[str] = set()
    for path in sorted((STATIC / "js").glob("*.js")):
        used |= set(re.findall(r'"(--[a-z]-[a-z]+)"', path.read_text("utf-8")))
    assert {"--e-easy", "--e-hard", "--e-none", "--p-path"} <= used
    for token in used:
        assert f"{token}:" in light and f"{token}:" in dark, token


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_page_scripts_parse(tmp_path: Path) -> None:
    """Syntax check of every page module (ES modules: checked as .mjs)."""
    for path in _page_files():
        if path.suffix != ".js":
            continue
        module = tmp_path / f"{path.stem}.mjs"
        module.write_text(path.read_text("utf-8"), "utf-8")
        result = subprocess.run(
            ["node", "--check", str(module)], capture_output=True, text=True
        )
        assert result.returncode == 0, f"{path.name}: {result.stderr}"


def test_page_modules_import_what_exists() -> None:
    """Every relative import names an existing file and exported names."""
    exported: dict[Path, set[str]] = {}
    for path in _page_files():
        if path.suffix == ".js":
            text = path.read_text("utf-8")
            names = set(
                re.findall(
                    r"export\s+(?:async\s+)?(?:function|const|let|class)\s+([\w$]+)",
                    text,
                )
            )
            for group in re.findall(r"export\s*\{([^}]*)\}", text):
                names |= {
                    n.split(" as ")[-1].strip() for n in group.split(",") if n.strip()
                }
            exported[path.resolve()] = names
    for path in _page_files():
        if path.suffix != ".js":
            continue
        text = path.read_text("utf-8")
        for target in re.findall(r"""(?:from|import\()\s*["'](\.[^"']+)["']""", text):
            if "/vendor/" in target:
                continue
            assert (path.parent / target).resolve() in exported, (
                f"{path.name}: {target}"
            )
        for group, target in re.findall(
            r"import\s*\{([^}]*)\}\s*from\s*\"(\.[^\"]+)\"", text, re.S
        ):
            names = exported[(path.parent / target).resolve()]
            for name in (n.split(" as ")[0].strip() for n in group.split(",")):
                assert not name or name in names, f"{path.name}: {name} from {target}"


def test_page_files_are_served(client: TestClient) -> None:
    for path in _page_files():
        url = "/static/" + path.relative_to(STATIC).as_posix()
        response = client.get(url)
        assert response.status_code == 200, url
        if path.suffix == ".js":
            assert response.headers["content-type"].startswith("text/javascript"), url
        assert response.headers["cache-control"] == "no-cache", url  # no stale modules
    vendor = client.get("/static/vendor/maplibre-gl/maplibre-gl.mjs")
    assert "cache-control" not in vendor.headers
    assert client.get("/").headers["cache-control"] == "no-cache"
