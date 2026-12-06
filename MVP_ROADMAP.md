# ALPHA --- Roadmap and Status

## Delivery strategy

-   Build a tested, deterministic analysis core first; add storage,
    interfaces, models, and AI only on top of it, one phase at a time.
-   Phase exit criteria matter more than dates. A phase is done when its
    criteria are met and documented, not when its task list is empty.
-   Infrastructure waits for a measured need (Phase 9).

## Current state (2026-12-06)

| Phase | Status | Delivered | ADRs |
|---|---|---|---|
| 0 Foundation | ✅ | Package, tooling, `.gitignore`, architecture tests | 001, 008 |
| 1 GPX reading and quality | ✅ | `Track`, GPX reader (`<trk>`, `<rte>`, encodings), heuristics, quality warnings, `alpha inspect` | 008 |
| 2 Deterministic analysis | ✅ | Distance, ascent, profile bins, time metrics, climb sections, versioned `analyse()`, JSON report, `alpha analyse` | 004, 007, 009, 010 |
| 3 Persistence and comparison | ✅ | SQLite, original files by hash, cached analyses, `import/list/show/edit/delete`, `compare` | 002 |
| 4 Scenario engine | ✅ | DIN 33466 method registry, assumptions with source, ranges, observed times | 005 |
| 5 API and minimal UI | ✅ | FastAPI, error format, request log, local page, `alpha serve` (**MVP complete**) | 011 |
| 6 Terrain enrichment | ✅ | Copernicus GLO-30 and Bavaria DGM1, analysis on DEM elevation, elevation check, drift warning, terrain slope | 012–015 |
| 7 Personal performance baseline | ✅ | `alpha.modelling`: speed multiplier and flat/vertical factors, route-grouped validation, effort annotation, `--personal` scenarios; later: simulation studies, trend checks, extrapolation flags | 016–019, 021, 024 |
| 8 AI explanation layer | ✅ | Template explanations (scenarios, elevation, baseline, comparison, paths); local Ollama model rewording with validation, English and German; CLI, API, page | 020 |
| 9 Offline map view | ✅ | Map with tracks coloured by gradient, linked to the profile, plan vs activity; offline basemap (`alpha get-map`); optional: hillshade | 022, 023 |
| 10 Route section details | ✅ | Path type and surface per climb section from a local OSM extract (`get-osm`, `paths`, `explain paths`); on the page: map coloured by path type or surface, per-climb shares, plan vs activity (`paths A B`) | 025 |
| 11 Page redesign and progress view | ✅ | List + detail page with tabs and addresses, English/German, progress view (speed by date, months, repeated routes, bests), infographics, drag and drop, list editing; `alpha progress` | 026, 027 |
| 12 Activity context | ✅ | Conditions and equipment notes, season, Progress colouring and highlighting, notes in explanations (caveats), archived weather on request (`alpha weather`), context factors with a simulation study | 028–030 |
| 13 Easier data, clearer feedback | ✅ | Folder and export-archive import, likely duplicates, plan suggestions, editing many at once, data check and "what would help", local model status, `alpha backup`, two independent UX reviews | — |
| 14 Planning a hike | ✅ | Timeline per planned route, plan against activity in Compare, routes side by side, printable sheet, plan as GPX with times (`export-plan`) | 031 |
| 15 Round trips and winter conditions | ✅ | Way back of a plan (the same way or another plan), snow or ice as one context note, clock times from a start time, daylight at the start, plan against activity per point, elevation along the way, UX review of the planning views | 030, 032–036 |

Release `0.2.0` (CHANGELOG.md); Phases 13 to 15 are unreleased.
Versions: algorithm `0.3.0`, report format `35`, database schema `7`.
The test suite has about 1,525 tests, including architecture rules,
golden outputs, and the adversarial explanation set.

Reference data:
-   two planned routes (mapy.com) and seven recorded activities
    (Strava), all in `data/local/`, as no real GPX is shared. Five
    activities are normal effort and two are marked hard;
-   COP30 for all of them and DGM1 for the Bavarian ones
    (DATA_MODEL.md §3).

Since Phase 8:
-   local profiles and a synthetic `dev` profile with generated hikes of
    known pace (ADR-021);
-   two simulation studies of the speed models (ADR-021, and
    misspecification in ADR-024). They led to trend checks in
    `alpha baseline` and extrapolation flags on personal estimates;
-   the offline map (ADR-022, ADR-023);
-   path type and surface from OpenStreetMap (ADR-025);
-   the redesigned page with a progress view, in English and German
    (ADR-026, ADR-027).

