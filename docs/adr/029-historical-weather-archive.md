# ADR-029: Weather of a past activity from the Open-Meteo archive, on request

**Status:** Accepted
**Date:** 2026-12-05
**Code:** `alpha.domain.weather`, `alpha.weather` (Open-Meteo adapter),
`alpha.application.weather`, `track_weather` (schema 6),
`alpha weather`, `GET`/`POST /tracks/{id}/weather`, `js/weather.js`

## Context

Phase 12 adds context to past activities. Season and the user's notes
(ADR-028) need no network. The owner also wanted the weather of an
activity, as an opt-in lookup. ALPHA is not a weather service
(PROJECT_VISION.md, CLAUDE.md §1): it gives no forecasts and no go/no-go
advice. A lookup sends something about a hike to a third party, so this
ADR records what the service learns and under which licence the data
comes.

## Decision

-   **Provider: Open-Meteo historical weather API**
    (`archive-api.open-meteo.com/v1/archive`, model `best_match`: ERA5,
    ERA5-Land, and ECMWF IFS combined). Global, no API key, free for
    non-commercial use (fewer than 10,000 calls per day). Read on
    2026-12-05.
-   **What is sent:** the centre of the track's bounding box snapped to a
    **0.1 degree grid** (about 11 km, the resolution of ERA5-Land, so a
    finer location would add no weather detail), the UTC dates of the
    activity (1 to 7 days), the names of five hourly variables, units,
    and a generic User-Agent. Never the track, its name, or a key. The
    adapter snaps the location again, whatever the caller passes.
-   **What the service learns:** that someone at this IP address asked
    for the weather of an 11 km cell on these dates. Open-Meteo states
    that its web server logs "may contain sensitive information such as
    geographical coordinates", are not shared, and are deleted after 90
    days; no cookies. Servers are in Europe and North America. The
    confirmation on the page and the CLI's plan say this before anything
    is sent.
-   **Only on request, one activity at a time:** `alpha weather ID` shows
    what would be sent and contacts nothing; `--yes` looks it up. The
    page asks with a confirmation before `POST /tracks/{id}/weather`.
    Only activities with timestamps; a stored lookup is reused unless
    asked to refresh.
-   **Stored:** the hourly values (temperature 2 m, precipitation,
    snowfall, wind and gusts 10 m), the grid cell's elevation, model,
    attribution, and retrieval time in `track_weather` (schema 6, added
    automatically). The location that was sent and the cell's
    coordinates in the answer are **not** stored or returned.
-   **Shown as estimates:** a summary over the activity's window
    (temperature range and mean, precipitation and hours with at least
    0.1 mm, snowfall, highest wind and gust) with `provenance:
    estimated`, the note that it is modelled for a grid cell at the
    cell's own elevation, and the attribution with links to Open-Meteo
    and CC BY 4.0. A value is unknown (null) when an hour it needs is
    missing, never zero.
-   **Not used elsewhere:** weather is not part of any model, scenario,
    or explanation. The explanation guards keep rejecting weather words
    (ADR-020).

## Licence

Open-Meteo API data is under **CC BY 4.0**; the data derives from the
Copernicus Climate Change Service (ERA5, ERA5-Land) and ECMWF. The page
and the CLI show "Weather data by Open-Meteo.com (CC BY 4.0), from the
Copernicus Climate Change Service (ERA5, ERA5-Land) and ECMWF IFS;
summarised by ALPHA." with a link next to the values, as the licence
asks. ALPHA is a personal, non-commercial tool; commercial use would need
an Open-Meteo subscription.

## Alternatives considered

-   **Bright Sky (DWD station data).** Germany only, and a station can be
    far from the trail or in another valley.
-   **Meteostat.** CC BY-NC 4.0 and a RapidAPI key for the free API.
-   **Copernicus CDS (ERA5 directly).** Needs an account and large
    downloads for small questions.
-   **A finer location (0.01 degree, about 1 km).** Reveals the route's
    area much more precisely and adds no detail: the reanalysis grids are
    9 to 25 km.
-   **A coarser location (0.25 or 0.5 degree).** More private, but in the
    mountains a cell that size says little about one hike. The owner
    chose 0.1 degree.
-   **Looking up all activities at once.** Offered; the owner chose one
    at a time, so each lookup is a separate decision.

## Consequences

-   Report format 23 (the weather report); schema 6 (`track_weather`).
-   `alpha.weather` joins the network adapters (tests/test_architecture.py,
    CLAUDE.md §4); tests patch the opener, never the network.
-   ERA5 is about 5 days behind; for the most recent days `best_match`
    uses ECMWF IFS. Values for a valley or a ridge can differ from the
    cell's by several degrees; the note says so.
-   A fitted weather factor would follow 12.4 (simulation first) and
    needs its own ADR.
