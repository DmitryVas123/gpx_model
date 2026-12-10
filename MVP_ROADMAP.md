# ALPHA --- Roadmap and Status

## Delivery strategy

-   Build a tested, deterministic analysis core first; add storage,
    interfaces, models, and AI only on top of it, one phase at a time.
-   Phase exit criteria matter more than dates. A phase is done when its
    criteria are met and documented, not when its task list is empty.
-   Infrastructure waits for a measured need (Phase 9).

## Current state (2026-12-09)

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
| 15 Repeats, pacing, round trips, and planning | ✅ | Same line by shape (Progress, `alpha progress`); pacing by gradient band and along the way (`alpha pacing`, Overview); walks of one line stretch by stretch (`alpha same-line`, Overview); activities that follow a plan, on its page (`alpha suggest-activities`); Way back of a plan (the same way or another plan), snow or ice as one context note, clock times from a start time, daylight at the start, plan against activity per point, elevation along the way, UX review of the planning views | 032–039 |
| 17 Release 0.3.0, data export, trips, activity sheet | ✅ | Release 0.3.0; `alpha export-data` and the ZIP download (tracks, trip days, reports; no coordinates); trips of several days (`alpha trip`, the Trips view, a trip sheet); the activity sheet; three independent UX reviews | 042 |
| 16 Page fixes, climb performance, FIT import | ✅ | Phone layout (details first, list as a drawer), German labels; the same climb by shape on any activity, every walk up it (`alpha climbs`, Map & profile, Progress); FIT activity files with ALPHA's own reader; UX review of the changed views | 040, 041 |