Phase 12, activity context, is merged and released as `0.2.0`: notes
(conditions, equipment), season, archived weather on request, and context
factors (ADR-028 to ADR-030). Since then: `alpha backup` (database and
original GPX files per profile; a copy before every schema upgrade), and
the fixes from an independent UX review of the page (CHANGELOG.md).
Phase 13 (easier data, clearer feedback) is merged (PR #10), and Phase 14
(planning a hike) too (PR #11). Phase 15 (round trips and winter
conditions) is complete on the branch `ph-15` (15.1 to 15.8), not yet
merged. Phase 16 will cover other parts of the page.

## Open items

### Needs data or the owner's input

-   **More normal-effort routes.** Three more activate the flat/vertical
    model (8 routes, ADR-017). Steep normal-effort hikes help most: in
    the simulation two steep routes among 8 did as much for steep
    predictions as 12 more similar routes (ADR-021). If real hiking does
    not follow DIN, steep routes absent from the fit are mispredicted by
    11–19 %; long ones are the only way to see fatigue (ADR-024).
-   **Fatigue term (ADR-024, proposal 3):** only if long normal-effort
    hikes show a length trend in `alpha baseline`. The trend checks and
    extrapolation flags are in place.
-   **Moving threshold for speed fits: checked, unchanged.** On real
    hikes, only 0–5 min of climbing per hike is at 0.15–0.3 m/s; that
    band is mostly rests. Recheck if very steep normal-effort hikes are
    added (ADR-021).
-   **One-way routes.** Separate ascent and descent rates need several;
    today they share one factor (ADR-017).
-   **An explicit effort factor** needs about three hard and five normal
    efforts on varied terrain (ADR-018).
-   **Strava reference values** (distance, moving time, gain) for
    activities 3–7. The distance and moving-time rules are calibrated on
    two activities from one device (ADR-007, ADR-010).

### Optional improvements

-   **UX ideas from the Phase 11 review (2026-11-29):**
    -   Done (2026-11-29): Scenarios show the estimated moving-time
        range with the recorded moving times marked; Personal speeds
        show the factor with both 95 % ranges and the fitted activities
        on a line, and each model's route requirement as a progress bar.
    -   Done (2026-11-29): the tagline moved into an "About" popover in
        the header; icons (ALPHA's own inline SVG, `js/icons.js`) on
        navigation, tabs, and buttons; a readout at the profile cursor
        (km · elevation · gradient); a compact profile under the track
        header on every tab but the map; "Year in numbers" cards on
        Progress (`years` in the progress report, format 19).
    -   Done (2026-11-29): a small elevation profile on every row of the
        track list (`GET /previews`, format 20; at least 300 m of height
        range, so flat walks look flat); a light / dark switch in the
        header (automatic, light, dark; kept in the browser).
    -   Translate ALPHA's own notes, warnings, and scenario labels
        (server texts) for the German page.
    -   Narrow windows (below about 800 px): the header and the detail
        overflow, and chart labels get small. Low priority while ALPHA
        runs on a laptop.
    -   Repeated routes by shape, for activities not linked to a plan
        (needs thresholds and validation, ADR-026).
-   Map: hillshade from the stored terrain tiles (Phase 9, optional).
    Needs a browser check.
-   Ollama's GPU backend fails now and then with a CUDA error. ALPHA then
    runs on the CPU, slower (45 s instead of 25 s per explanation), and
    says so. Restarting Ollama usually helps. If it keeps coming back,
    pin an Ollama version or report it upstream.
-   Revisit provisional thresholds as data grows:
    -   drift 20 m (ADR-014);
    -   baseline gates of 5 and 8 routes (ADR-016, ADR-017);
    -   moving speed 0.3 m/s (ADR-007).

## Phases

### Phase 0 --- Foundation ✅

Package skeleton (`src/alpha/`), `pyproject.toml`, ruff/mypy/pytest,
`.gitignore` for personal data, architecture tests, the exploration
script moved to `scripts/explore.py`.

Exit criteria met: a fresh clone installs and runs the tests; no
personal activity file is tracked by Git.

### Phase 1 --- GPX reading and quality checks ✅

Column-oriented `Track` and enums, GPX reader for `<trk>` (all
`<trkseg>`) and `<rte>` with encoding detection, kind and
elevation-source heuristics marked as inferred, quality warnings
(DATA_MODEL.md §8), synthetic fixtures for the edge cases, and
`alpha inspect`.

Exit criteria met:
-   all reference files load;
-   planned routes are inferred `planned`/`planner_dem`, activities
    `activity` with timestamps;
-   invalid input gives structured errors, never a crash;
-   original bytes are never modified.

### Phase 2 --- Deterministic analysis ✅

-   Geodesic distance with a jitter filter (ADR-010), hysteresis
    ascent (ADR-004), 50 m profile bins and unclipped gradient
    (ADR-009), elapsed/moving/stopped time (ADR-007), climb sections,
    gradient distribution.
-   `analyse(track, params)` with `ALGORITHM_VERSION` and `params_hash`,
    the JSON report, and golden regression outputs.
-   **Calibration** against Strava: distance within 0.3 %, moving time
    within 1 % on both reference activities.

Exit criteria met:
-   every metric has a hand-checked unit test;
-   invariants hold (duplicates, reversal, resampling);
-   byte-identical JSON for the same input;
-   planned routes report time as unknown.

### Phase 3 --- Persistence and comparison ✅

SQLite schema with SQLAlchemy 2, original files stored by SHA-256
(idempotent import), cached analyses, user corrections and plan links,
the comparison of two tracks.

Exit criteria met:
-   data survives restart;
-   re-import is a no-op;
-   Plan 1 vs Activity A shows the distance, ascent,
    gradient-band, and climb differences, with the plan's time unknown.

### Phase 4 --- Scenario engine ✅

DIN 33466 as a registered method; assumptions carry their source
(`user`, `preset`, later `fitted`); a speed-multiplier range; breakdown
and uncertainty notes; observed times of the track or of linked
activities with an implied speed multiplier.

Exit criteria met:
-   slower assumptions never give shorter durations;
-   breaks add exactly their duration;
-   no result without its assumptions;
-   observed times are labelled as observed.

### Phase 5 --- API and minimal UI ✅ (MVP complete)

FastAPI with schemas mirroring `alpha.report`, uniform errors, one
privacy-preserving log line per request, a self-contained local page,
and `alpha serve` on `127.0.0.1`.

Exit criteria met:
-   end-to-end import → analyse → link → compare → scenarios;
-   no business logic in route handlers.

### Phase 6 --- Terrain enrichment ✅

-   **Copernicus GLO-30** via OpenTopography: opt-in, fixed 0.25° tiles
    (the track is never sent), local cache. Sampled every 20 m; stored
    with provenance and attribution (ADR-012).
-   **Bavaria DGM1** from local GeoTIFF tiles, downloadable from the
    portal's metalink and verified tile by tile (ADR-013).
-   Any analysis can run on DEM elevation (`--elevation dem:<id>`), as a
    hashed parameter and never as a fallback.
-   The elevation check reports:
    -   offset and spread;
    -   **drift** (`ELEVATION_DRIFT`, ADR-014);
    -   **terrain slope** in 10° bands (ADR-015).
-   Findings:
    -   Strava's gain equals COP30 sampled every 20 m.
    -   COP30 overstates gain in forest by up to 28 % against DGM1.
    -   One barometer drifted by −40 m on the ascent of Activity A.

Exit criteria met:
-   every DEM-derived value carries its dataset, model type, and
    attribution;
-   downloads only on explicit request;
-   recorded elevation is never modified;
-   findings are pinned by regression tests that skip without personal
    data.

### Phase 7 --- Personal performance baseline ✅

-   `alpha.modelling` is pure fitting on samples; the application layer
    collects them (ADR-016).
-   **Model 1:** one speed multiplier on DIN 33466.
    -   Fitted in log space, one weight per route.
    -   95 % ranges for the average and for a single new hike.
    -   Leave-one-route-out validation.
    -   Gate of 5 routes (ADR-016).
-   **Model 2:** flat and vertical factors, with gates of 8 routes and a
    route mix that varies by ×1.5 (ADR-017).
-   **Effort** is the user's annotation. Fits use normal efforts by
    default, and other efforts are compared with the fit (ADR-018).
-   `--personal` scenarios use the better-validated model. The range is
    the user's own variation, and there is no fallback (ADR-019).
-   **Today:** model 1 is fitted on 5 routes (×1.46, typical error 3 %);
    model 2 waits for 3 more routes.

Exit criteria met:
-   transparent baseline before any ML;
-   route-grouped validation with sample counts and errors;
-   "not enough data" below documented minimums.

ML stays deferred: the transparent models already predict within a few
percent.

### Phase 8 --- AI explanation layer ✅

-   Templates turn each report (scenarios, elevation check, baseline,
    comparison) into facts and statements. They are the default: exact, instant,
    free.
-   `--llm`: a local Ollama model rewords the draft. It is accepted only
    if:
    -   every number and duration matches a fact;
    -   cited facts are stated;
    -   nothing is left out;
    -   forbidden topics are absent.

    Caveats are never reworded. CLI, API, and page.
-   The model sees facts only: no coordinates and no GPX text (ADR-020).

-   **Adversarial hardening (2026-11-27):**
    -   A catalogue of 30 attacks in 6 categories, and
        `scripts/eval_explain.py` (`--templates`, `--attacks`, `--live`,
        comparing models by acceptance and latency).
    -   False acceptance fell from 73 % to 0 % (420 attacks on the
        user's reports).
    -   The language is an allow-list, closing a prompt-injection path
        (ADR-020).
-   **Comparisons and German (2026-11-27):**
    -   41 attacks, including 11 on comparisons (swapped tracks, reversed
        differences, "safer", "easier");
    -   0 of 552 attacks accepted on the user's reports;
    -   live on the GPU: comparisons 12/12 accepted in English and 10/10
        in German, about 27 s each.

Exit criteria met:
-   explains, never calculates;
-   opt-in;
-   structured output referencing metric names;
-   validated against the report.

### Phase 9 --- Offline map view ✅ (2026-11-28)

**Owner's choices:** a map view, used on this laptop only; an offline
map file, no tile server and no account; the map covers the area around
the stored tracks.

-   **Basemap file** ✅ (ADR-023). `alpha get-map [--yes]` cuts a
    PMTiles extract (OpenStreetMap data, Protomaps basemap) around the
    stored tracks plus a margin, like `get-tiles --for-tracks`:
    -   it plans first: area, size, and what the server learns (the box,
        never the tracks);
    -   it stores the file in `data/local/map/`;
    -   ODbL attribution goes on the map.
-   **Map library, vendored.** MapLibre GL JS, the PMTiles reader, and
    the label fonts are committed under `api/static/vendor/`. The page
    still loads nothing from the internet. Licences: BSD-3-Clause and
    OFL.
-   **Track geometry for the page, and only for the page.**
    -   `GET /tracks/{id}/geometry` returns simplified coordinates with
        distance along the track.
    -   Coordinates stay out of the JSON reports, logs, explanations,
        and the model prompt. This changes the "no coordinates" contract
        only for this endpoint (new ADR).
-   **Map ↔ profile.**
    -   Hovering the elevation profile moves a marker on the map, and
        hovering the map moves the profile cursor.
    -   Climb sections are coloured by gradient band.
    -   A comparison shows plan and activity together.
-   **Optional:** hillshade from the stored DGM1 / COP30 tiles.
-   **Exit criteria:**
    -   tracks, climb sections, and plan-vs-activity are visible on an
        offline map;
    -   no network request while the page is used;
    -   no coordinates outside the geometry endpoint (a test checks it);
    -   the map works without a basemap file (track on a blank
        background).

    All met. The owner checked the map on a plain background in the
    browser, with and without the downloaded basemap file.

### Phase 10 --- Route section details from OpenStreetMap ✅ (2026-11-28)

**Done (2026-11-28, ADR-025):** `alpha get-osm`, `alpha paths`,
`GET /tracks/{id}/paths`. Tested with one regional file: 98-99 % of
Activities A-E matched, median 1.8 m from the mapped way.

**Step 2 (2026-11-28):** on the page, the map colours the track by
gradient, path type, or surface; the climb table shows the two largest
path types and surfaces per section; a "Path type and surface" block
shows the shares, the source, and an "Explain" button. The path report's
bins gained `surface_group` (report format 16). Checked in the browser.

**Step 3 (2026-11-28):** plan vs activity: `alpha paths A B` and
`GET /comparisons/paths` (report format 17), shown in the page's
comparison. Shares are of each track's whole length, so unmatched parts
stay visible. "Explain this comparison" now includes them (ADR-020).

**Also (2026-11-29):** "Explain this track" (`alpha explain track ID`,
topic `track`): distance, ascent and descent, elevation range, recorded
times, gradient, and the largest climb (ADR-020).

**Owner's choices:** path type and surface only, with no trail grade;
data from a local OSM extract, not a public API.

-   **OSM extract.** `alpha get-osm --for-tracks [--yes]` downloads the
    Geofabrik region files that cover the tracks once (for example,
    Bavaria is about 800 MB). It plans first, then verifies the files.
    Reading uses pyosmium, in a new adapter `alpha.osm`.
-   **Matching.** Per profile bin, the nearest mapped way within a
    distance threshold (a parameter, in metres):
    -   `highway` (path, footway, track, road), `surface`, and
        `tracktype`;
    -   "unmatched" where nothing is close: off-trail, or missing from
        OSM.
-   **Output** (labelled "as mapped by OpenStreetMap contributors"):
    -   per climb section and for the whole track, distance by path type
        and by surface;
    -   in comparisons, the same for plan and activity;
    -   on the map, the track coloured by path type.
-   **Boundary:**
    -   `sac_scale`, `trail_visibility`, and other difficulty tags are
        not read;
    -   path type and surface are descriptive, never a rating;
    -   they do not change duration estimates unless a later phase fits
        and validates that (ADR-005);
    -   explanations get a template and attacks for the new facts.
-   **Exit criteria:**
    -   each track has path-type and surface distances with an
        "unmatched" share;
    -   everything is read from local files, with no network access
        after the download;
    -   synthetic fixtures (a small OSM file) cover the matching.

### Phase 11 --- Page redesign and progress view ✅ (2026-11-29)

**Owner's choices:** the page needs too much scrolling and things are
hard to find; a list + detail layout; the main use is tracking progress
(and developing ALPHA); English and German; plain ES modules, no
framework and no build step.

-   **11.1 Page structure** (same features, new layout):
    -   navigation: Tracks, Compare, Progress, Personal speeds; profile
        switch and import in the header;
    -   Tracks: a searchable, filterable track list beside the selected
        track, whose details are in tabs: Overview (summary, explanation,
        warnings), Map & profile, Paths, Elevation (DEM check),
        Scenarios;
    -   an address per view (`#/track/4/map`): reload, back, and
        bookmarks work;
    -   small ES modules (api, i18n, views, charts, map) served as-is;
        every text through one translation function;
    -   the rules stay: `textContent` only, nothing loaded from outside,
        every module passes the Node syntax test.
-   **11.2 English / German:** a language switch kept in the browser;
    explanations follow the UI language. ALPHA's own notes, warnings,
    and caveats stay English for now (they come from the server).
-   **11.3 Progress backend:** `alpha progress [--json]`,
    `GET /progress`, a pure domain module, a new ADR:
    -   speed over time: each activity's observed factor against the DIN
        standard, by date and effort, with the fitted range;
    -   volume per month: distance, ascent, moving time;
    -   repeated routes: activities on the same route (the grouping of
        the route-grouped validation) in date order;
    -   personal bests: longest, most ascent, highest point, fastest
        ascent rate on a climb section above a minimum ascent (a
        parameter, so a GPS spike is not a "best"); observed values.
    -   No "you got fitter" claims: points, not trends, unless the
        existing trend check supports one.
-   **11.4 Progress page:** SVG charts like the profile (speed factor by
    date with the fitted band, monthly bars), a repeated-routes table,
    and cards for bests; empty states say what more data would unlock.
-   **11.5 Polish:** drag and drop of several files with a summary;
    kind and effort editable in the list; loading and empty states;
    keyboard navigation in the list.
-   **11.5 built (2026-11-29):** drag and drop of GPX files anywhere on
    the page, imported one after the other with a count and a summary
    (imported / already there / failed, by name); "Edit" in the track
    list sets kind and effort on every row, saved on change; ↑ / ↓ move
    through the list and / focuses the search (not while typing in a
    field). Checked: Node syntax, imports, German entries, a headless
    screenshot of the list; drag and drop and keys need the owner's
    browser. Browser check passed.
-   **11.6 More infographics** (owner's request, 2026-11-29): show the
    numbers as pictures where that is quicker to read, from values the
    reports already have (no new calculations in the page):
    -   track overview: where the time went (moving / stopped), the
        distance by gradient band, and the climbs along the track;
    -   compare: A and B side by side per metric, the gradient bands of
        both, and both elevation profiles over distance in one chart.
-   **11.6 built (2026-11-29):** `js/infographics.js`, plain SVG:
    -   track overview: a moving / stopped bar, distance by gradient band
        (steep downhill to steep uphill, coloured like the profile
        strip), and the climb sections placed along the track;
    -   compare: A and B as paired bars per metric (with "large
        difference" under the name), both elevation profiles over
        distance in one chart, and the gradient bands of both as grouped
        bars; the tables stay, folded under "Numbers".
    -   Every value comes from the track and comparison reports; widths
        are value / total. Checked in headless Edge, English and German,
        light and dark, and by the owner in the browser.
-   **Order:** 11.1, 11.3, 11.4, 11.2, 11.5, 11.6.
-   **Exit criteria met:** every feature of the old page is reachable
    without long scrolling; the progress view works on the owner's data,
    the `dev` profile, and a demo with a repeated route; the owner
    checked every step in the browser. Decisions: ADR-026 (progress),
    ADR-027 (modules, texts, caching).
-   **11.1 built (2026-11-29):** `index.html` is a shell; `app.css` and
    13 modules in `js/`. Addresses: `#/track/ID/TAB`, `#/compare/A/B`,
    `#/progress`, `#/speeds`; `#/` opens the newest track. New on the way:
    effort can be set on the page; a track links to the comparison with
    its plan (or its activities). Checked in headless Edge on the
    owner's data (every tab and view, no console errors); the owner's
    browser check passed.
-   **11.3 done (2026-11-29, ADR-026):** `alpha progress [--json]`,
    `GET /progress`, report format 18. On the owner's data: 7 activities,
    no fitted band (only 2 routes with effort "normal" since efforts were
    set), no repeated routes (no activity is linked to a plan).
-   **11.4 built (2026-11-29):** the Progress view (`js/progress.js`):
    speed factor by date as SVG points coloured by effort (filled = used
    by the fit), the fitted band and the DIN line; bests as cards linking
    to the activity; months as bars with empty months shown; repeated
    routes as tables; left-out activities and notes. Effort colours are
    tokens in `app.css` (light and dark). Checked in headless Edge on the
    owner's data, the `dev` profile, and a demo with a repeated route.
    Browser check passed.
-   **11.2 built (2026-11-29):** German for the whole page: 225 texts in
    `js/i18n-de.js`, checked by `test_page_i18n.py` (every key used,
    same placeholders, nothing stale); a switch in the header and
    `?lang=de`; decimal commas through `num()`; the map's notes and its
    place names follow the language; explanations ask the model for the
    page language. ALPHA's own notes, warnings, and caveats stay English
    (server texts). Page files are sent with `Cache-Control: no-cache`,
    so an update never runs stale modules. Browser check passed.
-   **Exit criteria:** every feature of the old page is reachable without
    long scrolling; the progress view works on the owner's data and on
    the synthetic `dev` profile; browser checks by the owner after 11.1,
    11.4, and 11.2.

### Phase 12 --- Activity context (done, 0.2.0, 2026-12-05)

**Owner's choices:** season, conditions, and equipment as context for past
activities; a historical weather lookup later, as an opt-in step. No
forecasts for planned tours: ALPHA is not a weather service and gives no
go/no-go advice (PROJECT_VISION.md).

-   **12.1 Annotations** (like effort, ADR-018: the user's notes, never
    guessed):
    -   `conditions`, several of a fixed list: dry, wet, mud, snow, ice,
        hot, cold, windy;
    -   `equipment`, several of a fixed list: poles, heavy boots, trail
        shoes, microspikes or crampons, winter gear;
    -   fixed lists, not free text: they group consistently, and nothing
        the user types reaches an explanation prompt;
    -   database schema 5 (migration), `PATCH /tracks/{id}`, `alpha edit
        --conditions --equipment`, the track header, and the list's Edit
        mode.
-   **12.1 built (2026-12-04, ADR-028):** `track_tags` (schema 5, added
    automatically), `conditions` / `equipment` on track records (report
    format 21), `alpha edit --conditions --equipment`, `PATCH`, and
    toggle chips in the track header and the list's Edit mode. The
    owner's databases are backed up in `data/local/backup-schema4/`; the
    upgrade runs on first use and was rehearsed on a copy (all tracks and
    efforts kept).
-   **12.2 built (2026-12-04):** `season` on track records and progress
    activities (report format 22; meteorological, by the hemisphere of the
    first point, which is not output). Progress colours its points by
    effort or season and highlights one season, condition, or equipment;
    repeated routes list the notes; Compare, the track header, and the
    list show season and notes. `alpha` record lines show the season.
-   **Notes in explanations built (2026-12-05):** the track and
    comparison explanations end with a context caveat (season and notes,
    fixed words, never sent to the model, "ALPHA does not use them").
    Guard words for seasons, conditions, and equipment (English and
    German); 8 attacks in a new category `notes`. On the owner's reports:
    54/54 templates pass, 0/876 attacks accepted.
-   **12.2 Season and grouping (plan):**
    -   season from the start date (meteorological: winter = December to
        February), by hemisphere of the start (computed inside, never
        output);
    -   Progress colours and filters its points by season, conditions, or
        equipment; Compare and the track overview show the notes;
    -   descriptive only: no "wet costs you 10 %" until enough activities
        support a fitted factor, validated like ADR-017 and ADR-018.
-   **12.3 built (2026-12-05, ADR-029):** `alpha weather ID [--yes]`,
    `GET`/`POST /tracks/{id}/weather`, and a weather section in an
    activity's overview with a confirmation before the lookup. Open-Meteo
    archive, a location on a 0.1 degree grid and the dates; hourly values
    in `track_weather` (schema 6); report format 23; shown as estimates
    with the CC BY 4.0 attribution. Not used in models or explanations.
    The owner's databases are backed up in `data/local/backup-schema5/`;
    the upgrade was rehearsed on a copy (7 tracks, 7 efforts, 9 notes kept).
-   **12.3 Historical weather (plan):** temperature,
    precipitation, and wind for a past activity from a weather archive,
    on explicit request only, with a coarse location; an ADR first on what
    the service learns and on licences.
-   **12.4 built (2026-12-05, ADR-030):** `alpha.modelling.context`
    fits a pace factor per note on top of model 1 (cluster-robust by
    route, leave-one-route-out validation); gates from
    `scripts/simulate_context.py`: 8 noted activities on 5 routes, 5
    routes without, overlap below 0.7 (above them: median error under
    4 %, coverage about 95 %, a 15 % effect detected in 82--100 %).
    `synthetic_hikes.py --note mud:0.35:0.85` puts known effects into the
    `dev` profile; end to end it recovered mud x0.86 and poles x1.00.
    Shown in `alpha baseline`, `GET /baseline`, and Personal speeds; not
    used in scenarios. The owner's profile: "not enough data" for now.
-   **12.4 Context factors, simulated first (plan):** in the synthetic
    `dev` profile, generated hikes carry a season and notes with a known
    effect (e.g. mud 15 % slower); a fit of one factor per note on top of
    the personal speed factor, validated by route, must recover it. The
    study measures how many noted activities and routes a factor needs and
    how much overlapping notes (snow, winter, microspikes, heavy boots)
    hurt; ADR-030 from the results, fitting in `alpha.modelling`. Real
    profiles get a factor only above that minimum, otherwise "not enough
    data"; synthetic results stay labelled (ADR-021).
-   **Explanations:** annotations reach explanations only with a template,
    tests, and attacks (ADR-020); never as advice or a judgement.
-   **Exit criteria:** annotations stored, editable on the page and in the
    CLI, and shown in Progress, Compare, and the overview; season shown for
    every dated activity; German for every new text.

### Phase 13 --- Easier data, clearer feedback (done, 2026-12-05)

**Why:** every fitted number waits on real data (7 activities; the
flat/vertical model needs 8 routes, a context factor 8 noted activities on
5 routes). This phase makes it easier to get hikes in and to annotate them
consistently, and says what is still missing. Chosen by the owner from an
extended list (UX review follow-up).

-   **13.1 built (2026-12-05):** `alpha import FOLDER` (recursive, one
    summary), likely duplicates in the import result, the CLI, and the
    page's import summary (which names the new tracks).
-   **13.1 Folders and duplicates (plan):** `alpha import` takes folders (all
    `*.gpx` inside, recursively) and prints one summary (new, already
    stored, failed); a **likely duplicate** (another stored activity
    starting within 2 minutes, length within 3 %) is flagged on import, in
    the CLI and on the page, never merged or dropped on its own. The page
    shows the import summary visibly and names the new tracks.
-   **13.2 built (2026-12-05):** `alpha import export.zip` reads Strava-
    and Garmin-style archives in place (GPX, `.gpx.gz`, nested ZIPs one
    level deep; size limits on every member, also after decompression);
    FIT and TCX are counted, not read. The archive's activity list is not
    needed: Strava's GPX files carry name and type. The page points a
    dropped ZIP to the command (exports with photos can be gigabytes).
-   **13.2 Export archives (plan):** import the ZIP from Strava's or Garmin's
    "download your data", locally: its GPX files (also `.gpx.gz`), with the
    archive's activity list for names and types where it has them. Still a
    manual import, no account access (see "Later": automatic import is not
    wanted). FIT files only with a separate decision (ADR).
-   **13.3 built (2026-12-05):** `domain.overlap` (both ways, 50 m,
    resampled every 25 m within source segments), `alpha suggest-plan`,
    `GET /tracks/{id}/plan-suggestions` (report format 25), and "Seems to
    have followed #N … [Link to #N]" in an unlinked activity's header.
-   **13.3 Suggested plan (plan):** for an activity without a linked plan, ALPHA
    compares its line with the stored plans and suggests the best match
    with its overlap ("follows plan #15 for 92 % of its length"). The user
    confirms; nothing is linked automatically. Coordinates stay in the
    backend (ADR-022).
-   **13.4 built (2026-12-05):** `edit_tracks` (every track checked first:
    all or nothing), `alpha edit ID ID … --add-conditions/--add-equipment`;
    on the page a checkbox per row in Edit mode with a bar for effort and
    notes to add, and the list filter "not noted yet".
-   **13.4 Annotate many at once (plan):** select several rows in the list's Edit
    mode and set effort, conditions, or equipment once; a filter for
    activities without effort or notes.
-   **13.5 built (2026-12-05):** `alpha check` and `GET /data-check`
    (report format 26): things to fix, recording notes kept apart (usual
    for GPS), activities not noted yet; the page's "Check data" view
    (#/check, linked from the list) and "What would help" on Personal
    speeds (routes per model, notes per context factor, not noted yet).
    A duplicate of a track whose kind was edited is now found as well.
-   **13.5 What is missing (plan):** on Personal speeds, what each model and
    context factor still needs; a data-quality list (GPS jumps, gaps,
    missing elevation, guessed kinds) with links to the tracks.
-   **13.6 built (2026-12-05):** clearer Ollama errors (GPU failure,
    stopped model process: "restart Ollama, or the computer"; CPU retry
    kept), `ollama_status`, `alpha model-status`, `GET /llm/status`, and
    "Check local model" next to "Reword" (asked only on a click).
-   **13.6 Local model health (plan):** detect a failing Ollama (e.g. the CUDA
    error after long uptime) and say clearly that it needs a restart; a
    small status on the page.
-   **13.7 built (2026-12-05):** the repeat review (11 tasks, no page
    errors) confirmed the first review's fixes and the Phase 13 features.
    Fixed from it: delete from the track header (with what the GPX file
    holds), duplicates named in "What would help", time and m/h per
    climb section (report format 27), the terrain-model fallback on
    Compare, plain warning labels with German texts, ZIPs in the file
    picker, links and kept duplicate hints in the import notice, Reword
    with Cancel, compact Edit mode, and wording.
-   **13.7 UX review again (plan):** the same reviewer set-up as before (demo
    data, task list, browser driver), to measure the change.
-   **Exit criteria:** a folder or an export archive imports in one step
    with duplicates flagged; plan links can be confirmed from a
    suggestion; many activities can be annotated at once; the page says
    what data is missing; German for every new text.

### Phase 14 --- Planning a hike (done, 2026-12-05)

**Why:** ALPHA pays off before a hike: how long, where the time goes,
how alternatives compare, and what to take along on paper or on the
watch. Estimates only, never advice (PROJECT_VISION.md).

-   **14.1 built (2026-12-05):** a **timeline** in every scenario report
    (report format 28): moving time from the start to the end of each
    climb section, the highest point, and the end, per scenario
    (faster / baseline / slower; DIN or personal speeds). Distance,
    ascent, and descent up to a point come from the profile bins, scaled
    to the route's totals, so the end equals the scenario. Shown in
    `alpha scenarios` and on the Scenarios tab.
-   **14.2 built (2026-12-05):** `plan_against_activity` in comparison
    reports (report format 29), `alpha compare` prints it, and Compare
    shows recorded moving time beside the plan's estimate (DIN and, if
    fitted, personal speeds, with ranges) and links to the plan's
    timeline.
-   **14.2 Plan against activity in Compare (plan):** the plan's estimated time
    next to the activity's recorded time (UX review 2), so Compare
    answers "how did the hike differ from the plan".
-   **14.3 built (2026-12-05):** `compare_alternatives` (2 to 4 tracks,
    report format 30), `alpha alternatives`, `GET /alternatives`, and the
    page's "Routes side by side" (`#/plans/1,2`, linked from Compare and
    a plan's header): size, steep distance, climbs, estimated moving time
    (DIN, personal), path types; not ranked.
-   **14.3 Alternatives side by side (plan):** two or three planned routes in
    one table (distance, ascent, steep share, path types, estimated
    time), not ranked.
-   **14.4 built (2026-12-05):** the page's printable sheet (`#/sheet/ID`,
    linked from a planned route's header) from the existing endpoints:
    calculated metrics, profile, climb sections with path types, estimated
    moving times (DIN, personal when fitted), the timeline, a notes box;
    print styles keep it to one A4 page in light colours.
-   **14.4 Printable plan sheet (plan):** profile, climbs, path types, and the
    timeline on one page (print styles; print or save as PDF).
-   **14.5 built (2026-12-05):** `export_plan` (ADR-031), `alpha
    export-plan ID --out FILE [--personal]`, `GET /tracks/{id}/export.gpx`,
    download links in the Scenarios tab and on the sheet: the route with a
    waypoint per timeline point named with the estimated moving time.
-   **14.5 Export (plan):** a planned route with estimated times as GPX
    waypoints (e.g. "Top of climb 2, about 2:40 h"), for a watch or an
    app.
-   **Later, gated:** "what if" with a note, only once a real context
    factor passes its gates (ADR-030).
-   **Exit criteria:** for a planned route, the page and the CLI show
    where the time goes, compare it with what was walked and with
    alternatives, and give a printable sheet and a GPX with times; every
    time is labelled as an estimate; German for every new text.

### Phase 15 --- Round trips and winter conditions (in progress)

**Why:** many planned routes go one way only, up to a summit or a hut,
and the hike ends back at the start. The estimate should cover the whole
hike. Whether snow and ice go with a slower pace is a fair question, but
ALPHA answers it only with the user's own evidence (ADR-030). Estimates
only, never advice; ALPHA does not choose a way (PROJECT_VISION.md).

-   **15.1 and 15.2 built (2026-12-06, ADR-032):** `ReturnWay` in
    `plan_returns` (schema 7), `alpha edit ID --return same|ID|none`,
    `PATCH /tracks/{id}`, "Way back" in a plan's header; the analysed
    route is joined in `track_for_analysis`, so every view, the sheet,
    the map, and the export cover the round trip; `route` in the track
    report and the timeline kinds `turnaround` and `back` (report format
    31).
-   **15.1 Same way back (plan):** a planned route can be marked "there and
    back" (stored on the plan: `alpha edit ID --return same`, and on the
    plan's page; `--return none` switches it off). The analysis then
    uses the route followed by itself reversed: one profile, climb
    sections, timeline ("Turnaround", "Back at the start"), scenarios,
    Compare with a linked activity, the printable sheet, and the GPX
    export (the whole track, waypoints on both legs) all cover the round
    trip. The overview shows round-trip totals with the one-way values
    noted below. The stored points are unchanged; the analysis cache is
    cleared when the setting changes. Shown only on planned routes;
    the page suggests it when the end is far from the start.
-   **15.2 Another plan as the way back (plan):** the same setting can name a
    second planned route (`--return 9`) for a different way down, chosen
    by the user. The legs are joined in order; the way back is reversed
    when its end, not its start, lies at the first leg's end, and the
    page says so. A gap between the legs is never counted as distance (it
    is a source-segment boundary) and is reported; a gap above 1000 m is
    refused when the setting is made. Elevation follows the
    analysis' series for both legs, with no silent fallback (a DEM
    series needs a DEM profile of both).
-   **15.3 Winter conditions as a context factor:** what matters in
    winter is mainly snow or ice underfoot, not the calendar. "Winter
    conditions" (snow or ice noted, Phase 12.1) becomes a candidate in
    the context-factor fit (ADR-030), against hikes without either, with
    the same gates and overlap check (e.g. against traction gear).
    Descriptive only, on Personal speeds and in "What would help" ("needs
    N more hikes with snow or ice on M routes"); never used in an
    estimate. The meteorological season stays descriptive (Phase 12.2).
-   **15.3 built (2026-12-06):** `record_notes` maps snow and ice to
    `condition:snow_or_ice` ("snow or ice") for the context-factor fit;
    CLI, Personal speeds, and "What would help" show it (ADR-030
    amendment).
-   **15.4 built (2026-12-06, ADR-033):** start time `HH:MM` (`alpha
    scenarios --start`, `alpha export-plan --start --break-min`, `start=`
    in the API, a field on the Scenarios tab and the sheet): clock times
    per timeline point and scenario, breaks spread in proportion to the
    moving time, the estimated end; GPX waypoints named with clock times
    (report format 32).
-   **15.4 Start time (plan):** with a start time (e.g. 10:00) the
    timeline, the sheet, and the export show estimated clock times and
    the end of the hike.
-   **15.5 built (2026-12-06, ADR-034):** `alpha.domain.daylight` (NOAA
    approximation, tested against almanac values), `daylight_at_start` in
    this computer's time zone, `daylight` and `points[].light` in the
    scenario report (format 33), `--date` / `date=`, a date field and a
    daylight line on the Scenarios tab and the sheet, tags "after sunset"
    and "dark" in the timeline.
-   **15.5 Daylight on the plan (plan):** sunrise, sunset, and civil
    dusk at the plan's start point for a chosen date (default today),
    computed offline (solar position, no network), in this computer's
    time zone for that date (the page names the zone). Shown next to the
    estimated end; with a start time, timeline points after sunset get a
    neutral tag "after sunset". The start point stays in the backend; only
    times leave it. Sea-level horizon: mountains can hide the sun earlier,
    and the page says so. Never a verdict such as "too late".
-   **15.6 built (2026-12-06, ADR-035):** `first_passes` finds the plan's
    timeline points in order along the activity (100 m, and half the
    plan's distance between points along the activity, so a loop's start
    and end stay apart); `plan_against_activity.points` (report format
    34) with the estimated moving time per estimate and the recorded
    moving and elapsed time; a folded table "Per point of the plan's
    timeline" in Compare with "recorded minus estimated" per point, and a
    per-point table in `alpha compare`.
-   **15.6 Plan against activity, per section (plan):** in Compare, the
    plan's timeline points (tops, bottoms, turnaround, end) are found in
    order along the activity (within a distance limit, so the start and
    the end of a round trip stay apart); per point the estimated moving
    time (DIN, personal if fitted) beside the recorded moving time to that
    place, and per stretch between points. Points the activity did not
    pass are listed as not reached.
-   **15.7 built (2026-12-06, ADR-036):** `alpha.domain.heights`: 500 m
    bands (highest first) with distance and estimated moving time (the
    timeline's cumulative calculation, so the bands add up), and the three
    longest climbs without a descent of more than 50 m; `heights` in the
    scenario report (format 35), folded on the Scenarios tab, open on the
    sheet, printed by `alpha scenarios`.
-   **15.7 Elevation along the way (plan):** 500 m height bands covering
    the route, with distance and estimated moving time in each (baseline
    scenario, same method as the timeline), and the longest stretches
    climbing without a real descent. Descriptive, from the analysis only.
-   **15.8 done (2026-12-06):** a review of the planning views (plan
    overview, Scenarios, sheet, Compare, export links) on the synthetic
    profile, desktop and phone width, English and German, done by the
    coding assistant with the page driver (not an independent reviewer).
    Fixed: start time, date, breaks, and the assumptions now re-estimate
    at once (the timeline and the GPX link could disagree with the
    fields); the Scenarios form in two rows, speed fields and their hint
    hidden with personal speeds; fitted rates rounded ("447 m/h", not 15
    decimals); a plan's overview shows one "Times: unknown, estimated in
    Scenarios" tile instead of three "unknown" ones; clock times and
    differences on their own line in time cells (no wrapping on a phone);
    shorter column heads in Compare's per-point table; the sheet's two GPX
    links on one row with one note; an accessible name for the
    assumptions list. Left for Phase 16: the long track list above the
    details on a phone, and the many notes on the sheet.
-   **15.8 UX review of planning (plan):** an independent review of the
    planning views (plan page, Scenarios, sheet, Compare, export) on the
    synthetic profile, with attention to crowded screens; fixes, then the
    phase is closed.
-   **Not planned:** a way back routed by ALPHA on OpenStreetMap paths
    (that is navigation, and would suggest that a way is passable); a
    season factor in estimates before it passes the gates ("Later,
    gated" in Phase 14), and a season factor by calendar.
-   **Exit criteria:** a one-way plan marked as there and back, or
    combined with a second plan, shows the whole hike in every view, the
    sheet, and the export, with one-way values still visible; winter
    conditions appear in the context factors with their gate status; a
    start time gives clock times, daylight, and the end; a plan compared
    with an activity shows where the time went; the UX review's findings
    are fixed; English and
    German for every new text; a new ADR for the return setting
    (ADR-032).

### Later (only when a real need appears)

-   Use from a phone or a server: needs login, HTTPS, and backups.
    Deliberately not planned while ALPHA is used on one laptop.
-   Automatic import (Strava API or a watched folder): not wanted for
    now; manual GPX stays.
-   Path type as a fitted scenario factor: only with enough routes on
    varied surfaces, validated like ADR-017.
-   Background processing or PostGIS: only if measured imports or
    queries become slow.
