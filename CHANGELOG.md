# Changelog

Versions of the `alpha-gpx` package. The algorithm, report format, and
database schema have their own versions (DATA_MODEL.md); they are listed
with each release.

## Unreleased

-   **UX review (17.6), three independent reviews (trips, sheets, export):**
    -   `alpha <command> --help` crashed for every command with analysis
        options (a `%` in a help text); fixed and tested for all commands.
    -   Export: `trips.csv` (one row per trip day); `tracks.csv` columns
        `warning_count`, `values_missing_reason` (were `warnings`, `note`)
        and `recording_gap_s`; `--out` refuses a file and a folder of
        other files, and `--force` replaces an earlier export's reports;
        the link is at the top of Progress and says the file holds your
        names, dates, and notes. Report format `42`.
    -   Trips: the sheet carries every caveat, the synthetic-data label,
        the elevation series, a notes box, and the disclaimer; totals say
        "estimated over n days"; a missing DEM series is a short note
        with a link; "1:56 h faster" instead of a signed time; activities
        by date; focus stays after an edit; errors next to their form;
        removing a day asks first.
    -   Sheets: no heading alone at a page end, no screen link or marker
        on paper, recording gaps shown so elapsed time adds up, the
        estimate range on its own line, "this activity" in the climb
        table; German "Begehung" instead of "Gang".
-   **Activity sheet (17.5):** "Printable sheet" now also on an
    activity: your notes, distance, ascent, elapsed, moving, and stopped
    time, the profile, the climb sections with the other walks up them,
    pacing, the followed plan against what you walked (per point, open
    for paper), and the stored weather. Nothing is looked up or
    calculated for it.
-   **Trips on the page (17.4):** a "Trips" view: create a trip, choose
    each day's planned route and activity, set start times, reorder or
    remove days, and see each day's estimate, end time, sunset, and what
    you walked, with totals; a printable trip sheet with a block per day.
    In German the view is "Mehrtagestouren".
-   **Trips (17.3, ADR-042):** a hike of several days as an ordered list
    of days, each with a planned route, an activity, or both: `alpha trip
    create/add/show/…` and `/trips`. Every day is estimated on its own
    with the same speeds; dates, start and end times, and daylight per
    day; totals; each day's plan beside its activity. Database schema `8`
    (new tables `trips` and `trip_days`, upgraded automatically after a
    backup); report format `41`.
-   **Data export (17.2):** `alpha export-data --out DIR` (or `.zip`) and
    "Download all values" on Progress: one CSV row per track with your
    notes and its values, each track's JSON report, and a manifest with
    the versions; no coordinates or places (report format `40`).

## 0.3.0 --- 2026-12-09

Phases 13 to 16: easier data and clearer feedback, planning a hike,
repeated routes, pacing and round trips, the same climb, and FIT files.
Algorithm `0.3.0` (unchanged), report format `39` (from `24`; mostly added
fields and reports, see DATA_MODEL.md for each version; format `37`
also counts time differences of 15 min or more as material, and `39`
adds the value `fit` to `gpx_element`), database schema `7`. A
database from 0.2.0 (schema 6) is upgraded automatically on first use,
after a copy in `backups/` (`alpha-…-before-schema-7.db`); the upgrade
only adds the table `plan_returns`. Rehearsed on a 0.2.0 database with
notes and weather: tracks, notes, and weather are kept.

