# ADR-031: A planned route as GPX with estimated times

**Status:** Accepted
**Date:** 2026-12-05
**Code:** `alpha.application.export` (`export_plan`), `alpha.gpx.writer`
(`write_gpx`), `alpha.domain.geometry.positions_at`, `alpha export-plan`,
`GET /tracks/{id}/export.gpx`, `js/scenarios.js` (`gpxLink`), `js/sheet.js`

## Context

Phase 14 helps plan a hike. Its last step (14.5) is to take the plan's
estimated times out on the hike, on a watch or in a phone app. Those
devices read GPX; waypoints named with a time ("Top of climb 2, about
2:40 h") show up along the route without any other software.

A GPX file is coordinates. ADR-022 lets coordinates leave the backend
only through `GET /tracks/{id}/geometry`, for the local map, and says
that no CLI command prints geometry. The export needs an exception.

Options considered:

-   **Times only, no file** (keep the printed sheet of 14.4): a watch
    cannot use it.
-   **Waypoints only** (a GPX with the timeline points, without the
    route): still coordinates, and less useful than the route itself,
    which the user already has.
-   **The route with waypoints** (chosen): one file to load instead of
    the original.

## Decision

-   **What is exported:** a **planned route** (kind `planned`) as GPX
    1.1: one `<trk>` with a `<trkseg>` per source segment, the points as
    read (recorded elevation; no timestamps: estimated times are not
    clock times), and a `<wpt>` for each timeline point after the start
    (14.1): the top of each climb, the bottom of each descent, the
    highest point, and the end.
-   **Waypoint text:** the name has the baseline moving time from the
    start, rounded to 5 minutes; the description has it to the minute,
    the faster-slower range, the assumptions (DIN 33466 standard or
    fitted personal speeds), the distance, and "An estimate, not a
    schedule". The file's description says ALPHA does not assess
    conditions, difficulty, or safety. English only.
-   **Position:** `positions_at` finds the place at the timeline's
    distance on the profile axis (the jitter-filtered distance, ADR-010),
    interpolated between the two neighbouring points.
-   **Coordinates, only on request:**
    -   `alpha export-plan ID --out FILE` writes the file (never to
        standard output) and refuses to overwrite without `--force`. It
        prints the waypoint names and descriptions, never coordinates,
        and says that the file contains them.
    -   `GET /tracks/{id}/export.gpx` returns it as a download
        (`Content-Disposition: attachment`), for the page's links in the
        Scenarios tab and on the printable sheet.
    -   Neither logs coordinates. The test that searches every other
        response and the log for a track's coordinates also requests the
        export and checks the log.
-   **No silent fallback:** personal speeds that are not fitted give an
    error (409 `BASELINE_NOT_FITTED`), as for scenarios (ADR-019). A
    track that is not a planned route gives 409 `INVALID_EDIT`.

## Consequences

-   ADR-022's rule becomes: coordinates leave the backend through
    `/geometry` for the local map, and in a GPX export the user asks for;
    never in a report, CLI output, log, explanation, or prompt.
    CLAUDE.md and ARCHITECTURE.md say so.
-   gpxpy now also writes, still only inside `alpha.gpx`.
-   An exported file is like the original GPX: where it goes is the
    user's decision. The CLI and the page say that it contains the
    route's coordinates.
-   Activities are not exported: their recorded times are already in
    their own file.
