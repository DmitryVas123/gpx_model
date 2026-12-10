"""Weather of a past activity (Phase 12.3, ADR-029): lookup only on request,
storage, the schema upgrade, CLI, and API. No network: the archive is faked."""

import io
import json
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from alpha.api import create_app
from alpha.application.tracks import (
    Workspace,
    delete_source_of_track,
    edit_track,
    import_file,
)
from alpha.application.weather import (
    WeatherNotPossibleError,
    fetch_weather,
    stored_weather,
)
from alpha.cli import EXIT_INVALID, EXIT_OK, EXIT_UNAVAILABLE, main
from alpha.domain.track import TrackKind
from alpha.domain.weather import HourlyWeather
from alpha.persistence import Database
from alpha.persistence.schema import SCHEMA_VERSION
from alpha.report import weather_report
from alpha.weather import ArchiveResult, WeatherDownloadError, openmeteo
from tests.helpers import LAT0, LON0
from tests.integration.test_baseline import START, add

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
T0 = int(START.timestamp())  # 2026-06-01 08:00 UTC; the hikes last < 30 min


def answer(lat: float, lon: float, first: date, last: date) -> ArchiveResult:
    times = tuple(T0 - 2 * 3600 + i * 3600 for i in range(6))  # 06:00 to 11:00
    return ArchiveResult(
        HourlyWeather(
            time_utc_s=times,
            temperature_c=(8.0, 9.0, 10.0, 12.0, 13.0, 14.0),
            precipitation_mm=(0.0, 0.0, 0.0, 0.6, 0.0, 0.0),
            snowfall_cm=(0.0,) * 6,
            wind_speed_m_s=(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
            wind_gusts_m_s=(3.0, 4.0, 5.0, 9.0, 7.0, 8.0),
        ),
        cell_elevation_m=880.0,
    )


@pytest.fixture
def ws(tmp_path: Path) -> Iterator[Workspace]:
    workspace = Workspace(tmp_path)
    yield workspace
    workspace.close()


def test_lookup_sends_the_coarse_location_and_is_stored(ws: Workspace) -> None:
    track_id = add(ws, "a", 1.0)
    calls: list[tuple[float, float, date, date]] = []

    def fake(lat: float, lon: float, first: date, last: date) -> ArchiveResult:
        calls.append((lat, lon, first, last))
        return answer(lat, lon, first, last)

    before = stored_weather(ws, track_id)
    assert before.stored is None and before.summary is None
    assert (before.request.first_date, before.request.grid_deg) == (
        date(2026, 6, 1),
        0.1,
    )

    view = fetch_weather(ws, track_id, fake)
    ((lat, lon, first, last),) = calls
    assert (lat, lon) == (round(LAT0, 1), round(LON0, 1))  # the 0.1 degree grid
    assert first == last == date(2026, 6, 1)
    # 08:00 to about 08:17: instant hours 08 and 09, the sum of the hour ending 09.
    s = view.summary
    assert s is not None
    assert (s.hours, s.temperature_min_c, s.temperature_max_c) == (2, 10.0, 12.0)
    assert (s.precipitation_mm, s.wet_hours) == (0.6, 1)
    assert (s.wind_max_m_s, s.gusts_max_m_s) == (4.0, 9.0)

    fetch_weather(ws, track_id, fake)  # stored: not looked up again
    assert len(calls) == 1
    fetch_weather(ws, track_id, fake, refresh=True)
    assert len(calls) == 2

    report = weather_report(stored_weather(ws, track_id))
    assert report["stored"] and report["provenance"] == "estimated"
    assert report["source"]["cell_elevation_m"] == 880
    assert "Open-Meteo" in report["source"]["attribution"]
    assert [h["time_utc"][11:16] for h in report["hourly"]] == [
        "07:00",
        "08:00",
        "09:00",
    ]  # the window with an hour on each side
    text = json.dumps(report)
    assert str(round(LAT0, 1)) not in text and "latitude" not in text  # no location

    delete_source_of_track(ws, track_id, confirm=True)  # weather cascades
    with ws.db.transaction() as repo:
        assert repo.get_weather(track_id) is None


def test_only_activities_with_times(ws: Workspace) -> None:
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    plan_id = plan.tracks[0].id
    edit_track(ws, plan_id, kind=TrackKind.PLANNED)

    def never(*args: Any) -> ArchiveResult:
        raise AssertionError("must not be called")

    with pytest.raises(WeatherNotPossibleError, match="activities only"):
        fetch_weather(ws, plan_id, never)
    edit_track(ws, plan_id, kind=TrackKind.ACTIVITY)
    with pytest.raises(WeatherNotPossibleError, match="no timestamps"):
        fetch_weather(ws, plan_id, never)


def test_version_5_database_gains_the_weather_table(tmp_path: Path) -> None:
    path = tmp_path / "alpha.db"
    ws = Workspace(tmp_path)
    track_id = add(ws, "c", 1.0)
    ws.close()
    connection = sqlite3.connect(path)
    connection.execute("drop table track_weather")
    connection.execute("update meta set value = '5'")
    connection.commit()
    connection.close()

    Database(path).close()  # upgrades in place
    connection = sqlite3.connect(path)
    version = connection.execute("select value from meta").fetchone()[0]
    tables = {r[0] for r in connection.execute("select name from sqlite_master")}
    connection.close()
    assert version == str(SCHEMA_VERSION) and "track_weather" in tables
    ws = Workspace(tmp_path)
    assert fetch_weather(ws, track_id, answer).stored is not None
    ws.close()


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def archive_json() -> bytes:
    a = answer(0, 0, date(2026, 6, 1), date(2026, 6, 1))
    h = a.hourly
    return json.dumps(
        {
            "latitude": 46.0,
            "longitude": 8.0,
            "elevation": 880.0,
            "hourly": {
                "time": list(h.time_utc_s),
                "temperature_2m": list(h.temperature_c),
                "precipitation": list(h.precipitation_mm),
                "snowfall": list(h.snowfall_cm),
                "wind_speed_10m": list(h.wind_speed_m_s),
                "wind_gusts_10m": list(h.wind_gusts_m_s),
            },
        }
    ).encode()


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli_asks_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    track_id = add(ws, "d", 1.0)
    ws.close()
    urls: list[str] = []

    def fake_open(request: Any) -> FakeResponse:
        urls.append(request.full_url)
        return FakeResponse(archive_json())

    monkeypatch.setattr(openmeteo, "_default_open", fake_open)
    code, text = run(tmp_path, "weather", str(track_id))
    assert code == EXIT_OK and not urls
    assert "Nothing contacted yet" in text and "0.1 degree grid" in text
    assert "46." not in text  # no coordinates, not even coarse ones

    code, text = run(tmp_path, "weather", str(track_id), "--yes")
    assert code == EXIT_OK, text
    assert len(urls) == 1 and "latitude=46.0&longitude=8.0" in urls[0]
    assert "10.0 C to 12.0 C" in text and "0.6 mm" in text and "Open-Meteo" in text
    code, text = run(tmp_path, "weather", str(track_id), "--json")
    assert code == EXIT_OK and json.loads(text)["summary"]["gusts_max_m_s"] == 9.0
    assert len(urls) == 1  # reading never contacts the archive

    def down(request: Any) -> FakeResponse:
        raise WeatherDownloadError("cannot reach the weather archive: test")

    monkeypatch.setattr(openmeteo, "_default_open", down)
    code, text = run(tmp_path, "weather", str(track_id), "--yes", "--refresh")
    assert code == EXIT_UNAVAILABLE and "cannot reach" in text

    plan = Workspace(tmp_path)
    plan_id = (
        import_file(plan, "p.gpx", (FIXTURES / "route_only.gpx").read_bytes())
        .tracks[0]
        .id
    )
    edit_track(plan, plan_id, kind=TrackKind.PLANNED)
    plan.close()
    code, text = run(tmp_path, "weather", str(plan_id), "--yes")
    assert code == EXIT_INVALID and "activities only" in text


def test_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = Workspace(tmp_path)
    track_id = add(ws, "e", 1.0)
    ws.close()
    urls: list[str] = []

    def fake_open(request: Any) -> FakeResponse:
        urls.append(request.full_url)
        return FakeResponse(archive_json())

    monkeypatch.setattr(openmeteo, "_default_open", fake_open)
    with TestClient(create_app(tmp_path)) as client:
        r = client.get(f"/tracks/{track_id}/weather")
        assert r.status_code == 200, r.text
        assert r.json()["stored"] is False and not urls
        r = client.post(f"/tracks/{track_id}/weather")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["summary"]["temperature_max_c"] == 12.0 and len(urls) == 1
        assert body["source"]["url"] == "https://open-meteo.com/"
        assert client.get("/tracks/999/weather").status_code == 404

        def down(request: Any) -> FakeResponse:
            raise OSError("offline")

        monkeypatch.setattr(openmeteo, "_default_open", down)
        r = client.post(f"/tracks/{track_id}/weather", params={"refresh": True})
        assert r.status_code == 502
        assert r.json()["error"]["code"] == "WEATHER_DOWNLOAD_FAILED"
