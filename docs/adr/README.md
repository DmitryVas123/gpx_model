# Architecture decision records

One decision per file: context, decision, evidence, consequences. An ADR
is changed only to record a revision or a new finding (dated in the
text); a reversed decision gets a new ADR that supersedes it.

| ADR | Decision | Phase | Status |
|---|---|---|---|
| [001](001-modular-monolith.md) | Modular monolith; layers introduced when needed | 0 | Accepted |
| [002](002-sqlite-storage.md) | SQLite, original files by SHA-256, cached analyses, additive schema upgrades | 3 | Accepted |
| [004](004-ascent-hysteresis.md) | Ascent and descent by 3 m hysteresis for every elevation source | 2 | Accepted |
| [005](005-scenario-methods-and-assumptions.md) | Scenario methods (formulas) vs assumptions with a source; ML outside the domain | 4 | Accepted |
| [007](007-moving-time-and-stops.md) | Moving time from 3D windowed speed (Strava-calibrated) | 2 | Accepted, rev. 2 |
| [008](008-column-oriented-track.md) | Column-oriented `Track` with NumPy arrays | 0 | Accepted |
| [009](009-profile-bins-and-gradient.md) | 50 m profile bins, unclipped gradient, gradient bands, climb sections | 2 | Accepted |
| [010](010-distance-jitter-filter.md) | Distance with a 3 m minimum-displacement filter | 2 | Accepted |
| [011](011-http-api-and-local-ui.md) | HTTP API, error format, request log, local page; no background workers | 5 | Accepted |
| [012](012-dem-enrichment.md) | DEM enrichment from Copernicus GLO-30 (fixed tiles, 20 m knots, no fallback) | 6 | Accepted |
| [013](013-local-terrain-model.md) | Local terrain model tiles (Bavaria DGM1), metalink downloads | 6 | Accepted |
| [014](014-elevation-drift-check.md) | Drift of recorded elevation against a reference model | 6 | Accepted |
| [015](015-terrain-slope.md) | Terrain slope from the elevation model, separate from track gradient | 6 | Accepted |
| [016](016-personal-speed-baseline.md) | Personal speed multiplier, route-grouped validation, 5-route gate | 7 | Accepted |
| [017](017-flat-and-vertical-factors.md) | Separate flat and vertical speed factors, 8-route gate | 7 | Accepted |
| [018](018-effort-annotation.md) | Effort annotation by the user; baselines fit normal efforts | 7 | Accepted |
| [019](019-personal-assumptions-in-scenarios.md) | Fitted speeds in scenarios, own variation as the range, no fallback | 7 | Accepted |
| [020](020-explanations-and-local-llm.md) | Template explanations; a local model may reword them, validated | 8 | Accepted |
| [021](021-profiles-and-synthetic-data.md) | Local profiles; labelled synthetic hikes; simulation study of the speed models | 7–8 | Accepted |
| [022](022-offline-map-and-track-geometry.md) | Offline map: vendored MapLibre, local basemap file, coordinates for the page only | 9 | Accepted |
| [023](023-basemap-extract.md) | Basemap cut from a Protomaps build with range requests, around the tracks | 9 | Accepted |
| [024](024-misspecification-study.md) | Speed models under misspecification: where they fail (steep extrapolation, fatigue) | 7 | Accepted (findings) |
| [025](025-osm-path-type-and-surface.md) | Path type and surface from a local OpenStreetMap extract, no difficulty tags | 10 | Accepted |
| [026](026-progress-view.md) | Progress over many activities: observed points, a fitted band, no trend claims | 11 | Accepted |
| [027](027-page-modules-and-languages.md) | The page as plain ES modules, English and German texts, no-cache page files | 11 | Accepted |
| [028](028-activity-context-annotations.md) | Conditions and equipment as the user's notes, from fixed lists, in a tag table | 12 | Accepted |
| [029](029-historical-weather-archive.md) | Weather of a past activity from the Open-Meteo archive, on request, location on a 0.1° grid | 12 | Accepted |
| [030](030-context-factors.md) | Context factors from the user's notes, gated by a simulation study (8 activities on 5 routes) | 12 | Accepted |
| [031](031-plan-export-with-times.md) | A planned route as GPX with estimated times as waypoints; coordinates in a file the user asks for | 14 | Accepted |
| [032](032-same-line-groups.md) | Repeated routes by shape: complete linkage at 0.8 both ways, direction, descriptive only | 15 | Accepted |
| [033](033-pacing.md) | Pacing by gradient band and part on moving time; last against first, descriptive, with its synthetic noise floor | 15 | Accepted |
| [034](034-same-line-comparison.md) | Walks of one line side by side: monotone bin-by-bin alignment, equal stretches, coverage, synthetic noise floor | 15 | Accepted |
| [035](035-way-back-of-a-plan.md) | The way back of a planned route: the same way reversed or another plan, chosen by the user; never routed by ALPHA | 15 | Accepted |
| [036](036-clock-times-from-a-start-time.md) | Clock times from a start time; breaks spread in proportion to the moving time | 15 | Accepted |
| [037](037-daylight-at-the-start.md) | Sunrise, sunset, and civil twilight at a plan's start, offline, in this computer's time zone; neutral tags only | 15 | Accepted |
| [038](038-plan-points-on-an-activity.md) | A plan's timeline points found in order along the activity, with estimated and recorded times per point | 15 | Accepted |
| [039](039-elevation-along-the-way.md) | Distance and estimated time per 500 m height band, and the longest climbs without a real descent | 15 | Accepted |
| [040](040-the-same-climb-by-shape.md) | The same climb on different activities: uphill climb sections matched by shape, 0.8 both ways, complete linkage | 16 | Accepted |
| [041](041-fit-activity-files.md) | FIT activity files read by ALPHA's own minimal reader: position, elevation, time; pauses as source segments; damaged files refused | 16 | Accepted |
| [042](042-trips-of-several-days.md) | Trips as an ordered list of days (one plan and/or activity per day); every day estimated alone with the same assumptions; dates and daylight from the first date | 17 | Accepted |

Numbers not in the table were reserved during planning and never
written:

-   003: GPX as the only input format. This stayed true without needing
    a record.
-   006: background workers. Rejected in ADR-011.

## Writing a new ADR

-   Next free number, file `NNN-short-title.md`.
-   Header lines: **Status**, **Date**, **Code** (modules affected).
-   Sections: Context, Decision, Evidence (measurements, if any),
    Consequences.
-   Add a row to the table above and a line to the `Decisions` section
    of `mkdocs.yml`; `scripts/build_site_docs.py` fails if an ADR is
    missing there.
-   Link the ADR from DATA_MODEL.md when it defines or changes a metric,
    contract, or default.
-   Describe evidence from personal data with neutral labels (Activity A,
    Plan 1); never name hikes, places, or dates.