-   **UX review (16.5):** the import button says "Import…" and the
    welcome text names FIT; the climb table's columns say "Elapsed" and
    "m/h (elapsed)" (stops included, unlike the walks' moving time); a
    walk beyond chance says so in words; numbers in sideways-scrolling
    tables no longer wrap on a phone.
-   **FIT import (16.4):** FIT activity files from watches are imported
    like GPX (`alpha import`, folders, Strava and Garmin archives, the
    page): position, elevation, and time only; timer pauses split the
    track; damaged files are refused. ALPHA's own reader, no new
    dependency (ADR-041; report format `39`).
-   **Climb performance (16.3):** every walk up the same climb, on any
    activity: moving and elapsed time, m/h, speed factor, and the
    difference to this track's time, marked beyond 0.91–1.10. `alpha
    climbs ID`, `GET /tracks/{id}/climbs`, an "Other walks" column with
    the walks under the climb table, and "Climbs walked more than once"
    on Progress (report format `38`).
-   **The same climb (16.2):** uphill climb sections are matched by shape
    across all activities, whatever route they were part of (ADR-040;
    shown in 16.3). Same-line groups are computed faster, with the same
    results.
-   **Page fixes (16.1):** on a phone, a track's details come first and
    the list opens from "Track list"; screen-reader labels and the map's
    zoom buttons are German on the German page; Compare counts times 15
    min or more apart as a large difference; the walks of a line say where
    a walk began ("started at km 4.5 of this line"), and the Compare map
    marks start (dot) and end (ring); the printable sheet has shorter
    notes (report format `37`).
-   **Planning views reviewed (15.12):** start time, date, breaks, and the
    choice of speeds re-estimate at once on the Scenarios tab; the form
    is in two rows and hides the speed fields with personal speeds;
    fitted rates are rounded; a plan's overview shows one "Times" tile
    linking to the estimates; time cells and Compare's per-point table
    fit a phone; the sheet's GPX links share one row.
-   **Elevation along the way (15.11):** the Scenarios tab ("Elevation
    along the way", folded), the printable sheet, and `alpha scenarios`
    show the distance and estimated moving time in each 500 m height
    band, and the longest climbs without a descent of more than 50 m
    (report format `36`, ADR-039).
-   **Plan against activity per point (15.10):** comparing a plan with an
    activity (`alpha compare`, Compare on the page) now shows, at each
    point of the plan's timeline (tops, bottoms, turnaround, end), the
    estimated moving time beside the recorded moving and elapsed time to
    where the activity passed it, or "not passed" (report format `36`,
    ADR-038).
-   **Daylight (15.9):** with a start time or a date (`alpha scenarios ID
    --start 10:00 --date 2026-12-20`, "Date" on the Scenarios tab and the
    sheet), civil dawn, sunrise, sunset, and civil dusk at the route's
    start, computed offline in this computer's time zone; timeline points
    after sunset are tagged (report format `36`, ADR-037).
-   **Start time (15.8):** a start time (`alpha scenarios ID --start
    10:00`, "Start time" on the Scenarios tab and the printable sheet)
    adds estimated clock times to the timeline and the estimated end;
    breaks are spread in proportion to the moving time. `alpha export-plan
    --start 10:00 [--break-min 45]` names the waypoints with clock times
    (report format `36`, ADR-036).
-   **Snow or ice (15.7):** in the context factors, snow and ice count as
    one note, "snow or ice"; still descriptive and gated (ADR-030).
-   **Way back of a plan (15.5, 15.6):** a one-way planned route can come
    back the same way (`alpha edit ID --return same`) or by another
    planned route (`--return ID`), chosen by you; "Way back" on the page.
    Values, timeline ("turnaround", "back at the start"), estimates,
    Compare, the sheet, the map, and the GPX export cover the whole hike;
    each leg's own values are shown too. A gap between two plans is not
    counted. Database schema `7` (new table `plan_returns`, upgraded
    automatically after a backup), report format `36` (ADR-035).
-   **Phase 15 UX review:** two independent reviewer agents worked
    through the Phase 15 features on demo data (English at 1400 px,
    German at 900 px in dark mode). Changes from their findings:
    -   **Walk comparison:** a speed factor for every walk; the difference
        to this activity in words ("4 min slower") and computed from the
        times as shown; bold when outside the range chance alone gives.
        "0:00 h" instead of "–" for no time outside. The name column stays
        in view while the table scrolls sideways, and stretch headers take
        two short lines. An empty result shows only its message. The
        comparison stays open for a track and has an address
        (`#/track/ID/overview/walks`).
    -   **Pacing:** a line saying whether last against first is within the
        range chance alone gives; readable chart labels and a "×1
        standard" line.
    -   **Plans:** each suggested activity shows its direction. One linked
        to another plan offers "Move link here from #N" and asks first. A
        confirmation follows each link, and the activities linked to the
        plan are listed.
    -   **Progress:** "Linked to the same plan", named by the plan; same-line
        groups named after their first walk, with "Compare these walks".
    -   Notes without internal references, "×" for factors, and German
        wording ("Teil", "Pausenzeit", "Gehzeit").
    -   Report format `35`.
-   **Activities that follow a plan (15.4):** a planned route's page lists
    the stored activities that seem to have followed it, with "Link" for
    each. The command is `alpha suggest-activities PLAN [--json]`, and the
    API is `GET /tracks/{id}/activity-suggestions` (report format `34`).
    It is the reverse of the 13.3 suggestion, with the same 60 % both ways.
    Nothing is linked automatically.
-   **Walks of the same line (15.3):** `alpha same-line ID [--stretches
    N]`, `GET /tracks/{id}/same-line`, and "Walks of this line" on an
    activity's Overview put the activities that follow its line side by
    side. Each walk is aligned to the line bin by bin, the same way or
    the other way round, begun anywhere on a loop. Per stretch it shows
    the moving and not-moving time, how much of the stretch was covered,
    the speed factor for the walk's direction, and for walks the same way
    the difference to this activity. Time off the line counts as outside.
    Descriptive only, with its synthetic noise floor stated (about
    0.90–1.12 per stretch; ADR-034; report format `33`).
    `scripts/eval_line_comparison.py` measures it.
-   **Pacing (15.2):** `alpha pacing ID [--parts N]`, `GET
    /tracks/{id}/pacing`, and an activity's Overview show where the time
    went: moving and not-moving time, speed, and vertical rate per gradient
    band, and the hike in equal parts, each against the DIN 33466 standard
    for its own terrain, with the last part against the first. Descriptive
    only, with its synthetic noise floor stated (about 0.82–1.07; ADR-033).
    The analysis is unchanged (report format `32`).
    `scripts/synthetic_hikes.py --fatigue F` writes hikes with a known
    slowdown; `scripts/eval_pacing.py` measures the ratio against it.
-   **Same line, by shape (15.1):** Progress (`alpha progress`, the page)
    groups activities that follow the same line, linked to a plan or not,
    with the direction of each walk (same way, other way round, unclear).
    Each member follows every other by at least 80 %, which is provisional
    and was checked on synthetic walks (ADR-032). Calculated and
    descriptive: the personal models still group routes by the linked plan
    (report format `31`). `scripts/synthetic_hikes.py --invented
    --variants ...` walks each invented loop several ways.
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
