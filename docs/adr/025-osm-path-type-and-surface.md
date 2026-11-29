# ADR-025: Path type and surface from a local OpenStreetMap extract

**Status:** Accepted
**Date:** 2026-11-28
**Code:** `alpha.domain.paths`, `alpha.osm` (`regions`, `geofabrik`,
`reader`), `alpha.application.paths`, `alpha get-osm`, `alpha paths`,
`GET /tracks/{id}/paths`

## Context

Phase 10 adds "what the path is made of". The owner chose:
-   path type and surface only, with no trail grade;
-   data from a local OSM extract rather than a public API, so that no
    server learns where the tracks are.

OpenStreetMap tags paths with `highway` (path, footway, track, road
types), `surface`, and `tracktype`. It also has difficulty tags
(`sac_scale`, `trail_visibility`). Those are deliberately not used:
ALPHA does not rate routes.

## Decision

**Data: Geofabrik regional extracts.**

-   `alpha get-osm` without `--yes` contacts nothing. It shows the areas
    (every track of every profile, 500 m around it, overlaps joined) and
    what happens next.
-   With `--yes`:
    1.  It reads Geofabrik's region index (`index-v1.json`).
    2.  For each sample point of each area, it takes the region with the
        smallest outline that contains the point. Regions overlap: `alps`
        and `dach` span countries.
    3.  It prints the regions and sizes, and stops above `--max-mb`
        (default 1000).
    4.  It downloads each file whole and checks it against the MD5 that
        Geofabrik publishes next to it. A file that does not verify
        replaces nothing.
-   `--regions ID,…` names the regions instead (Geofabrik ids).
-   **Untrusted index:** only `https://download.geofabrik.de/…/*.osm.pbf`
    entries are used, and file names must match `name-latest.osm.pbf`.
-   **User-Agent:** a generic `ALPHA-osm/1.0`.
-   **Privacy:** Geofabrik learns which regions are downloaded, never the
    tracks.

**Cache.**
-   pyosmium (`osmium`, BSD-2) reads the files once. It keeps only ways
    with a `highway` tag that have a node inside the areas.
-   For each way only `highway`, `surface`, and `tracktype` are stored.
-   The result is `data/local/osm/paths.npz` (segment columns) plus
    `paths.json` (tags, region outlines for coverage, MD5s, date).
-   Like the terrain tiles and the basemap, it is shared by all profiles.
-   The region files stay in `osm/files/` for a later rebuild.

**Matching (`alpha.domain.paths`, pure).**
-   Each 50 m profile bin's midpoint is matched to the nearest way segment
    within `PathParams.max_distance_m` (default 15 m), in local metres.
-   A bin is `matched`, `unmatched` (covered, but no way near: off-trail
    or missing in OSM), or `not_covered` (outside the regions read).
-   Categories: path (path, footway, bridleway), steps, track, cycleway,
    road (residential to trunk), other.
-   Surface groups: paved, unpaved, unknown. The raw `surface` tag is
    reported as mapped.

**Parameters.** `PathParams` stays outside `AnalysisParams`, like
`DriftParams`. The path report is separate, so analyses, their hashes,
and golden outputs do not change.

**Output:** `alpha paths ID [--json] [--max-distance-m]` and
`GET /tracks/{id}/paths` (409 `OSM_DATA_MISSING` without data). Later
(2026-11-28): `alpha paths A B` and `GET /comparisons/paths` compare two
tracks, with shares of each track's whole length.
-   Contents: totals, per climb section, and per bin.
-   Labelled "as mapped by OpenStreetMap contributors; not a difficulty or
    safety rating", with the ODbL attribution.
-   No coordinates (ADR-022).

## Evidence (first run, 2026-11-28)

-   **Region choice:** for the owner's tracks the automatic rule picks
    three regions, 1.33 GB in total. Region names are not given here:
    they would locate personal hikes. As agreed with the owner, only one
    region, a Bavarian district, was tested (`--regions`): 128.7 MB, MD5
    verified.
-   **Time:** download, check, and reading took 23 s.
-   **Cache:** 3,848 ways (38,464 segments) were kept; the cache is under
    1 MB.

Activities A–E (inside region 1) were matched over 98–99 % of their
distance:

| Distance from bin midpoint to matched way (1,544 bins) | |
|---|---|
| median | 1.8 m |
| 90 % | 4.9 m |
| 99 % | 9.9 m |

| `max_distance_m` | 5 m | 10 m | 15 m | 25 m |
|---|---|---|---|---|
| Matched share of covered distance (median, A–F) | 88.1 % | 97.6 % | **98.6 %** | 99.9 % |

The default of 15 m keeps almost all real matches without reaching to
parallel ways.

-   **Activity F:** 4.29 km of it lies in region 2, which was not
    downloaded. It is reported as `not_covered`, not as off-trail.
-   **Activity G:** it lies in region 3 and is entirely `not_covered`.

## Alternatives

-   **Overpass API on request:** nothing to download, but the server
    learns each track's area. Rejected by the owner.
-   **Paths from the basemap file (ADR-023):** the Protomaps schema has
    path kinds but not surface or tracktype reliably.
-   **Storing results per analysis:** the report is computed in
    milliseconds from the cache, so nothing is persisted.

## Consequences

-   New tracks outside the cached areas need `alpha get-osm --yes` again.
    The region files are kept, so only new regions are downloaded.
-   Path type and surface are not used in duration estimates (ADR-005).
    They could become a fitted factor only with enough routes on varied
    surfaces, validated like ADR-017.
-   **Explanation (2026-11-28):** `alpha explain paths ID` and
    `GET /tracks/{id}/explanation?topic=paths`.
    -   It states the mapped and unmatched distance, by type and surface,
        and the longest climb's main way type.
    -   A fixed caveat says that it is what OSM contributors mapped, not a
        rating.
    -   There are ten attacks; see ADR-020.
-   **Still open in Phase 10:** colouring the map by path type (the page,
    ADR-022).