Release `0.3.0` (CHANGELOG.md) has Phases 0 to 16.
Versions: algorithm `0.3.0`, report format `41`, database schema `8`.
The test suite has about 1,790 tests, including architecture rules,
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
(planning a hike) too (PR #11). Phase 15 was built in two parts on two
laptops: part 1 (repeats and pacing, 15.1–15.4) is merged (PR #12); part
2 (round trips and planning, 15.5–15.12) is merged into it on the branch
`ph-15`, renumbered (ADR-035 to ADR-039, report format 36). Phase 16
(page fixes from the reviews, climb performance, FIT import) is merged (PR #14).
Phase 17 (release 0.3.0, data export, multi-day trips, activity sheet)
is done on the branch `ph-17`.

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
    -   Done (2026-12-09, Phase 15.1): repeated routes by shape, for
        activities not linked to a plan (ADR-032). Thresholds checked on
        synthetic walks only; recheck on real repeats.
    -   Done (2026-12-09, Phase 15.3): the walks of an activity's line,
        stretch by stretch (ADR-034). Noise floor from synthetic walks
        only; recheck on real repeats. Page not checked in a browser.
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

### Phase 15 --- Repeated routes, pacing, round trips, and planning (done, 2026-12-09)

Built on two laptops in parallel: part 1 (15.1–15.4, repeats and pacing)
and part 2 (15.5–15.12, round trips and planning), merged on 2026-12-09.

#### Phase 15, part 1 --- Repeated routes and pacing

**Why:** most hikes have no linked plan, so repeats go unseen, and an
activity shows its totals but not where along the way the time went.
Both use only data ALPHA already has, and synthetic hikes with known
answers can test them before real data arrives.

-   **15.1 built (2026-12-09):** `domain.route_groups` (ADR-032):
    activities that each follow the other's line by at least 80 % (both
    ways, complete linkage), with the direction of each walk. Shown as
    "Same line, by shape" on Progress and in `alpha progress`
    (`same_line_routes`, report format 31). Descriptive only: the
    personal models still group routes by the linked plan. Measured with
    `scripts/eval_route_groups.py` on invented loops: no missed
    same-route pair, and no false match against the noise-free lines.
-   **15.2 built (2026-12-09):** `domain.pacing` (ADR-033): moving time
    per profile bin from the moving steps of ADR-007, so stops are apart;
    speed and vertical rate per gradient band; the hike in equal parts
    (default 3), each with a speed factor against the DIN 33466 standard
    for its own terrain, and the last against the first. A report of its
    own (format 32, `alpha pacing`, `GET /tracks/{id}/pacing`, an
    activity's Overview); the analysis and its golden files are unchanged
    (the plan had put it into the analysis, algorithm 0.4.0). Measured with
    `scripts/eval_pacing.py` on hikes with a known slowdown: noise floor
    about 0.82–1.07 for one hike, bias about −0.05 when the hiker's flat and
    climbing speeds are not in DIN's proportion.
-   **Exit criteria:** repeats are found without a plan, with tested
    thresholds; every activity shows where its time went by terrain and
    along the way; every value is labelled; German for every new text.
    Met on synthetic data; both thresholds and the pacing noise floor need
    a recheck on real activities.
-   **15.3 built (2026-12-09): walks of the same line, side by side**
    (`domain.line_comparison`, ADR-034; backlog "Matched Activity
    Comparison"). For one activity, the activities that follow its line
    both ways by at least 80 % (as 15.1). Each is aligned to its line bin by
    bin along a monotone path, the same way or the other way round, and
    begun anywhere on a loop. The line is cut into equal stretches
    (default 5). Per walk and stretch: the moving and not-moving time, how
    much of the stretch it covered, the speed factor for the stretch's
    terrain in the walk's direction, and for walks the same way the moving
    time against the activity's own. A report of its own (format 33,
    `alpha same-line`, `GET /tracks/{id}/same-line`, a button on the
    activity's Overview). Only distances along the line and times, no
    coordinates. Measured with `scripts/eval_line_comparison.py` on
    generated repeats:
    -   every walk was found and aligned the right way round;
    -   its time landed in the right stretch to within about ±2 %;
    -   between walks without a slowdown, the noise floor was 0.90–1.12
        per stretch, which comes from the generator's pace noise.
-   **15.4 built (2026-12-09): activities that follow a plan, on the
    plan's page** (backlog, UX review 2). The reverse of the 13.3
    suggestion, with the same overlap and 60 % both ways. Every activity
    that follows the plan is listed, best first, then by date, saying when
    it is linked to another plan. Each has "Link" in the plan's header;
    nothing is linked automatically. `alpha suggest-activities PLAN`,
    `GET /tracks/{id}/activity-suggestions` (report format 34). No new
    thresholds, so no ADR.
-   **UX review (2026-12-09):** two reviewer agents with no project
    context worked through 10 tasks on generated demo data, one on the
    English page at 1400 px and one on the German page at 900 px with dark
    mode. They saw no page errors, and every feature was found. Fixed from it:
    -   the walk table: a speed factor for every walk; the difference in
        words, from the times as shown, bold outside the chance range;
        "0:00 h" for no time outside; a name column that stays in view
        while scrolling; two-line stretch headers;
    -   a verdict on the chance range for pacing and for each stretch
        (report format 35);
    -   on a plan: the direction, "Move link here from #N" with a
        question first, a confirmation, and the activities linked to it;
    -   Progress: "Linked to the same plan" named by the plan, and
        same-line groups named, with "Compare these walks";
    -   readable chart labels, "×", and notes without internal
        references;
    -   German wording ("Teil" for parts, "Pausenzeit", "Gehzeit").
    -   To the backlog: where a walk started on a loop, Compare's
        "no large difference" with 17 min apart, and the untranslated map
        and screen-reader labels.
-   **Next, gated:** normalise pacing with the fitted flat/vertical model
    once it is fitted on real data (removes the bias above; ADR-033).

#### Phase 15, part 2 --- Round trips and planning (done, 2026-12-06)

**Why:** many planned routes go one way only, up to a summit or a hut,
and the hike ends back at the start. The estimate should cover the whole
hike. Whether snow and ice go with a slower pace is a fair question, but
ALPHA answers it only with the user's own evidence (ADR-030). Estimates
only, never advice; ALPHA does not choose a way (PROJECT_VISION.md).

-   **15.5 and 15.6 built (2026-12-06, ADR-035):** `ReturnWay` in
    `plan_returns` (schema 7), `alpha edit ID --return same|ID|none`,
    `PATCH /tracks/{id}`, "Way back" in a plan's header; the analysed
    route is joined in `track_for_analysis`, so every view, the sheet,
    the map, and the export cover the round trip; `route` in the track
    report and the timeline kinds `turnaround` and `back` (report format 36).
-   **15.5 Same way back (plan):** a planned route can be marked "there and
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
-   **15.6 Another plan as the way back (plan):** the same setting can name a
    second planned route (`--return 9`) for a different way down, chosen
    by the user. The legs are joined in order; the way back is reversed
    when its end, not its start, lies at the first leg's end, and the
    page says so. A gap between the legs is never counted as distance (it
    is a source-segment boundary) and is reported; a gap above 1000 m is
    refused when the setting is made. Elevation follows the
    analysis' series for both legs, with no silent fallback (a DEM
    series needs a DEM profile of both).
-   **15.7 Winter conditions as a context factor:** what matters in
    winter is mainly snow or ice underfoot, not the calendar. "Winter
    conditions" (snow or ice noted, Phase 12.1) becomes a candidate in
    the context-factor fit (ADR-030), against hikes without either, with
    the same gates and overlap check (e.g. against traction gear).
    Descriptive only, on Personal speeds and in "What would help" ("needs
    N more hikes with snow or ice on M routes"); never used in an
    estimate. The meteorological season stays descriptive (Phase 12.2).
-   **15.7 built (2026-12-06):** `record_notes` maps snow and ice to
    `condition:snow_or_ice` ("snow or ice") for the context-factor fit;
    CLI, Personal speeds, and "What would help" show it (ADR-030
    amendment).
-   **15.8 built (2026-12-06, ADR-036):** start time `HH:MM` (`alpha
    scenarios --start`, `alpha export-plan --start --break-min`, `start=`
    in the API, a field on the Scenarios tab and the sheet): clock times
    per timeline point and scenario, breaks spread in proportion to the
    moving time, the estimated end; GPX waypoints named with clock times
    (report format 36).
-   **15.8 Start time (plan):** with a start time (e.g. 10:00) the
    timeline, the sheet, and the export show estimated clock times and
    the end of the hike.
-   **15.9 built (2026-12-06, ADR-037):** `alpha.domain.daylight` (NOAA
    approximation, tested against almanac values), `daylight_at_start` in
    this computer's time zone, `daylight` and `points[].light` in the
    scenario report (format 36), `--date` / `date=`, a date field and a
    daylight line on the Scenarios tab and the sheet, tags "after sunset"
    and "dark" in the timeline.
-   **15.9 Daylight on the plan (plan):** sunrise, sunset, and civil
    dusk at the plan's start point for a chosen date (default today),
    computed offline (solar position, no network), in this computer's
    time zone for that date (the page names the zone). Shown next to the
    estimated end; with a start time, timeline points after sunset get a
    neutral tag "after sunset". The start point stays in the backend; only
    times leave it. Sea-level horizon: mountains can hide the sun earlier,
    and the page says so. Never a verdict such as "too late".
-   **15.10 built (2026-12-06, ADR-038):** `first_passes` finds the plan's
    timeline points in order along the activity (100 m, and half the
    plan's distance between points along the activity, so a loop's start
    and end stay apart); `plan_against_activity.points` (report format
    36) with the estimated moving time per estimate and the recorded
    moving and elapsed time; a folded table "Per point of the plan's
    timeline" in Compare with "recorded minus estimated" per point, and a
    per-point table in `alpha compare`.
-   **15.10 Plan against activity, per section (plan):** in Compare, the
    plan's timeline points (tops, bottoms, turnaround, end) are found in
    order along the activity (within a distance limit, so the start and
    the end of a round trip stay apart); per point the estimated moving
    time (DIN, personal if fitted) beside the recorded moving time to that
    place, and per stretch between points. Points the activity did not
    pass are listed as not reached.
-   **15.11 built (2026-12-06, ADR-039):** `alpha.domain.heights`: 500 m
    bands (highest first) with distance and estimated moving time (the
    timeline's cumulative calculation, so the bands add up), and the three
    longest climbs without a descent of more than 50 m; `heights` in the
    scenario report (format 36), folded on the Scenarios tab, open on the
    sheet, printed by `alpha scenarios`.
-   **15.11 Elevation along the way (plan):** 500 m height bands covering
    the route, with distance and estimated moving time in each (baseline
    scenario, same method as the timeline), and the longest stretches
    climbing without a real descent. Descriptive, from the analysis only.
-   **15.12 done (2026-12-06):** a review of the planning views (plan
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
-   **15.12 UX review of planning (plan):** an independent review of the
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
    (ADR-035).

### Phase 16 --- Page fixes, climb performance, FIT import (done, 2026-12-09)

**Why:** both Phase 15 reviews left page items open; the same climb on
different hikes is the most asked-for comparison not yet possible; and
most watch exports are FIT, not GPX. Decisions (2026-12-09): the same
climb is found by shape on any activity; FIT is planned on synthetic
fixtures (no real files yet); on a phone the details come first and the
list becomes a drawer.

-   **16.1 built (2026-12-09):**
    -   phone (below 800 px): the details first, the list as a drawer
        under a "Track list" button (`aria-expanded`), closed after a pick
        and open when there is no track;
    -   index.html's screen-reader labels marked `data-i18n-label` and
        translated (a test checks every `aria-label`), and MapLibre's own
        control labels through its `locale` option;
    -   times 15 min or more apart are "material" in comparisons, whatever
        the ratio;
    -   `start_distance_m` / `end_distance_m` for each walk of a line, and
        "started at km X of this line" when a walk began more than 500 m
        from where it would on this line; start (dot) and end (ring) of
        both tracks on the Compare map;
    -   one short note per block on the printable sheet.
    Report format 37. The demo profile has no repeated walks, so the
    "started at" note is checked by a unit test, not in the browser.
-   **16.1 Page fixes from the reviews (plan):** no new calculations.
    -   Phone (below about 800 px): a selected track's details fill the
        screen; the list opens from a "Tracks" button and closes after a
        pick. Keyboard and screen reader: the button names the list and
        says whether it is open.
    -   German for the map's "Zoom in" / "Zoom out" and the aria-labels
        "Elevation series", "Local profile", "Tracks".
    -   Compare's "no large difference" also looks at moving and elapsed
        time when both tracks have them (a threshold in minutes and per
        cent, documented in DATA_MODEL).
    -   Where a walk started on the line: the reference distance of each
        walk's first matched bin in the same-line report ("started at km
        4.5 of this line"), and start and end marked on the Compare map
        (the existing local geometry, ADR-022).
    -   The printable sheet: one short note per block instead of three
        long ones; the full notes stay on the Scenarios tab.
-   **16.2 built (2026-12-09):** `domain.same_climb` cuts each uphill
    climb section out as its own line and groups them (`same_climbs`) or
    finds the ones like one climb (`climbs_like`). Measured with
    `scripts/eval_same_climb.py`: at 0.8, recall and precision 1.000 on
    two seeds; the lowest 70 % and a side path joining a quarter of the
    way up are not grouped (ADR-040). `complete_linkage` now looks only at
    groups joined by a match, and `pair_scores` skips far boxes first:
    480 climb lines group in 0.8 s instead of 6.2 s, with the same results
    (a property test checks this). No report or page change yet; 16.3
    shows it.
-   **16.2 The same climb, by shape (plan, ADR-040):** every uphill
    climb section of every activity, cut out as its own line, matched
    against the uphill climb sections of all other activities: both ways
    at least 80 % within 50 m (the overlap of 13.3) and the same
    direction (`same_direction`, 15.1), grouped by complete linkage as in
    ADR-032. A climb that is part of different routes is found too.
    Thresholds measured with a script on generated hikes that share known
    climbs (shared, overlapping, and parallel climbs, walked up and down),
    reporting missed and false matches; computed on demand, not stored.
-   **16.3 built (2026-12-09):** `domain.climb_performance` (moving and
    elapsed time, m/h, and DIN speed factor of one walk up a climb),
    `application.climbs.climbs_of` (each uphill climb of a track or plan
    and every walk up the same climb, far activities skipped on their
    boxes), `repeated_climbs` in Progress. `alpha climbs ID [--json]`,
    `GET /tracks/{id}/climbs`, report format 38. The page: an "Other
    walks" column in the climb table, the walks of each climb folded under
    it ("this plan" and "walked up on N occasions" for a plan), and
    "Climbs walked more than once" on Progress. Noise floor of one climb
    0.91–1.10 (four seeds of 40 generated climbs, ADR-040). Checked in the
    browser in English and German: the demo plan's climb shows its
    activity; the demo has no climb walked on two activities.
-   **16.3 Climb performance (plan):** for one climb, every time it was
    walked up: date, moving time on the climb (the moving clock of
    ADR-033, stops apart), elapsed time, ascent rate in m/h, the speed
    factor against DIN 33466 for its terrain, effort and notes. Shown from
    the climb table on Map & profile ("on N other hikes") and as "Climbs"
    on Progress (climbs walked at least twice); `alpha climbs ID [--json]`
    and `GET /tracks/{id}/climbs`. Descriptive, with the noise floor of
    one climb from the generated hikes; a report of its own (new format
    version).
-   **16.4 built (2026-12-09):** `alpha.fit`, ALPHA's own FIT reader (no
    library, chosen over fitdecode and Garmin's SDK, ADR-041): records'
    position, elevation (enhanced, else plain), and time; the sport as
    activity type; timer pauses as source segments; checksums checked and
    damaged files refused. Told apart from GPX by the header; stored as
    `files/<sha256>.fit`; imported by `alpha import` (files, folders,
    archives with `.fit` and `.fit.gz`), `alpha inspect`/`analyse`, and
    the page (picker and drop). Tested on synthetic FIT files from
    `tests/fit_writer.py` (compressed timestamps, big-endian, developer
    fields, chained files, damage) and a FIT/GPX twin with identical
    analyses; the real-file test (`fit_a`) is skipped until a file is
    there. Report format 39 (`gpx_element` `fit`). The page's texts about
    "the GPX file" of a track now say "the file".
-   **16.4 FIT import (plan, ADR-041):** `.fit` activity files read as
    bytes in a new adapter `alpha.fit` (the library only there, like
    gpxpy in `alpha.gpx`): position (semicircles to degrees), elevation
    (`enhanced_altitude`, else `altitude`), and time; nothing else (no
    heart rate, cadence, power, or device data). The ADR chooses the
    library (licence, maintenance, read-only) and how timer stops and
    laps map to source segments. Import, folder import, drag and drop, and
    dedup by file hash as for GPX; kind `activity`, elevation source from
    the file when it says so. Tests on small synthetic FIT files made for
    the tests (no real files yet; a real-file regression test is added
    and skipped while `data/local/` has none). Invariant: the same
    synthetic hike as GPX and as FIT gives the same analysis.
-   **16.5 UX review (plan):** the changed views on a phone and in German
    (list drawer, climbs, FIT import), fixes, then the phase is closed.
-   **16.5 done (2026-12-09):** a review in headless Edge (desktop and
    390 px phone, English and German) on generated hikes with a climb
    walked three times and a FIT twin of one hike uploaded through the
    page. Fixed: the import button and the welcome text named GPX only
    (now "Import…", recorded hikes as GPX or FIT); the climb table's
    time and m/h include stops but were headed "Time" and "m/h", next
    to the walks' m/h per moving hour (now "Elapsed" and "m/h
    (elapsed)"); a walk beyond chance was marked by bold type only (now
    "(beyond chance)" in words); numbers wrapped in the phone's climb
    table. Seen working: the list drawer, the climb walks on Map &
    profile and Progress, the FIT twin with the same times as its GPX
    original, every text in German. Left: a FIT activity's kind is
    still guessed ("activity?") and it has no name, as FIT files carry
    none; on a phone the climb table scrolls sideways.
-   **Not planned:** sensor data from FIT files; FIT course files as
    planned routes (later, if asked); naming climbs by hand; ranking
    climbs or hikes.
-   **Exit criteria:** on a phone the details come first; every page text
    is German on the German page; a climb walked on two different routes
    is recognised as one, with tested thresholds; each climb shows every
    attempt with labelled values; a synthetic FIT hike imports and
    analyses like its GPX twin; the review's findings are fixed; English
    and German for every new text; ADR-040 and ADR-041.

### Phase 17 --- Release, data export, multi-day trips, activity sheet (done)

**Why:** Phases 13 to 16 are unreleased; there is no way to take the
analysed data out except a database backup; hut-to-hut hikes are
planned and walked over several days, but ALPHA sees each day alone; and
an activity has no printable summary like the plan sheet. Decisions
(2026-12-09): release 0.3.0 first; a trip is an ordered list of days, one
GPX or FIT file per day (no splitting of one long route); exports carry
no coordinates.

-   **17.1 done (2026-12-09):** version `0.3.0`; the CHANGELOG section
    from "Unreleased"; a clean clone installed by the README's steps
    passes ruff, mypy, and pytest (1,727 passed, 20 skipped for personal
    files); the wheel holds every package file, the page and vendored
    map files included; a database made by 0.2.0 (schema 6, with notes
    and weather) opens in 0.3.0, is upgraded to schema 7 after a backup,
    and keeps its tracks, notes, and weather. The tag `v0.3.0` after the
    owner's OK (`v0.2.0` exists only locally so far).
-   **17.1 Release 0.3.0 (plan):** version `0.3.0` in `pyproject.toml`
    and `alpha.__version__`; CHANGELOG section from "Unreleased";
    a clean clone installed and tested; a 0.2.0 database upgraded to
    schema 7 with its backup (rehearsal as for 0.2.0); the tag after the
    owner's OK.
-   **17.2 done (2026-12-09):** `alpha export-data --out DIR|FILE.zip`
    and "Download all values" at the end of Progress (`GET /export.zip`):
    `tracks.csv` with one row per track (notes and values, empty for
    unknown; a track without the chosen DEM keeps its row with a note),
    `reports/track_<id>.json`, and `manifest.json` with the versions. A
    test looks for every point's coordinates at 4–7 decimals in every
    exported file. Report format 40 (DATA_MODEL §7.19).
-   **17.2 Data export (plan):** `alpha export-data --out DIR` and a
    button on Progress: one CSV row per track (kind, name, date, season,
    distance, ascent, descent, times, speed factor, effort, conditions,
    equipment, linked plan) and the JSON reports per track, with the
    algorithm and format versions. No coordinates, start or end places,
    or GPX text (a test checks every exported field); the original files
    stay in `alpha backup`. Local file only, nothing sent.
-   **17.3 done (2026-12-09):** tables `trips` and `trip_days` (schema 8,
    upgraded after a backup); `alpha trip list|create|show|edit|delete|
    add|day|move|remove` and the `/trips` endpoints. Each day's plan is
    estimated exactly as alone (tested), with the DIN standard or the
    fitted speeds for all days (no fallback); dates from the first date,
    daylight at each plan's start and the light at each scenario's end;
    recorded values and the difference to the estimate per day; totals
    with the number of days they cover; a missing DEM series named per
    day. A deleted track empties its slot and keeps the day. Report format
    41 (DATA_MODEL §7.20, ADR-042).
-   **17.5 done (2026-12-10):** an activity's "Printable sheet"
    (`#/sheet/ID`, the same address as a plan's): the header with season,
    effort, conditions, and equipment; distance, ascent and descent,
    elevation range, elapsed, moving, and stopped time; the profile; the
    climb sections with the other walks up them (open, shown only when
    there are any); pacing by gradient and along the way; the followed
    plan against the activity with the per-point table open; the weather
    when it was looked up (the sheet never looks it up); space for notes.
    The explanation lists stay on the track's tabs; one line points
    there. Built from the existing endpoints and page blocks; no report
    change. English and German.
-   **17.4 done (2026-12-10):** a Trips view on the page (`#/trips`,
    `#/trips/ID`): the list and "New trip"; one trip with its name and
    first date (editable), the speeds for every day (DIN standard or
    yours), and a day table: date, start time, planned route and activity
    (chosen in place), distance, ascent and descent, estimated moving time
    with its range, end time with the light and the sunset, recorded
    moving time and the difference to the estimate, moving a day up or
    down, removing it; totals with the number of days they cover; adding
    a day; the trip notes. A printable trip sheet (`#/trip-sheet/ID`, a
    block per day with its daylight). English and German ("Mehrtagestour",
    since "Tour" is already a track). Each day's timeline stays on its
    plan's Scenarios tab, linked from the day. No report change.
-   **17.3 Trips (plan, ADR-042):** a trip has a name and ordered days;
    each day has a planned route, an activity, or both (the activity's
    followed plan when linked). New tables (schema 8, with a backup
    first), `alpha trip create/add/move/remove/show [--json]`, and
    `GET/POST /trips`. A trip report: per day and in total, distance,
    ascent, descent, the estimated moving time (standard or personal
    speeds, the same assumptions for every day), clock times from each
    day's start time, daylight on each date from the trip's first date,
    and after the hike each day's plan against its activity. Days are
    estimated independently: no fatigue across days (not modelled; say
    so).
-   **17.4 Trips on the page (plan):** a Trips view (list and detail):
    the day table with totals, each day's timeline and daylight, links to
    the day's tracks, editing the order; a printable trip sheet (one page
    per trip with a block per day), English and German.
-   **17.5 Activity report sheet (plan):** one printable page per
    activity: the header and notes, distance, ascent, times, the profile,
    climbs with their other walks, pacing, plan against activity when
    linked, and weather when fetched. Built like the plan sheet (print
    styles, no new library), English and German.
-   **17.6 done (2026-12-10):** three independent reviews, run in
    parallel on separate copies of the demo data: trips (15 findings),
    the printed sheets (15, with A4 PDFs: activity sheets 2 pages, plan and
    trip sheets 1 page each), and the export (14, including every exported
    file searched for coordinates: none). Fixed: the `--help` crash of
    every command with analysis options (a `%` in a help text, older than
    Phase 17), the trip sheet's missing caveats and synthetic-data label,
    the "planned" totals that meant "estimated", the export's misleading
    `note` column, its leftover reports after `--force`, the missing
    `trips.csv`, recording gaps on the sheet, print leftovers, and the
    wording and layout items (CHANGELOG). Left: server error messages
    stay English on the German page; on a phone the wide tables scroll
    sideways and the top bar is wider than the screen (site-wide); a
    German-locale CSV for Excel (the README says how to import).
    Report format 42.
-   **17.6 UX review (plan):** trips, the sheets, and the export, on a
    laptop and a phone, in English and German; fixes; then the phase is
    closed.
-   **Not planned:** splitting one long route into days; fatigue or
    recovery across days; huts, accommodation, or water sources; weather
    forecasts; PDF files made by ALPHA (the browser prints to PDF).
-   **Exit criteria:** 0.3.0 released and installable from a clean
    clone; the export has every track with no coordinates (tested); a trip
    of several days shows per-day and total values with the same
    assumptions, clock times and daylight per date, and plan against
    activity per day; the trip and activity sheets print on A4; the
    review's findings are fixed; English and German for every new text;
    ADR-042.

### Later (only when a real need appears)

-   Use from a phone or a server: needs login, HTTPS, and backups.
    Deliberately not planned while ALPHA is used on one laptop.
-   Automatic import (Strava API or a watched folder): not wanted for
    now; manual GPX stays.
-   Path type as a fitted scenario factor: only with enough routes on
    varied surfaces, validated like ADR-017.
-   Background processing or PostGIS: only if measured imports or
    queries become slow.
