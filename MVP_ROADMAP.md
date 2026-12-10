# ALPHA --- Roadmap and Status

What is done, what is open, and what comes next. Each kind of information
has one place: the detailed record of finished phases is in
[PHASE_HISTORY.md](PHASE_HISTORY.md), what changed in each release in
[CHANGELOG.md](CHANGELOG.md), the reasoning in the
[decision records](docs/adr/README.md), names and formats in
[DATA_MODEL.md](DATA_MODEL.md), and unscheduled ideas in
[Project_Backlog.md](Project_Backlog.md).

## Delivery strategy

-   Build a tested, deterministic analysis core first; add storage,
    interfaces, models, and AI only on top of it, one phase at a time.
-   Phase exit criteria matter more than dates. A phase is done when its
    criteria are met and documented, not when its task list is empty.
-   Infrastructure waits for a measured need (Phase 9).
-   A phase is planned here in full while it is open. When it is done, its
    record moves to PHASE_HISTORY.md and its row below stays.

## Current state (2026-12-10)

| Phase | Status | Delivered | ADRs |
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
| 16 Page fixes, climb performance, FIT import | ✅ | Phone layout (details first, list as a drawer), German labels; the same climb by shape on any activity, every walk up it (`alpha climbs`, Map & profile, Progress); FIT activity files with ALPHA's own reader; UX review of the changed views | 040, 041 |
| 17 Release 0.3.0, data export, trips, activity sheet | ✅ | Release 0.3.0; `alpha export-data` and the ZIP download (tracks, trip days, reports; no coordinates); trips of several days (`alpha trip`, the Trips view, a trip sheet); the activity sheet; three independent UX reviews | 042 |

Release `0.3.0` (CHANGELOG.md) has Phases 0 to 16; Phase 17 is done on
the branch `ph-17` and not yet released.
Versions: algorithm `0.3.0`, report format `42`, database schema `8`.
The test suite has about 1,790 tests, including architecture rules,
golden outputs, and the adversarial explanation set.

Reference data: two planned routes and seven recorded activities, all in
`data/local/` (none is shared); five activities are normal effort and two
hard; COP30 for all of them and DGM1 for the Bavarian ones
(DATA_MODEL.md §3).

## Next phase

Not planned yet. Candidates are in [Project_Backlog.md](Project_Backlog.md)
and under "Open items" below.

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

-   **Page, from the UX reviews (Phase 11 to 17.6):**
    -   ALPHA's own notes, warnings, and error messages (server texts)
        are English on the German page.
    -   On a phone, wide tables scroll sideways, and the top bar is wider
        than the screen on every page.
    -   A German-locale CSV for Excel (semicolon, decimal comma); today
        the README says how to import `tracks.csv`.
-   **Repeats by shape (ADR-032, ADR-034, ADR-040):** thresholds and the
    day-to-day range come from synthetic walks; recheck on real repeats.
-   **FIT files (ADR-041):** checked only on generated files; a real
    watch file (`fit_a` in `data/local/references.json`) runs the
    skipped test.
-   Ollama's GPU backend fails now and then with a CUDA error. ALPHA then
    runs on the CPU, slower (45 s instead of 25 s per explanation), and
    says so. Restarting Ollama usually helps. If it keeps coming back,
    pin an Ollama version or report it upstream.
-   Revisit provisional thresholds as data grows:
    -   drift 20 m (ADR-014);
    -   baseline gates of 5 and 8 routes (ADR-016, ADR-017);
    -   moving speed 0.3 m/s (ADR-007).

### Later (only when a real need appears)

-   Use from a phone or a server: needs login, HTTPS, and backups.
    Deliberately not planned while ALPHA is used on one laptop.
-   Automatic import (Strava API or a watched folder): not wanted for
    now; manual GPX stays.
-   Path type as a fitted scenario factor: only with enough routes on
    varied surfaces, validated like ADR-017.
-   Background processing or PostGIS: only if measured imports or
    queries become slow.
