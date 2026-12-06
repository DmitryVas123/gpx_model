# Changelog

Versions of the `alpha-gpx` package. The algorithm, report format, and
database schema have their own versions (DATA_MODEL.md); they are listed
with each release.

## Unreleased

-   **Planning views reviewed (15.8):** start time, date, breaks, and the
    choice of speeds re-estimate at once on the Scenarios tab; the form
    is in two rows and hides the speed fields with personal speeds;
    fitted rates are rounded; a plan's overview shows one "Times" tile
    linking to the estimates; time cells and Compare's per-point table
    fit a phone; the sheet's GPX links share one row.
-   **Elevation along the way (15.7):** the Scenarios tab ("Elevation
    along the way", folded), the printable sheet, and `alpha scenarios`
    show the distance and estimated moving time in each 500 m height
    band, and the longest climbs without a descent of more than 50 m
    (report format `35`, ADR-036).
-   **Plan against activity per point (15.6):** comparing a plan with an
    activity (`alpha compare`, Compare on the page) now shows, at each
    point of the plan's timeline (tops, bottoms, turnaround, end), the
    estimated moving time beside the recorded moving and elapsed time to
    where the activity passed it, or "not passed" (report format `34`,
    ADR-035).
-   **Daylight (15.5):** with a start time or a date (`alpha scenarios ID
    --start 10:00 --date 2026-12-20`, "Date" on the Scenarios tab and the
    sheet), civil dawn, sunrise, sunset, and civil dusk at the route's
    start, computed offline in this computer's time zone; timeline points
    after sunset are tagged (report format `33`, ADR-034).
-   **Start time (15.4):** a start time (`alpha scenarios ID --start
    10:00`, "Start time" on the Scenarios tab and the printable sheet)
    adds estimated clock times to the timeline and the estimated end;
    breaks are spread in proportion to the moving time. `alpha export-plan
    --start 10:00 [--break-min 45]` names the waypoints with clock times
    (report format `32`, ADR-033).
-   **Snow or ice (15.3):** in the context factors, snow and ice count as
    one note, "snow or ice"; still descriptive and gated (ADR-030).
-   **Way back of a plan (15.1, 15.2):** a one-way planned route can come
    back the same way (`alpha edit ID --return same`) or by another
    planned route (`--return ID`), chosen by you; "Way back" on the page.
    Values, timeline ("turnaround", "back at the start"), estimates,
    Compare, the sheet, the map, and the GPX export cover the whole hike;
    each leg's own values are shown too. A gap between two plans is not
    counted. Database schema `7` (new table `plan_returns`, upgraded
    automatically after a backup), report format `31` (ADR-032).
-   **Plan as GPX with times (14.5):** `alpha export-plan ID --out FILE`
    and the page's download links (Scenarios tab, printable sheet) write
    a planned route with a waypoint at each timeline point, named with
    the estimated moving time ("Top of climb 1, about 2:25 h"), DIN or
    personal speeds. The file contains the route's coordinates; ADR-031
    extends ADR-022 for this export only.
-   **Printable plan sheet (14.4):** a planned route's header links to a
    sheet with the profile, climb sections, path types, estimated moving
    times (DIN and personal, with ranges), the timeline, and space for
    notes, on one printed page (print styles; save as PDF from the
    browser). No new report: the page combines existing endpoints.
-   **Routes side by side (14.3):** `alpha alternatives 1 2 5` and the
    page's "Routes side by side" put two to four routes in one table
    (size, steepness, climbs, estimated time, path types), not ranked
    (report format `30`).
-   **Plan against activity (14.2):** comparing a planned route with an
    activity shows the recorded moving time beside the plan's estimate
    (DIN and personal speeds, with ranges), in Compare and `alpha compare`
    (report format `29`).
-   **Timeline (14.1):** every estimate shows the moving time from the
    start to the top of each climb, the bottom of each descent, the
    highest point, and the end, per scenario (report format `28`).
-   **From the second UX review (13.7):** delete a GPX file from the
    track header (showing its tracks first); likely duplicates named in
    "What would help"; time and m/h per climb section (report format
    `27`); the terrain-model fallback on Compare; plain warning labels and
    German warning texts; ZIPs accepted in the file picker; links in the
    import notice; Reword can be cancelled; compact Edit mode; clearer
    Scenarios and weather wording.
-   **Local model health (13.6):** clearer messages when Ollama's GPU
    backend or model process fails (restart Ollama or the computer);
    `alpha model-status` and "Check local model" on the page show whether
    Ollama runs, the model is installed, and loaded on the GPU.
-   **What to check (13.5):** `alpha check` and the page's "Check data"
    list guessed kinds, likely duplicates, and missing data, with GPS
    recording notes kept apart; "What would help" on Personal speeds says
    how many routes and noted activities each model and note still needs.
    Duplicate detection now also finds duplicates of tracks whose kind was
    edited.
-   **Several at once (13.4):** `alpha edit 3 4 5 --effort normal
    --add-conditions mud` (all tracks checked first; `--add-…` keeps the
    notes each activity has); on the page, tick rows in the list's Edit
    mode and apply an effort and notes; a "not noted yet" list filter.
-   **Suggested plan (13.3):** for an activity without a linked plan, ALPHA
    compares its line with the stored plans and suggests the best match
    (`alpha suggest-plan ID`, the track header's "Link to #N"); nothing
    is linked automatically. Report format `25`.
-   **Export archives (13.2):** `alpha import export.zip` imports the GPX
    files of a Strava or Garmin data export in place (also gzipped and in
    nested ZIPs), with size limits; FIT and TCX files are counted.
-   **Import (13.1):** `alpha import` takes folders (every `*.gpx` inside)
    and ends with one summary; a new activity that starts within 2 minutes
    of a stored one with about the same length is flagged as a likely
    duplicate (CLI, `POST /files` `likely_duplicates`, the page's import
    summary). Nothing is merged or dropped.
-   **Backups:** `alpha backup` copies a profile's database (SQLite online
    backup, also while `alpha serve` runs) and its original GPX files into
    `backups/`; `--all`, `--list`, and `--restore NAME --yes` (the current
    database is copied first). A schema upgrade now copies the database
    before it changes anything.
-   **Page, from an independent UX review** (a reviewer agent on demo
    data, 10 tasks):
    -   a one-line introduction until dismissed; "Observed" in the about
        text;
    -   a missing terrain model for a track offers "use recorded" or the
        Elevation tab instead of an error code; error codes are no longer
        shown;
    -   Compare opens on the latest plan and its activity, with a one-line
        summary; the "large difference" hint only when something is
        flagged;
    -   "saved" after a note; notes in the list rows;
    -   Reword keeps the template visible while the model works;
    -   server notes, scenario names, and the explanation boundary in
        German; a note that ALPHA's own explanations are English;
    -   wording: "normal effort or no effort set", "N routes (needs M)",
        plurals, the minus sign, % on gradient bands, "steepest 50 m",
        weather "hourly values" and "Cancel: nothing is sent", the
        overview's gradient legend, units that do not wrap;
    -   terminal commands for the map, OSM, and DEM with one sentence of
        why and a copy button; no path requests (and no logged errors)
        without OSM data (`/health` reports `osm_data`).

## 0.2.0 --- 2026-12-05

Phase 12, activity context. Algorithm `0.3.0` (unchanged), report format
`24`, database schema `6`. A database from 0.1.0 (schema 4) is upgraded
automatically on first use: the upgrades only add tables (`track_tags`,
`track_weather`); back it up first.

-   **Conditions and equipment** (12.1, ADR-028): the user's notes from
    fixed lists, in `alpha edit`, `PATCH /tracks/{id}`, and as chips on
    the page. Schema 5 adds the `track_tags` table automatically.
-   **Season and highlighting** (12.2): the meteorological season of each
    dated track; Progress colours by effort or season and highlights a
    season, condition, or equipment; Compare and the list show the notes.
-   **Notes in explanations:** the track and comparison explanations name
    the season and notes in a fixed caveat; a model never sees them.
-   **Weather of a past activity** (12.3, ADR-029): `alpha weather ID
    --yes` and "Look up weather…" on the page ask the Open-Meteo archive
    (a location on a 0.1° grid and the dates); schema 6 adds
    `track_weather` automatically.
-   **Context factors** (12.4, ADR-030): pace with / without each note,
    fitted on top of the personal speed factor once a note has 8
    activities on 5 routes (gates from `scripts/simulate_context.py`);
    `synthetic_hikes.py --note` for the `dev` profile.

## 0.1.0 --- 2026-12-04

The first release: Phases 0--11 of [MVP_ROADMAP.md](MVP_ROADMAP.md).
Algorithm `0.3.0`, report format `20`, database schema `4`.

-   **Analysis** (Phases 0--2): GPX tracks and routes, quality warnings,
    distance, ascent, profile bins, time metrics, climb sections, a
    versioned and parameterised `analyse()`.
-   **Storage and comparison** (Phase 3): SQLite, original files by hash,
    cached analyses, `import`, `list`, `show`, `edit`, `delete`,
    `compare`.
-   **Duration scenarios** (Phase 4): DIN 33466 with assumptions that carry
    their source, ranges, and observed times.
-   **API and page** (Phase 5): FastAPI, a local page, `alpha serve`.
-   **Terrain** (Phase 6): Copernicus GLO-30 and Bavaria DGM1, analysis on
    DEM elevation, elevation check, drift warning, terrain slope.
-   **Personal speeds** (Phase 7): a fitted speed multiplier and
    flat/vertical factors, validated by route; effort annotations;
    simulation studies, trend checks, and extrapolation flags.
-   **Explanations** (Phase 8): templates, optionally reworded by a local
    Ollama model and validated against the report; English and German.
-   **Offline map** (Phase 9) and **path type and surface** from
    OpenStreetMap (Phase 10).
-   **Page redesign and progress** (Phase 11): list and details with tabs,
    English and German, a progress view, charts, drag and drop, list
    editing, small profiles in the list, a light/dark switch.
-   **Housekeeping:** the test client uses `httpx2`; dependencies are on
    their current patch versions.
