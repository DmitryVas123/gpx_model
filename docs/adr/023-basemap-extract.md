# ADR-023: Offline basemap cut from a Protomaps build with range requests

**Status:** Accepted
**Date:** 2026-11-28
**Code:** `alpha.basemap` (`tiles`, `extract`, `protomaps`),
`alpha.application.basemap`, `alpha get-map`, `/map/info`,
`/map/basemap.pmtiles`

## Context

The map page (ADR-022) needs map tiles stored on this computer. The owner
chose a file that covers only the area around their tracks, with no
account and no tile server.

Protomaps publishes a daily planet-wide basemap: OpenStreetMap data under
ODbL, as one PMTiles archive of about 140 GB at `build.protomaps.com`.
The archive is designed to be read with HTTP range requests:
-   a small header and root directory;
-   leaf directories;
-   tiles ordered along a Hilbert curve.

## Decision

`alpha get-map [--margin-km 3] [--max-zoom 15] [--max-mb 500] [--yes]`:

1.  **Area, offline.**
    -   Every track of every profile, grown by the margin, snapped
        outward to whole zoom-12 tiles (about 10 × 7 km at 47° N).
    -   Overlapping boxes are merged.
    -   The map file is shared by all profiles, like terrain tiles.
2.  **Plan, offline** (without `--yes`):
    -   the number of tracks and areas, the zoom range, the maximum
        number of tiles;
    -   what the server will learn.

    Nothing is contacted.
3.  **With `--yes`:**
    -   the newest build at least one day old is taken from the build
        list, so it is fully uploaded;
    -   the header, the needed leaf directories, and the metadata are
        read;
    -   the exact size is printed;
    -   above `--max-mb` it stops;
    -   otherwise the tiles are fetched with ranges less than 64 KB
        apart joined, up to 8 MB per request.
4.  **Verify and write.**
    -   Every response must be HTTP 206 with exactly the requested length.
    -   Every tile must decompress.
    -   The extract is written with the `pmtiles` writer to a `.part` file,
        then moved into place, so the old map stays until the new one is
        complete.
    -   `basemap.json` records the build, version, zooms, and tile count,
        but no coordinates.

**Adapter boundaries:**
-   **Network:** `alpha.basemap` is the third network adapter, after
    `dem` and `llm`. It contacts only `build-metadata.protomaps.dev` and
    `build.protomaps.com`, over HTTPS.
-   **Build names:** they must match `YYYYMMDD.pmtiles`; the build list
    is untrusted.
-   **User-Agent:** a generic `ALPHA-basemap/1.0` is sent; the CDN
    refuses Python's default. Nothing personal goes into it.
-   **pmtiles:** imported only in `alpha.basemap`.
-   **Tests:** the architecture test enforces both rules. Tests patch
    `urlopen` or use a synthetic archive with leaf directories, so they
    never use the network.

**Privacy:**
-   The requested byte ranges tell the server which tiles are wanted:
    areas of about 10 × 7 km around the tracks, at all zooms. The tracks
    themselves are never sent.
-   This is the same trade-off as `get-tiles --for-tracks` (ADR-013),
    stated in the plan before anything is contacted.

## Alternatives

-   **The `pmtiles` command-line tool (`pmtiles extract`).** It does the
    same, but it is a separate Go binary to install, and the plan, limits,
    and checks would be outside ALPHA.
-   **Ready-made regional extracts** (e.g. a Bavaria file). Larger
    (hundreds of MB), and they cover areas the owner never visits.
-   **Online OpenStreetMap tiles.** Rejected by the owner (ADR-022).

## Evidence (first run, 2026-11-28)

48 tracks in two profiles (`default` and the synthetic `dev`, which lies
on the same paths) became 2 areas:

| Build | Tiles (z0–15) | Download | Requests | Index read | Time |
|---|---|---|---|---|---|
| 20261127, basemap 4.15.2 | 2,116 | 14.0 MB | 67 | 1.6 MB | 80 s |

The extract reads back as MVT/gzip, zoom 0–15, with the source's
attribution and metadata. The page serves it with range requests
(HTTP 206).

## Consequences

-   A new track far from the others shows only a coarse map there until
    `alpha get-map --yes` is run again.
-   Map data ages; a new run replaces the file with a newer build.
-   The basemap style (`@protomaps/basemaps` 5.7.2, ADR-022) must match
    the build's basemap schema version (4.x). A major schema change
    needs a style update through `scripts/vendor_map_assets.py`.
