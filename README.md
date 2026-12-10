# ALPHA --- Mountain Decision Intelligence

ALPHA analyses planned routes (GPX) and recorded hikes (GPX, or FIT
from a watch) on your own computer. It shows:

-   distance, ascent, gradient, the climbs, and the steep sections of a
    route;
-   how long a route may take and where the time goes, from assumptions
    you can see: published standard speeds or speeds fitted from your
    own activities;
-   how a hike went compared with its plan, with your other walks of
    the same line, and on the same climb;
-   your progress over time, with your own notes on effort, conditions,
    and equipment.

It explains its results in plain language, optionally reworded by a
local language model.

**Status:** release `0.3.0`; Phases 0–16 are done and released:
-   analysis, storage, comparison, duration scenarios, API and page;
-   terrain models, personal speeds, and explanations;
-   an offline map, and path type and surface from OpenStreetMap;
-   a page with list and details, English and German, progress and charts;
-   notes per activity, season, archived weather on request, context
    factors (Phase 12);
-   folder and export-archive import, duplicate warnings, plan
    suggestions, editing many at once, a data check, backups (Phase 13);
-   planning a hike: a timeline, plan against activity, routes side by
    side, a printable sheet, and a GPX with estimated times (Phase 14);
-   repeats and pacing: walks of the same line, pace by gradient and
    along the way; round trips, start and clock times, daylight, the
    plan against an activity point by point (Phase 15);
-   every walk up the same climb, FIT files from watches, and a page
    that works on a phone (Phase 16).

See [MVP_ROADMAP.md](MVP_ROADMAP.md), [Project_Backlog.md](Project_Backlog.md),
[CHANGELOG.md](CHANGELOG.md), and [PHASE_HISTORY.md](PHASE_HISTORY.md).

