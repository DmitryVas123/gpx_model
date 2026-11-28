# ADR-022: Offline map, and coordinates for the page only

**Status:** Accepted
**Date:** 2026-11-28
**Code:** `alpha.domain.geometry`, `alpha.application.tracks.geometry_of`,
`alpha.report.geometry_report`, `alpha.api` (`/tracks/{id}/geometry`,
`/map/*`, `/static`), `api/static/map.js`, `api/static/vendor/`,
`scripts/vendor_map_assets.py`

## Context

The owner wants to see tracks on a map. They chose:
-   to use ALPHA on this laptop only;
-   an offline map file rather than a tile server or an account;
-   a map covering only the area around their tracks.

Two existing rules stand in the way:
-   **The page loads nothing from the internet** (ADR-011). A map library
    is normally loaded from a CDN, and map tiles from a tile server.
-   **No report contains coordinates.** Start and end points can reveal
    home or accommodation, so coordinates have never left the backend.
    A map cannot be drawn without them.

## Decision

**Coordinates go to the local page through one endpoint only.**

-   `GET /tracks/{id}/geometry` returns the track simplified per source
    segment with Douglas-Peucker. The tolerance is 2 m by default and
    can be set from 0 to 100 m.
-   Each point carries its distance on the profile axis, the
    jitter-filtered distance of ADR-010. The map marker and the profile
    cursor therefore refer to the same place.
-   No other report, CLI output, log line, explanation, or model prompt
    contains coordinates.
-   A test requests every other endpoint for a track at distinctive
    coordinates and searches the responses and the request log for them.
-   The CLI has no command that prints geometry.

**The map library is vendored.**

-   These files are committed under `api/static/vendor/`:
    -   MapLibre GL JS 6.18.0, the PMTiles reader 4.5.0, and the
        Protomaps basemap style 5.7.2 (all BSD-3-Clause);
    -   Noto Sans glyphs (OFL) and map icons (MIT), from a pinned
        basemaps-assets commit.
-   Together they are 3.6 MB.
-   `scripts/vendor_map_assets.py` recreates the folder from pinned
    versions. It verifies the npm SHA-512 integrity, and SHA-256 for
    every file through `MANIFEST.json`.
-   A test re-checks the committed files against the manifest.

**The basemap is a local file.**

-   The page reads `/map/basemap.pmtiles` with HTTP range requests,
    through the PMTiles protocol.
-   The file is shared by all profiles, like terrain tiles, because it
    holds no personal data.
-   Without the file, the map shows the track on a plain background.
    `/map/info` tells the page which case applies.
-   `alpha get-map` (next step) cuts the file around the tracks.

**The page:**

-   **Detail view:** the track is coloured with the gradient bands of
    the profile strip. Hovering the profile moves a marker on the map,
    and hovering the track moves the profile cursor.
-   **Comparison:** A and B are drawn together.
-   **Safety rules kept:** server data reaches the page only as numbers
    or through `textContent`. The map is loaded as an ES module; if it
    fails (no WebGL), the rest of the page works.

## Alternatives

-   **A CDN for the libraries, or OpenStreetMap's tile server.**
    Rejected by the owner: the page would contact other servers, and the
    tile server would learn which areas are viewed.
-   **Coordinates in the existing track report.** Rejected: every CLI
    `--json` output and every saved report would then carry them. A
    separate endpoint keeps the exception small and testable.
-   **A raster map drawn by hand in SVG.** No library would be needed,
    but there would be no labels or zoom. Not worth it when a pinned,
    verified library is available.

## Evidence

-   Activity A has 24,827 points. At 2 m tolerance, 1,152 remain, and
    the response is 34 KB.
-   The last kept point's distance equals the profile's last bin end
    (test).

## Consequences

-   Coordinates exist outside the database in exactly one place: the
    local page's memory. `alpha serve` stays on `127.0.0.1` (ADR-011).
-   The repository grows by 3.6 MB of third-party files. Their versions
    change only through the script, and a changed upstream file fails
    the script instead of silently replacing a committed one.
-   Report format 13 adds the geometry report.