ALPHA is not a navigation system, guide, or safety service. It never says
a route is safe or that you should go (see [Safety boundary](#safety-boundary)).

## Documentation

| Document | Read it for |
|---|---|
| [PROJECT_VISION.md](PROJECT_VISION.md) | Why ALPHA exists, user journeys, principles, scope |
| [DATA_MODEL.md](DATA_MODEL.md) | Every metric, formula, contract, report format, and table. **Authoritative for calculations.** |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Packages, dependency rules, data flows, API, security |
| [MVP_ROADMAP.md](MVP_ROADMAP.md) | Status per phase, the next phase in full, open items |
| [Project_Backlog.md](Project_Backlog.md) | Ideas not scheduled yet, short |
| [PHASE_HISTORY.md](PHASE_HISTORY.md) | The detailed record of every finished phase |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each release |
| [docs/adr/](docs/adr/README.md) | The reasoning and measurements behind each decision |
| [CLAUDE.md](CLAUDE.md) | Rules for AI coding assistants in this repository |

## Quick start

Requires Python 3.12+.

``` bash
python -m venv .venv
.venv\Scripts\activate          # Windows; Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"         # add ,explore for scripts/explore.py

alpha import my-hike.gpx        # store and analyse
alpha list                      # what is stored
alpha show 1                    # full analysis
alpha serve                     # the same in the browser: http://127.0.0.1:8000
```

Data lives in `data/local/` (git-ignored); use `--data-dir DIR` or
`ALPHA_DATA_DIR` for another place. Run `alpha` from the project folder.

Without an activated environment (e.g. over SSH) call it directly:
`.venv\Scripts\alpha check` or `.venv\Scripts\python -m alpha check`
(Git Bash: `.venv/Scripts/alpha check`).

### Profiles and synthetic hikes

A profile is a separate database on this computer: no accounts, no
logins. `default` is your own data. A **synthetic** profile is for
generated test hikes. Its personal speeds are fitted on them and are
labelled `[synthetic data]` everywhere. Your own profile never uses
generated hikes.

``` bash
alpha profile create dev --synthetic
python scripts/synthetic_hikes.py --import-into dev             # variants of your hikes, known pace
python scripts/synthetic_hikes.py --invented --import-into dev  # or invented paths only
python scripts/synthetic_hikes.py --invented --count 40 --note mud:0.35:0.85 --import-into dev
                                               # hikes with notes of known effect (ADR-030)
python scripts/synthetic_hikes.py --invented --count 4 --variants original,reversed,flatter --import-into routes
                                               # each loop walked 3 ways: same-line groups (ADR-032)
python scripts/synthetic_hikes.py --invented --fatigue 0.2 --import-into routes
                                               # 20 % slower by the end: pacing (ADR-033)
alpha --profile dev baseline                   # or set ALPHA_PROFILE=dev
alpha profile list
```

`alpha serve` has a profile switch in the page header. The generated
files and `manifest.json` (the true speeds) go to `data/local/synthetic/`.
Variants of your hikes contain your real coordinates, so they are never
committed. `python scripts/simulate_baseline.py` runs the simulation study
behind ADR-021; `python scripts/simulate_misspecification.py` tests the
personal speed models against hikers who do not follow DIN 33466
(ADR-024).

## Using ALPHA

### Import and look at tracks

``` bash
alpha inspect FILE.gpx        # tracks, guessed kind and elevation source, data-quality warnings (GPX or FIT)
alpha analyse FILE.gpx        # analysis without storing; --json for the full report
alpha import a.gpx b.gpx      # store; importing the same bytes again does nothing
alpha import watch.fit        # a FIT activity file from a watch (position, elevation, time only)
alpha import ~/exports/       # a folder: every *.gpx and *.fit inside, with one summary
alpha import export.zip       # a Strava or Garmin "download your data" archive
alpha list                    # ID, kind (? = guessed), date, distance, ascent, moving time, DEM
alpha show 3 [--json]         # analysis of a stored track, with time and m/h per climb
alpha pacing 3 [--parts 4]    # where the time went: pace by gradient, first part against the last
alpha same-line 3 [--stretches 5]  # the walks of this activity's line, stretch by stretch
alpha climbs 3                # each climb and every walk up it, on any activity
alpha delete 2                # shows what would be deleted; add --yes to delete
```

A new activity that starts within 2 minutes of a stored one and has about
the same length (within 3 %) is flagged as a likely duplicate, e.g. the
same hike exported from the watch and from an app. ALPHA only says so; you
keep both or delete one.

A data-export ZIP is read in place, without unpacking it: its GPX files
(also gzipped, and inside nested ZIPs one level deep) are imported; FIT and
TCX files are counted but not read (export those activities as GPX). Your
account is never contacted: you download the archive yourself.

### Keep your data tidy

``` bash
alpha check                   # what to fix (guessed kinds, duplicates, missing data), not noted yet
alpha edit 1 --kind planned   # correct a guess (also --elevation-source)
alpha edit 2 --effort hard    # your judgement; personal speeds use normal efforts
alpha edit 2 --conditions wet,mud --equipment poles   # your notes ("none" clears)
alpha edit 3 4 5 --effort normal --add-conditions mud # the same for several activities
alpha backup --all            # database and original GPX files of every profile
```

On the page, the list's **Edit** mode does the same for many activities
at once (tick rows, choose effort and notes), its filter "not noted yet"
finds what is missing, and **Check data** lists what to fix.

Snow and ice count as one note, "snow or ice", when ALPHA compares your
pace with and without your notes (Personal speeds): it shows how many more
noted hikes it needs, and uses no such factor in estimates.

Analysis options (`--profile-bin-m`, `--ascent-threshold-m`,
`--moving-min-speed-m-s`, …) change the assumptions. Every result states
the algorithm version and a hash of the options used, and results are
comparable only when both match.

### Compare a plan with what you did

``` bash
alpha suggest-plan 3             # which stored plan activity 3 seems to have followed
alpha suggest-activities 2       # which stored activities seem to have followed plan 2
alpha edit 3 --planned-track 1   # activity 3 followed plan 1
alpha compare 1 3 [--json]       # 3 against 1: metrics, gradient bands, steepest climbs;
                                 # a plan and an activity: times per point of the plan
```

When one of the two is a planned route and the other an activity, the
comparison also shows the recorded moving time beside the plan's
estimate (DIN 33466 standard and, once fitted, your personal speeds).
At each point of the plan's timeline (tops, bottoms, turnaround, end) it
shows the estimated moving time beside the recorded time to where the
activity passed that point, or "not passed".

``` bash
alpha alternatives 1 2 5         # two to four routes side by side: size, steepness, time, path types
```

Alternatives are not ranked: which route suits the day is your decision.
On the page: Compare → "Several routes side by side".

### Estimate durations

``` bash
alpha scenarios 1 --break-min 30                                 # DIN 33466 standard hiker
alpha scenarios 1 --horizontal-speed-km-h 5 --ascent-rate-m-h 500  # your own speeds
alpha baseline                    # personal speeds fitted from your hikes
alpha progress                    # speed factor by date, months, repeated routes (by plan and by shape), bests
alpha scenarios 1 --personal --break-min 30   # estimate with your fitted speeds
alpha scenarios 1 --start 10:00 --break-min 45  # with clock times: when at the top, when back
alpha scenarios 1 --start 10:00 --date 2026-12-20 # and sunrise, sunset, civil dusk at the start
```

Every estimate ends with a **timeline**: the moving time from the start to
the top of each climb, the bottom of each descent, the highest point, and
the end, for the faster, baseline, and slower scenario (breaks not
included). It is an estimate, not a schedule. With a start time (the
"Start time" field on the Scenarios tab and the sheet, or `--start`) it
also shows clock times and the estimated end; breaks are spread along the
route in proportion to the moving time. With a date (default today) it
also shows civil dawn, sunrise, sunset, and civil dusk at the start, in
this computer's time zone, and tags timeline points "after sunset" or
"dark"; offline, for a sea-level horizon. Conditions are yours to check.

**Elevation along the way** follows the timeline: the distance and
estimated moving time in each 500 m height band (so "how long above
2,000 m" is the sum of the bands above it), and the longest climbs without
a descent of more than 50 m, with their ascent and estimated time.

A planned route's header on the page links to a **printable sheet**
(`#/sheet/ID`): profile, climb sections, path types, estimated times, the
timeline, and space for your notes on one page. Print it, or save it as a
PDF from the browser's print dialog. An activity's header links to its
own sheet: your notes, the recorded values and times, the profile, the
climbs with their other walks, pacing, the plan it followed against
what you walked, and the weather if you looked it up.

``` bash
alpha export-plan 1 --out plan_times.gpx              # waypoints "Top of climb 1, about 2:40 h", …
alpha export-plan 1 --out plan_times.gpx --personal   # the same with your fitted speeds
alpha export-plan 1 --out plan_times.gpx --start 10:00 # "Top of climb 1, about 12:55"
```

A plan that goes one way only (up to a summit, say) can include the way
back, chosen by you: the same way reversed, or another planned route.
Every value, estimate, the sheet, and the export then cover the whole
hike; the page shows each leg's own values below. ALPHA never picks a way
itself.

``` bash
alpha edit 8 --return same    # there and back the same way
alpha edit 8 --return 9       # back by planned route #9 (reversed if drawn the other way)
alpha edit 8 --return none    # one way again
```

On the page: "Way back" in a planned route's header.

A hike of several days is a **trip**: one planned route per day (one GPX
file each) and, afterwards, the activity of each day. ALPHA estimates
every day with the same speeds and on its own (tiredness from earlier
days is not in it), adds up the days, gives each day its date and
daylight, and shows each day's plan beside what you walked. On the
page: "Trips" in the top bar, with a printable trip sheet.

``` bash
alpha trip create "Hut tour" --first-date 2027-07-10
alpha trip add 1 --plan 15 --start 08:00     # day 1
alpha trip add 1 --plan 16 --start 07:30     # day 2
alpha trip add 1 --plan 17 --at 2            # insert as day 2
alpha trip day 1 1 --activity 3              # after the hike: what you walked on day 1
alpha trip show 1                            # every day and the totals (--personal: your speeds)
alpha trip move 1 3 --to 1                   # reorder; 'remove', 'edit', 'delete --yes', 'list'
```

The exported GPX has the planned route and a waypoint at each timeline
point, named with the estimated moving time, for a watch or a phone app.
It contains the route's coordinates, like the original file. On the
page: the Scenarios tab of a planned route, or its printable sheet.

`alpha baseline` fits:
-   one speed factor once you have 5 different routes;
-   separate flat and climbing speeds once you have 8 routes that differ
    in steepness;
-   a pace factor for a condition or equipment note (e.g. mud x0.85: 15 %
    slower) once 8 noted activities on 5 routes, and 5 routes without it,
    support it (ADR-030). Descriptive only: not used in scenarios.

Until then it says "not enough data" instead of guessing. It also shows
whether your speed factor trends with how steep or how long your routes
are, which DIN 33466 does not expect. A personal estimate says when the
route is steeper, or much longer, than everything the speeds rest on,
because that is where such estimates are least reliable (ADR-024).
`--personal` fails rather than silently falling back to the standard
speeds.

### Terrain models (optional)

Your recorded elevation can be compared with a terrain model. ALPHA
reports the offset, the drift of a barometer, ascent from both series,
and how steep the ground around the path is.

**Copernicus GLO-30** (worldwide, 30 m, includes treetops) needs a free
OpenTopography API key. Copy `.env.example` to `.env` and fill in
`OPENTOPOGRAPHY_API_KEY`. Then:

``` bash
alpha enrich 3                 # download (fixed 0.25° tiles, never your track), sample, compare
alpha enrich --all             # every track without terrain data yet
alpha enrich 3 --offline       # never downloads; uses what is stored or cached
alpha show 3 --elevation dem:COP30   # any analysis on the terrain-model elevation instead
```

**Bavaria DGM1** (1 m, bare ground: the better reference in forest). On
geodaten.bayern.de/opengeodata select a region for DGM1 and save the
metalink (`.meta4`) in `data/local/`. Then:

``` bash
alpha get-tiles data/local/dgm1.meta4 --for-tracks        # plan: how many tiles, what the server learns
alpha get-tiles data/local/dgm1.meta4 --for-tracks --yes  # download
alpha enrich --all --dataset BY_DGM1                      # reads local tiles; nothing is sent
```

Without `--for-tracks` the whole region is downloaded, which can be
several GB. With it, only the tiles under your tracks are downloaded,
but the server learns which 1 km squares they cross. Tiles placed in
`data/local/dem/BY_DGM1/` by hand work too.

Attribution is printed with every result. For Copernicus: © DLR e.V. and
© Airbus Defence and Space GmbH, provided under COPERNICUS by the EU and
ESA. For DGM1: Bayerische Vermessungsverwaltung – www.geodaten.bayern.de,
CC BY 4.0.

### Path type and surface (OpenStreetMap)

What the path is made of, as mapped by OpenStreetMap contributors: footpath,
track, road, steps, and paved or unpaved surface, for the whole track and
each climb section. It is descriptive, not a difficulty or safety rating.

``` bash
alpha get-osm                        # plan: areas around your tracks (nothing contacted)
alpha get-osm --yes                  # smallest Geofabrik regions covering them, MD5-verified
alpha get-osm --regions ID --yes     # or name Geofabrik regions yourself
alpha paths 3 [--json]               # path type and surface along track 3
alpha paths 1 3 [--json]             # the same, track 3 against track 1
```

Geofabrik learns which regions are downloaded, never your tracks. Parts of
a track outside the downloaded regions are reported as "not covered".

### Weather of a past activity (optional)

What the weather was during a recorded activity, from the Open-Meteo
archive (reanalysis for a grid cell of about 11 km; CC BY 4.0). No
forecasts.

``` bash
alpha weather 3                      # stored weather, or what a lookup would send
alpha weather 3 --yes                # look it up: a location on a 0.1° grid and the dates
alpha weather 3 --yes --refresh      # look it up again
```

Open-Meteo learns an 11 km cell and the dates, never your track; it keeps
server logs for 90 days (ADR-029). On the page: "Look up weather…" in an
activity's overview, after a confirmation.

### Explanations in plain language

``` bash
alpha explain track 3                  # one track: size, times, gradient, largest climb
alpha explain scenarios 1 --personal   # templates: instant, exact, no model needed
alpha explain elevation 3 --dataset BY_DGM1
alpha explain baseline
alpha explain comparison 1 3           # track 3 against track 1
alpha explain paths 3                  # path type and surface (after alpha get-osm)
alpha explain baseline --llm           # reworded by a local model; every number checked
```

`--llm` needs [Ollama](https://ollama.com) running on this computer
(free; nothing leaves the machine):

``` bash
ollama pull llama3.1:8b    # about 5 GB; ALPHA's default model
alpha model-status         # is Ollama running with the model, and on the GPU?
```

If Ollama's GPU backend fails (a CUDA error, e.g. after a long uptime),
ALPHA runs that request on the CPU and says so; restarting Ollama, or the
computer, brings the GPU back. On the page, "Check local model" next to
"Reword" shows the same status.

A model answer is shown only if:
-   every number and duration matches ALPHA's report, with the right
    unit and next to the right words;
-   nothing is left out;
-   it avoids what ALPHA does not judge: safety, conditions, advice,
    certainty, links.

Otherwise you get the template text and the reason. `--language` is
English or German, the languages the checks understand.

On an RTX 3050 an explanation takes about 15–30 s; the first one also
loads the model.

`python scripts/eval_explain.py --templates --attacks` measures the
checker against a catalogue of adversarial answers on your reports.
`--live` runs your model on all of them and through prompt-injection
probes.

### The local page and API

``` bash
alpha serve                          # http://127.0.0.1:8000; API docs at /docs
alpha serve --llm-model llama3.1:8b  # model behind "Reword with local model"
```

The page can:
-   import GPX and FIT files (button or drag and drop; a ZIP gets the
    command to use),
    with a summary naming new tracks and likely duplicates;
-   list, edit, and delete tracks; note effort, conditions, and
    equipment, one by one or for many at once; suggest the plan an
    activity followed;
-   draw the elevation and gradient profile, the climbs with their time,
    and the track on a map (the two follow each other's pointer);
-   list every walk up each climb, on any activity, with its time and
    m/h;
-   compare two tracks, and a plan with the activity that followed it;
-   estimate durations with standard or personal speeds, with a timeline;
-   put two to four routes side by side, print a plan sheet, and download
    a plan as GPX with its estimated times;
-   show the terrain-model check, the path types, and archived weather,
    each fetched only after a confirmation;
-   explain results, optionally reworded by the local model;
-   show your progress, your personal speeds with "what would help", and
    a data check.

On a phone, a track's details come first and the list opens from
"Track list". The page is in English or German (switch in the header, or `?lang=de` in
the address). ALPHA's own explanations are written in English; "Reword
with local model" gives them in German, checked against the same
numbers.

It loads nothing from the internet: the map library and fonts are part
of ALPHA (`scripts/vendor_map_assets.py` recreates them from pinned
versions). For the map itself, download an offline file once:

``` bash
alpha get-map          # plan: areas, zooms, what the server learns (nothing contacted)
alpha get-map --yes    # download; about 14 MB for tracks in two areas
```

It covers about 3 km around every stored track (`--margin-km`), cut from
a Protomaps build of OpenStreetMap data (© OpenStreetMap contributors,
ODbL). The server learns which 10 × 7 km areas are requested, never the
tracks. Run it again after adding tracks elsewhere. Without the file the
map shows the track on a plain background. The API has no authentication, so keep it on
`127.0.0.1`.

## Development

``` bash
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest
```

All four must pass; `.github/workflows/tests.yml` runs them on every
push. `tests/test_architecture.py` enforces the package
rules in [ARCHITECTURE.md](ARCHITECTURE.md). Tests never use the network.
Tests on your personal files run only when those files exist in
`data/local/`.

If an intended change alters results, bump `ALGORITHM_VERSION` and
refresh the golden outputs with
`python -m pytest tests/regression --update-golden`. They live in
`data/local/golden/`, so they are not in Git; check their diff before
you continue.

`python scripts/explore.py [file.gpx]` is the old exploration script, a
plotting sandbox whose numbers are not authoritative.

### Documentation site

The Markdown files in the repository root and `docs/adr/` are published
as a site on GitHub Pages. The files stay the single source; a script
collects them and rewrites their links.

``` bash
pip install -e ".[docs]"
python scripts/build_site_docs.py && mkdocs serve           # preview at http://127.0.0.1:8000
python scripts/build_site_docs.py && mkdocs build --strict  # fails on broken links
```

`.github/workflows/docs.yml` builds and deploys the site on every push
to `master` that changes the documentation. One-time setup: repository
**Settings → Pages → Source: GitHub Actions**.

The documentation names no personal hikes or places. Reference
activities are "Activity A–G" and "Plan 1–2". Tests find the real files
through `data/local/references.json` (git-ignored; format in
`data/references.example.json`).

## Data

-   **No real GPX file is shared.** These all live in `data/local/`,
    which is git-ignored:
    -   planned routes and activities, and the database;
    -   terrain tiles, the offline map (`map/`), and OpenStreetMap files
        (`osm/`);
    -   the golden outputs derived from them.

    The map and OSM data cover only the areas around your tracks, and
    are shared by all profiles.
-   The only committed GPX files are the small synthetic fixtures in
    `tests/fixtures/`. `.gitignore` ignores every other `*.gpx`, so an
    export dropped anywhere in the repository stays private.
-   On a fresh clone the tests that need your files are skipped; the
    synthetic fixtures cover the same code.

### Backups

``` bash
alpha backup                          # this profile: database + original GPX files
alpha backup --all                    # every profile
alpha backup --list                   # newest first, with schema and number of tracks
alpha backup --restore NAME           # what would happen (nothing changes)
alpha backup --restore NAME --yes     # restore; the current database is copied first
```

Backups go to `backups/` inside each profile's folder (in `data/local/`):
`alpha-<UTC time>-<reason>.db`, and the original GPX files once each in
`backups/files/`. A schema upgrade copies the database there by itself
first (`before-schema-<n>`). Terrain tiles, the map, and OSM files are not
copied: they can be downloaded again. Stop `alpha serve` before a restore.

### Taking your values out

``` bash
alpha export-data --out data/local/exports/hikes      # a new folder: tracks.csv, trips.csv, manifest.json, reports/
alpha export-data --out data/local/exports/hikes.zip  # the same as one ZIP
alpha export-data --out data/local/exports/cop30 --elevation dem:COP30  # on the terrain model
```

`tracks.csv` has one row per track (planned routes included): your notes
(kind, effort, conditions, equipment, linked plan) and the values
(distance, ascent, descent, elevation range, elapsed and moving time,
speed factor against DIN 33466). An empty cell means unknown, never 0.
It is UTF-8 with a comma between columns and a dot as the decimal mark:
in Excel with German settings, use Data > From Text/CSV with the
delimiter "comma" and the locale "English (United States)". `trips.csv`
has one row per trip day with its track ids. `reports/track_<id>.json` is each track's full report (`alpha show
--json`); `manifest.json` names the versions and columns. The export has
no coordinates or places (the original files are in `alpha backup`), but
it has your track names, dates, and notes: keep it in `data/local/`
(git-ignored), not elsewhere in the project folder. On the
page: "Download all values" at the top of Progress.

## Safety boundary

ALPHA is an experimental analysis tool. It is not a navigation system,
guide, avalanche or weather service, or safety certification. It never
says a route is safe or recommends going. Use current official
forecasts, avalanche bulletins, route reports, maps, and qualified local
advice.
