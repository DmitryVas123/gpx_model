# ALPHA --- Data Model and Contracts

This document is authoritative for names, units, formulas, defaults,
report formats, and tables. When the code and this document disagree,
the code wins, and this document is corrected (CLAUDE.md).

| Section | Contents |
|---|---|
| §1–3 | Principles, glossary, reference data |
| §4 | Domain types (`Track`, enums, warnings) |
| §5 | Metric definitions: distance, elevation, profile, time, climbs, DEM elevation, terrain slope |
| §6 | Analysis contract and report formats |
| §7 | Comparison, scenarios, personal speeds, effort, explanations |
| §8–9 | Data quality, provenance |
| §10 | Database tables |

Current versions: algorithm `0.3.0`, report format `42`, schema `8`.

## 1. Modelling principles

-   Store the original GPX bytes unchanged; everything else is derived
    from them and can be rebuilt.
-   Keep units explicit in field names (`distance_m`, `duration_s`,
    `gradient_percent`).
-   Preserve provenance: every value is **observed**, **calculated**,
    **estimated**, or **unknown** (see §9).
-   Distinguish missing values from zero (`None`, never `0`).
-   Version calculations **and** their parameters so results can be
    reproduced and compared.
-   Timestamps are UTC internally. GPX `<time>` is UTC by specification;
    local time zone is unknown unless derived later.
-   Do not persist derived values that are cheap to recompute unless
    there is a measured reason.

## 2. Glossary

The word "segment" is deliberately **not** used on its own because it
is ambiguous.

| Term | Meaning |
|---|---|
| **Source file** | One imported GPX file, identified by SHA-256 of its bytes. |
| **Track** | One geometry extracted from a source file: a GPX `<trk>` or `<rte>`, or the records of a FIT activity file (ADR-041). A file can yield several tracks. |
| **Source segment** | A GPX `<trkseg>`. Boundaries usually mean a recording gap; distance is **never** summed across them. |
| **Step** | The interval between two consecutive points in the same source segment. Internal calculation unit; too noisy to report directly. |
| **Profile bin** | A fixed-length slice of horizontal distance (default 50 m) after resampling. Unit for the elevation profile, gradient, and comparison. |
| **Climb section** | A run of consecutive profile bins that forms a sustained climb or descent (§5.5). Answers "where are the steep or sustained parts?". |
| **Planned route** | A track describing an intended path. Usually no timestamps; elevation often from a planner's terrain model. |
| **Activity** | A track recorded while actually moving. Has timestamps; elevation from GPS or a barometer. |
| **Analysis** | A versioned, deterministic set of metrics for one track, computed with one parameter set. |
| **Scenario** | A duration estimate from a named method and explicit assumptions. Never an observation. |

## 3. Reference data in this repository

These files motivate the decisions below. Personal activity files belong
in `data/local/` (git-ignored); see ARCHITECTURE.md §10.

| File | Kind | Creator | Points | Spacing (median) | Time | Elevation | Raw step sum | Notes |
|---|---|---|---|---|---|---|---|---|
| Plan 1 | planned | mapy.com | 531 | 9.5 m | none | integer m, terrain model | 6.80 km | The same climb as Activity A; 45 steps above 45 % step gradient (max 414 %) caused by 1 m rounding over sub-metre steps |
| Plan 2 | planned | mapy.com | 374 | 14.9 m | none | integer m, terrain model | 6.73 km | |
| Activity A | activity | StravaGPX | 13,473 | 0.6 m | 1 Hz | 0.1 m, likely barometric | 9.91 km | Same summit as Plan 1, different path; 4,539 zero-length steps (stopped) |
| Activity B | activity | StravaGPX | 24,827 | 1.0 m | 1 Hz | 0.1 m, likely barometric | 23.64 km | Recording gaps up to 819 s; isolated steps up to 11.6 m/s (GPS jumps) |
| Activity C | activity | StravaGPX | 13,625 | 0.9 m | 1 Hz | 0.1 m | 11.38 km | |
| Activity D | activity | StravaGPX | 24,038 | 0.8 m | 1 Hz | 0.1 m | 20.00 km | Mostly forest: COP30 adds 28 % ascent over DGM1 (ADR-013) |
| Activity E | activity | StravaGPX | 14,998 | 1.0 m | 1 Hz | 0.1 m | 15.71 km | |
| Activity F | activity | StravaGPX | 15,195 | 0.8 m | 1 Hz | 0.1 m | 11.64 km | One-way route; half outside Bavaria (no full DGM1) |
| Activity G | activity | StravaGPX | 8,163 | 1.2 m | 1 Hz | 0.1 m | 10.77 km | Flat (249–260 m); outside DGM1 |

All of these files are personal and live in `data/local/` (git-ignored),
including the planned routes. The user marked Activity A and
Activity B as hard efforts (ADR-018); the others are normal hikes.

Independent reference values reported by Strava for the two activities
(provided by the owner), used to calibrate ADR-007 and ADR-010:

| Activity | Distance | Moving time | Elapsed time | Elevation gain |
|---|---|---|---|---|
| Activity A | 8.30 km | 2:28:22 | 3:55:01 | 1,443 m |
| Activity B | 20.8 km | 5:01:29 | 7:26:22 | 1,309 m |

ALPHA (algorithm 0.2.0 and later) gives 8.33 km / 2:29 and
20.86 km / 5:04. Strava's gain is not reproducible from the exported
elevation (ADR-004). It equals Copernicus DEM elevation sampled every
20 m: 1441 m and 1311 m (ADR-012).

Consequences:

-   Point spacing differs by >10× between sources, so every smoothing
    window must be defined in **metres or seconds, never in point
    counts**.
-   Planned and recorded elevation have different noise, so the
    elevation source must be stored and may select different defaults.
-   A large share of activity steps are stationary, and 1 Hz position
    noise is as large as the distance walked per second. Summing raw
    steps overstates distance by 14--20 % (ADR-010), and moving time
    needs an explicit definition (ADR-007).

## 4. Domain model (Python)

The domain stores points **column-wise** in NumPy arrays rather than as
one object per point. This keeps calculations vectorised, deterministic,
and type-checkable. pandas is allowed in exploration scripts only, not
in `alpha.domain`.

``` python
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
import numpy as np
import numpy.typing as npt

class TrackKind(StrEnum):
    PLANNED = "planned"
    ACTIVITY = "activity"
    UNKNOWN = "unknown"

class ElevationSource(StrEnum):
    GPS = "gps"
    BAROMETRIC = "barometric"
    PLANNER_DEM = "planner_dem"     # elevation added by a route planner
    DEM_ENRICHED = "dem_enriched"   # elevation sampled by ALPHA (post-MVP)
    UNKNOWN = "unknown"

class Inference(StrEnum):
    USER = "user"            # user stated it
    HEURISTIC = "heuristic"  # guessed by ALPHA; shown as such
    DEFAULT = "default"      # nothing known

@dataclass(frozen=True)
class Track:
    name: str | None
    kind: TrackKind
    kind_inferred_by: Inference
    elevation_source: ElevationSource
    elevation_source_inferred_by: Inference
    activity_type: str | None             # GPX <type>, e.g. "hiking"
    # Column arrays, all of length n (n >= 0):
    lat_deg: npt.NDArray[np.float64]
    lon_deg: npt.NDArray[np.float64]
    ele_raw_m: npt.NDArray[np.float64]    # NaN where missing
    time_utc_s: npt.NDArray[np.float64]   # POSIX seconds; NaN where missing
    source_segment: npt.NDArray[np.int32] # index of <trkseg>; 0 for <rte>;
                                          # FIT: +1 after each timer pause

class Effort(StrEnum):            # set by the user only, never inferred (ADR-018)
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"

@dataclass(frozen=True)
class QualityWarning:
    code: WarningCode            # see §8
    message: str
    point_indices: tuple[int, ...] = ()
    count: int | None = None
    bin_indices: tuple[int, ...] = ()   # profile bins (analysis warnings only)
```

Effort is a property of a stored activity, not of the GPX. It lives in
the `track_annotations` table (§10) and on `TrackRecord.effort`, not on
`Track`.

Conditions and equipment (Phase 12, ADR-028) are the same kind of
annotation, several per activity, from fixed lists:

``` python
class Condition(StrEnum):   # dry, wet, mud, snow, ice, hot, cold, windy
class Equipment(StrEnum):   # poles, heavy_boots, trail_shoes,
                            # traction (microspikes or crampons), winter_gear
```

They live in `track_tags` (§10) and on `TrackRecord.conditions` /
`TrackRecord.equipment` (tuples in the order of the lists). An edit with a
list replaces that category (an empty list clears it); without the field
it stays. Only activities take them. They describe the activity; ALPHA
does not judge them and does not use them in any model yet.

The **season** of a dated track is calculated, not noted:

``` python
class Season(StrEnum):      # winter, spring, summer, autumn
def season_of(started_at_utc: datetime, southern: bool) -> Season
```

Meteorological seasons in whole months: winter is December to February
in the northern hemisphere and June to August in the southern one. The
month is the UTC month of `started_at_utc`; the hemisphere is the sign of
the first point's latitude, read by the repository and never output.
`TrackRecord.season` is `None` without a start time.

Kind and elevation-source heuristics (always overridable by the user and
recorded as `HEURISTIC`):

-   all points timestamped with plausible spacing → `ACTIVITY`;
-   no timestamps → `PLANNED`;
-   integer-only elevations and no timestamps → `PLANNER_DEM`;
-   `creator` mentions a known planner (e.g. mapy.com) → `PLANNER_DEM`;
-   otherwise `UNKNOWN`.

## 5. Metric definitions

All parameters below are **provisional defaults**. Each is part of the
analysis parameter set (§6) and is settled in the referenced ADR using
the reference data in §3.

### 5.1 Distance (ADR-010)

-   `distance_m`: **jitter-filtered 2D geodesic** distance on the WGS84
    ellipsoid, within source segments only. This is the canonical
    distance for planned and recorded tracks alike.
    -   Within each source segment, the first point is accepted. Each
        later point is accepted once it is at least `distance_min_step_m`
        (default 3 m) from the last accepted point.
    -   Distance is summed between accepted points.
    -   Matches Strava within 0.3 % on both reference activities; changes
        planned routes by ≤ 0.1 %.
-   `distance_raw_m`: unfiltered sum of every within-segment step, kept
    for transparency (14--20 % longer on 1 Hz recordings).
-   `distance_3d_m`: same accepted points, with elevation change included
    (`sqrt(d² + Δh²)`). `None` unless every point has elevation.
-   Steps flagged as GPS jumps (§8) are kept but counted in a warning;
    the warning reports how much distance they contribute.
-   `distance_while_stopped_m` (§5.4) shows how much filtered distance
    falls in stopped time.

### 5.2 Elevation and ascent/descent (ADR-004)

-   `ele_raw_m` is never modified.
-   Ascent/descent use a **hysteresis threshold** per source segment: a
    turning point is confirmed once elevation reverses by at least
    `ascent_threshold_m` (default 3 m) from the running extreme. A
    confirmed climb is counted in full, peak to trough. On the reference
    activities 3 m lowers gain by about 0.5 % (1,384 → 1,377 m); planned
    routes are unaffected.
-   `min_elevation_m`, `max_elevation_m`: from raw elevation. Elevation
    spikes are flagged (§8) but not yet excluded.
-   If any point lacks elevation, all elevation metrics are `None`, not
    partial sums.

### 5.3 Profile bins and gradient (ADR-009)

-   Bins are fixed `profile_bin_m` (default 50 m) slices of the
    **filtered** horizontal cumulative distance (§5.1), which does not
    grow across source-segment boundaries. Bins therefore add up to
    `distance_m`. The last bin may be shorter.
-   Elevation and time are interpolated linearly **per source segment**.
    `ele_change_m` and `elapsed_s` sum only within-segment changes, so a
    jump between segments is never a gradient or time.
    `ele_start_m`/`ele_end_m` are interpolated at the bin edges.
-   `gradient_percent = ele_change_m / bin_length_m * 100`. `None` when
    elevation is incomplete, or for a last bin shorter than half
    `profile_bin_m`.
-   Gradient is **not clipped**. Bins steeper than
    `gradient_outlier_percent` (default 100 %) raise `GRADIENT_OUTLIER`
    with their bin indices; values are not altered.
-   This is a track-derived gradient, not the slope of the surrounding
    terrain; that is terrain slope (§5.8).

### 5.4 Time (activities only, ADR-007)

Every second is assigned to exactly one category:
`elapsed_time_s = moving_time_s + stopped_time_s + recording_gap_s`.

-   `elapsed_time_s`: last timestamp − first timestamp.
-   `recording_gap_s`: steps longer than `quality.gap_threshold_s`
    (default 60 s), plus every step crossing a source-segment boundary.
-   **Windowed speed** at each point: 3D displacement across a centred
    window of `moving_window_s` seconds (default 20 s), divided by the
    time it spans. The window never crosses a recording gap.
-   `moving_time_s`: non-gap steps whose starting point's windowed speed
    exceeds `moving_min_speed_m_s` (default 0.3 m/s).
-   `stopped_time_s`: all other non-gap steps.
-   `stop_count`: runs of stopped steps lasting at least
    `stop_min_duration_s` (default 60 s).
-   `distance_while_stopped_m`: filtered distance credited during
    stopped steps (included in `distance_m`).
-   `None` (unknown), never zero, for planned routes, partial timestamps,
    or timestamps running backwards.
-   Matches Strava within 1 % on both reference activities. Movement
    slower than 0.3 m/s (3D) counts as stopped; see ADR-007.

### 5.5 Climb sections

A climb section is a run of profile bins with
`gradient_percent >= climb_min_gradient_percent` (default 8 %) in one
direction.

-   Milder bins are bridged when they total at most
    `climb_max_interruption_m` (default 150 m) in a row.
-   A bin steep in the opposite direction, or without a gradient, always
    ends the section, so up and down sections never overlap.
-   The section starts and ends on a steep bin.
-   The net elevation change in the section's direction (interruptions
    included) must be at least `climb_min_elevation_change_m` (default
    50 m).
-   Each section reports direction, start/end distance, net change,
    mean gradient (signed), steepest bin gradient, and first/last bin.
-   **The same climb** (calculated, Phase 16.2, ADR-040):
    -   each uphill section is cut out as its own line: from the last point
        at or before its start to the first point at or after its end,
        along the jitter-filtered distance, source segments kept;
    -   two such lines are the same climb when each follows the other by
        at least `RouteGroupParams.min_share` (0.8, both ways; the overlap
        of §7.9 and §7.12) and `same_direction` is not `False`;
    -   groups use complete linkage, as same-line groups (ADR-032);
    -   any activity counts, linked to a plan or not, and a lap counts
        twice;
    -   nothing is stored. A climb is identified by track ID and its index
        in the analysis' `climbs`.

### 5.6 Gradient distribution

Horizontal distance per gradient band, from profile bins. The bands are
fixed and half-open (`[low, high)`), and the result always contains every
band plus `unknown`, so tracks are comparable:

`< -25 | -25..-15 | -15..-5 | -5..5 | 5..15 | 15..25 | 25..40 | >= 40 | unknown` (%)

### 5.7 Reference elevation from a DEM (ADR-012, ADR-013)

-   Datasets:
    -   `COP30`: Copernicus GLO-30, a 30 m **surface** model (includes
        treetops), downloaded via OpenTopography in fixed 0.25° tiles.
    -   `BY_DGM1`: Bavaria, a 1 m **terrain** model (bare ground), read
        from GeoTIFF tiles in `<data dir>/dem/BY_DGM1/`. The tiles are
        placed there by hand or downloaded from the portal's metalink
        with `alpha get-tiles` (ADR-013).

    Local tiles are read in their own CRS. Points outside every tile
    are `NaN`; a partly covered track has no DEM ascent rather than a
    partial one.

-   A DEM is sampled at **knots** about `20 m` apart along the track
    (per source segment: first point, displacement-filter points at
    20 m, last point), bilinearly between pixel centres. Values between
    knots are interpolated linearly along the path, giving one value per
    point (`NaN` where the DEM has no data).
-   Sampling at every 1 Hz point is wrong: lateral GPS jitter on a slope
    becomes vertical noise (Activity A DEM gain 1862 m at 1 Hz vs
    1441 m at 20 m).
-   Stored per track and dataset with provenance: dataset, resolution,
    surface/terrain model, vertical datum, attribution, spacing, tiles,
    retrieval time. `ele_raw_m` is never changed.
-   Comparison (`compare_elevation`), recorded minus reference:
    -   `median_difference_m` (offset), `mean_difference_m`,
        `std_difference_m` (shape disagreement);
    -   `p95_abs_difference_m`, `max_abs_difference_m` and its distance;
    -   ascent/descent of both series with the same hysteresis threshold;
    -   **drift** (ADR-014): the difference, median per `bin_m` [100 m],
        then a rolling median over `window_m` [500 m]. Reported as start,
        end, min, and max with positions, and as the range. A range of at
        least `warn_range_m` [20 m] raises `ELEVATION_DRIFT`. These
        `DriftParams` do not affect analyses, so they are not part of
        `AnalysisParams` or the params hash.
-   **Using it in the analysis:** `AnalysisParams.elevation` is
    `"recorded"` (default) or `"dem:<dataset>"`, e.g. `"dem:COP30"`. It
    enters the params hash.
    -   With a DEM, every elevation-dependent value uses that series:
        ascent/descent, min/max, 3D distance, profile, gradient, climbs,
        and the 3D speed behind moving time. The moving-time change is
        < 0.5 min on the reference activities.
    -   The application builds the analysed track with `with_elevation`
        (elevation source `dem_enriched`). `analyse()` refuses a mismatch
        between the setting and the track's elevation source.
    -   A missing profile is an error (`DemProfileMissingError`, API 409
        `DEM_PROFILE_MISSING`), never a silent fallback.
    -   `dem_enriched` cannot be set with `edit`; it is reserved for
        sampled series.

### 5.8 Terrain slope (ADR-015)

-   `terrain_slope_deg` = `atan(|∇z|)` from the DEM at four probes
    `baseline_m` [15 m] north, south, east, and west of each knot (20 m
    spacing, as in §5.7). Values between knots are interpolated along the
    track; NaN where any probe lacks data.
-   It measures the steepness of the **ground around** the track,
    independent of the direction of travel. It is **not** the track
    gradient (§5.3) and not a hazard rating.
-   Summary (`TerrainSlopeSummary`), distance-weighted on the filtered
    distance (each step counts with the slope at its end):
    -   distance per band `<10`, `10-20`, `20-30`, `30-40`, `40-50`,
        `>=50` degrees;
    -   `unknown_m`;
    -   `median_deg`, `p90_deg`, `max_deg`, `max_at_m`.

### 5.9 Path type and surface (ADR-025)

As mapped in OpenStreetMap; descriptive, not a rating. Computed on demand
from the local cache (`alpha get-osm`), not stored.

``` python
@dataclass(frozen=True)
class PathParams:                 # not part of AnalysisParams or its hash
    max_distance_m: float = 15.0  # (0, 200]
```

-   Each profile bin's midpoint (on the profile axis, §5.3) is matched to
    the nearest mapped way segment within `max_distance_m`, in local
    metres. Status:
    -   `matched`: `highway`, `surface`, `tracktype` as mapped;
    -   `unmatched`: covered, no way near (off-trail or missing in OSM);
    -   `not_covered`: outside the regions read.
-   Categories from `highway`:
    -   `path` (path, footway, bridleway), `steps`, `track`, `cycleway`;
    -   `road` (pedestrian, living_street, residential, service,
        unclassified, tertiary, secondary, primary, trunk, road, links);
    -   `other`.
-   Surface groups: `paved` (asphalt, concrete, paving_stones, sett, …),
    `unpaved` (gravel, compacted, ground, dirt, grass, rock, scree, …),
    `unknown` (no tag or other values).
-   Difficulty tags (`sac_scale`, `trail_visibility`) are never read or
    stored.
-   JSON (`alpha paths ID --json`, `GET /tracks/{id}/paths`):
    -   `format_version`, `track`, `provenance` = `as mapped`;
    -   `source` (`data`, `attribution`, `regions[{id, name}]`,
        `created_utc`), `params`, `note`;
    -   `total`, and `climb_sections[]` with `paths`: each has
        `total_m`, `matched_m`, `unmatched_m`, `not_covered_m`,
        `by_category_m`, `by_surface_group_m`, `by_surface_m`;
    -   `bins[]`: `start_distance_m`, `end_distance_m`, `status`,
        `category`, `highway`, `surface`, `surface_group` (null unless
        matched), `tracktype`.

    No coordinates.
-   Comparison, B against A (`alpha paths A B --json`,
    `GET /comparisons/paths?a=&b=`), both matched against the same data:
    -   `format_version`, `a`, `b`, `provenance`, `source`, `params`,
        `note`;
    -   `coverage.a` / `coverage.b`: `total_m`, `matched_m`,
        `unmatched_m`, `not_covered_m`;
    -   `by_category[]` and `by_surface_group[]`, largest first: `key`,
        `a_m`, `b_m`, `delta_m` (B − A), `a_share`, `b_share` (of each
        track's whole length; null for an empty track).
    -   A type missing on one track counts 0 m there; `coverage` shows
        when that only means "not covered".

## 6. Analysis contract

Implemented in `alpha.domain.analysis`; `analyse(track, params) ->
Analysis` is a pure function.

``` python
ALGORITHM_VERSION = "0.3.0"   # 0.3.0 added `elevation`

@dataclass(frozen=True)
class AnalysisParams:                 # validated in __post_init__
    quality: QualityParams = field(default_factory=QualityParams)  # §8.2
    profile_bin_m: float = 50.0
    ascent_threshold_m: float = 3.0
    gradient_outlier_percent: float = 100.0
    distance_min_step_m: float = 3.0  # ADR-010
    moving_window_s: float = 20.0     # ADR-007
    moving_min_speed_m_s: float = 0.3 # ADR-007
    stop_min_duration_s: float = 60.0 # only for stop_count
    climb_min_gradient_percent: float = 8.0
    climb_max_interruption_m: float = 150.0
    climb_min_elevation_change_m: float = 50.0
    elevation: str = "recorded"       # or "dem:<dataset>" (§5.7)

def params_hash(params) -> str:       # SHA-256 of canonical JSON (sorted keys)

@dataclass(frozen=True)
class TrackSummary:                   # None = unknown, never zero
    distance_m: float                 # jitter-filtered
    distance_raw_m: float             # unfiltered
    distance_3d_m: float | None
    ascent_m: float | None
    descent_m: float | None
    min_elevation_m: float | None
    max_elevation_m: float | None
    elapsed_time_s: float | None
    moving_time_s: float | None
    stopped_time_s: float | None
    recording_gap_s: float | None
    stop_count: int | None
    distance_while_stopped_m: float | None

@dataclass(frozen=True)
class ProfileBin:
    index: int
    start_distance_m: float
    end_distance_m: float
    ele_start_m: float | None
    ele_end_m: float | None
    ele_change_m: float | None        # within-segment change only
    gradient_percent: float | None
    elapsed_s: float | None           # activities only

@dataclass(frozen=True)
class ClimbSection:
    direction: Direction              # "up" | "down"
    start_distance_m: float
    end_distance_m: float
    elevation_change_m: float         # net, in the section's direction
    mean_gradient_percent: float      # signed
    max_bin_gradient_percent: float   # signed, steepest in the direction
    start_bin: int
    end_bin: int                      # inclusive

def climb_elapsed_s(profile, climb) -> float | None  # time in its bins, stops
                                                     # included; None if a bin has none

@dataclass(frozen=True)
class Analysis:
    algorithm_version: str
    params: AnalysisParams
    params_hash: str
    summary: TrackSummary
    profile: tuple[ProfileBin, ...]
    climbs: tuple[ClimbSection, ...]
    gradient_distribution: dict[str, float]   # band label -> metres
    warnings: tuple[QualityWarning, ...]      # check_track + GRADIENT_OUTLIER
```

Two analyses are comparable only if `algorithm_version` and
`params_hash` match. The comparison use case recomputes when they do
not.

### 6.1 Report formats (`alpha.report`)

Every JSON output is built in `alpha.report` and is identical from the
CLI (`--json`) and the API. Each report carries `format_version`
(currently `"35"`).

| Report | CLI | API | Contents |
|---|---|---|---|
| File / track analysis | `alpha analyse FILE --json`, `alpha show ID --json` | `GET /tracks/{id}` | below |
| Comparison | `alpha compare A B --json` | `GET /comparisons` | §7.1 |
| Scenarios | `alpha scenarios ID --json` | `GET /tracks/{id}/scenarios` | §7.2, §7.6 |
| Elevation check | `alpha enrich ID --json` | `GET`/`POST /tracks/{id}/dem…` | §5.7, §5.8 |
| Baseline | `alpha baseline --json` | `GET /baseline` | §7.3–7.5 |
| Explanation | `alpha explain … --json` | `GET …/explanation` | §7.7 |

Format history:

-   2 added `distance_raw_m` and renamed `distance_in_stops_m` to
    `distance_while_stopped_m`.
-   3 added `elevation_series` to track, comparison (`a`/`b`), and
    scenario reports.
    -   `source` is `recorded` or `dem`. For a DEM it also carries dataset,
        resolution, surface/terrain, vertical datum, sample spacing,
        retrieval time, and **attribution**; for recorded elevation those
        keys are null.
    -   The attribution must be shown wherever DEM-derived values are
        shown.
-   4 added the **elevation check report** (`alpha enrich ID --json`,
    `GET /tracks/{id}/dem/{dataset}`, `POST /tracks/{id}/dem`): track
    reference, `elevation_series`, `tiles`, `downloaded_tiles`,
    `reused_stored_profile`, and `comparison` (calculated, recorded minus
    DEM: median, mean, std, p95/max absolute difference and its position,
    ascent/descent of both series as `*_recorded_m` / `*_dem_m`). Track
    list items gained `dem_datasets` (datasets with a stored profile).
-   5 added `comparison.drift` (range, start, end, min/max and their
    positions, window) and `warnings` (`ELEVATION_DRIFT`) to the
    elevation check report (ADR-014).
-   6 added `terrain_slope` (calculated; bands, unknown, median, p90, max
    and its position, baseline) and `terrain_slope_note` (why it is
    missing) to the elevation check report (ADR-015).
-   7 added the personal baseline report (§7.3, ADR-016).
-   8 restructured it: `models.multiplier` and `models.split` (§7.4,
    ADR-017).
-   9 added `effort` to track records and to the baseline activities,
    and an `effort` section to the baseline report (§7.5, ADR-018).
-   10 added `personal` to scenario reports (§7.6, ADR-019): null for
    preset or user assumptions.
-   11 added the explanation report (§7.7, ADR-020).
-   12 added `synthetic_data` and `synthetic_track_ids` to the baseline
    report and `synthetic_data` to the scenario `personal` section
    (§7.8, ADR-021).
-   13 added the geometry report (§6.2, ADR-022).
-   14 added `diagnostics.trends` to the baseline report and
    `personal.extrapolation` to scenario reports (§7.3, §7.6, ADR-024).
-   15 added the path report (§5.9, ADR-025).
-   16 added `surface_group` to the path report's bins (for the map).
-   17 added the path comparison report (§5.9).
-   18 added the progress report (§7.9, ADR-026).
-   19 added `years` to the progress report (§7.9).
-   20 added the preview report (`GET /previews`): per track
    `track_id`, `distance_m`, and `elevation_m` at `points` evenly spaced
    distances (default 40, 2–200), linear within profile bins; null where
    the bin has no elevation, and for the whole track without elevation or
    without the requested DEM series. For the page's track list; no
    coordinates.
-   21 added `conditions` and `equipment` to track records (lists of
    values, possibly empty; ADR-028).
-   22 added `season` to track records (null when undated) and `season`,
    `conditions`, `equipment` to the progress report's activities.
-   23 added the weather report (`alpha weather --json`,
    `GET`/`POST /tracks/{id}/weather`; ADR-029).
-   24 added `context_factors` to the baseline report (ADR-030).
-   25 added the plan-suggestion report (`alpha suggest-plan --json`,
    `GET /tracks/{id}/plan-suggestions`).
-   26 added the data-check report (`alpha check --json`, `GET /data-check`).
-   27 added `elapsed_s` and `rate_m_h` to climb sections (observed time in
    the section's bins, stops included; null for a plan) and
    `related_track_id` to data-check issues.
-   28 added `timeline` to scenario reports (Phase 14.1).
-   29 added `plan_against_activity` to comparison reports (Phase 14.2).
-   30 added the alternatives report (`alpha alternatives --json`,
    `GET /alternatives?ids=`; Phase 14.3).
-   31 added `same_line_routes` and the `same_line_min_share` /
    `same_line_max_distance_m` params to the progress report (§7.9,
    ADR-032).
-   32 added the pacing report (`alpha pacing --json`,
    `GET /tracks/{id}/pacing`; §7.15, ADR-033).
-   33 added the same-line report (`alpha same-line --json`,
    `GET /tracks/{id}/same-line`; §7.16, ADR-034).
-   34 added the activity-suggestions report (`alpha suggest-activities
    --json`, `GET /tracks/{id}/activity-suggestions`; §7.12).
-   35 (Phase 15 UX review):
    -   pacing gained `last_to_first_beyond_chance` and `chance_range`;
    -   same-line gained `chance_range`, and per walk stretch
        `vs_reference_min` and `beyond_chance`;
    -   activity suggestions gained `direction`;
    -   the pacing, same-line, and progress notes were reworded without
        internal references.
-   36 (Phase 15, planning, steps 15.5–15.12):
    -   `return_way` and `return_track_id` in track records, `route` in the
        stored track report (`alpha show --json`, `GET /tracks/{id}`), and
        the timeline kinds `turnaround` and `back` (§7.17, ADR-035);
    -   `start_time`, `clock_note`, and `points[].clock_s` in the scenario
        timeline (null without a start time; §7.2, ADR-036);
    -   `daylight` in scenario reports and `points[].light` in the timeline
        (null without a start time or a date; §7.2, ADR-037);
    -   `points`, `start_passed`, and `points_note` in
        `plan_against_activity` of comparison reports (ADR-038);
    -   `heights` in scenario reports (§7.2, ADR-039).
-   37 (Phase 16.1): elapsed and moving time in comparisons are also
    "material" from 15 min apart (`MATERIAL_TIME_S`); same-line walks
    gained `start_distance_m` and `end_distance_m`.
-   38 (Phase 16.3): climbs report (`alpha climbs`, `GET
    /tracks/{id}/climbs`, §7.18); the progress report gained
    `repeated_climbs[]`.
-   39 (Phase 16.4): `gpx_element` of a stored track can be `fit` (a FIT
    activity file, ADR-041).
-   40 (Phase 17.2): the data export (`alpha export-data`, `GET
    /export.zip`; §7.19).
-   41 (Phase 17.3): the trip reports (`alpha trip list|show --json`, `GET
    /trips`, `GET /trips/{id}`; §7.20, ADR-042).
-   42 (Phase 17.6): the data export's `tracks.csv` renames `warnings` to
    `warning_count` and `note` to `values_missing_reason` and gains
    `recording_gap_s`; a new `trips.csv`; the manifest gains `trips` and
    `trip_columns` (§7.19).

The report itself contains:

-   `file`: name, SHA-256, size, creator, GPX version, waypoint count.
-   `warnings`: file-level warnings.
-   `tracks[]`, each with:
    -   `source`: `trk`/`rte` and index;
    -   `read_warnings`;
    -   `track`: kind and elevation source, each with `inferred_by`;
        point count; coverage;
    -   `analysis`: version, params hash, full params;
    -   `summary`;
    -   `gradient_distribution_m`;
    -   `climb_sections`;
    -   `profile`;
    -   `warnings`.
-   Each summary metric is `{"value", "unit", "provenance"}`, where
    provenance is `calculated`, or `unknown` with `value: null`.
-   Floats are rounded only here (0.1 m, 0.1 s, 0.01 %). The output is
    byte-identical for the same input and params.
-   No coordinates are included.

### 6.2 Track geometry (ADR-022)

The only report with coordinates. It is served to the local page as
`GET /tracks/{id}/geometry`; no CLI command prints it, and no other
report, log, or prompt contains coordinates. The one other output with
coordinates is the GPX export of a planned route (§7.14, ADR-031).

-   `track_geometry(track, tolerance_m=2.0, min_step_m=0.0)`:
    -   Douglas-Peucker per source segment, in local metres;
    -   a point is kept if dropping it would move the line by more than
        `tolerance_m`.
-   Each kept point has `distance_m` on the profile axis (§5.3), so pass
    the analysis's `distance_min_step_m`.
-   JSON: `format_version`, `track`, `tolerance_m`, `point_count_raw`,
    `point_count`, `bbox_deg` (west, south, east, north), and `parts[]`
    with `lat_deg`, `lon_deg`, `distance_m`. Coordinates are rounded to
    6 decimals (about 0.1 m).

## 7. Comparison and scenario contracts

### 7.1 Comparison

Implemented in `alpha.domain.comparison.compare(track_a, analysis_a,
track_b, analysis_b)`; B is compared against A. Both analyses must share
`algorithm_version` and `params_hash` (otherwise `ValueError`); the
application layer analyses both tracks with the same params, so this
always holds there.

``` python
@dataclass(frozen=True)
class MetricDelta:
    metric: str                    # TrackSummary field, e.g. "ascent_m"
    a: float | None
    b: float | None
    delta: float | None            # b - a; None if either is unknown
    ratio: float | None            # b / a; None if either is unknown or a == 0
    material: bool | None          # None when it cannot be assessed

@dataclass(frozen=True)
class BandDelta:
    band: str                      # gradient band label (§5.6)
    a_m: float
    b_m: float
    delta_m: float
    material: bool

@dataclass(frozen=True)
class ComparisonResult:
    algorithm_version: str
    params_hash: str
    metrics: tuple[MetricDelta, ...]   # distance, 3D distance, ascent, descent,
                                       # min/max elevation, elapsed, moving time
    bands: tuple[BandDelta, ...]       # every band incl. "unknown"
    biggest_climb_a: ClimbSection | None   # largest net ascent (up sections)
    biggest_climb_b: ClimbSection | None
    steepest_climb_a: ClimbSection | None  # highest mean gradient (up sections)
    steepest_climb_b: ClimbSection | None
    notes: tuple[str, ...]
```

-   **"Material"** is a display hint, not a verdict:
    -   `|ratio − 1| ≥ 0.2` for distances, ascent/descent, and times;
    -   for elapsed and moving time also `|delta| ≥ 15 min`
        (`MATERIAL_TIME_S`, Phase 16.1);
    -   `|delta| ≥ 200 m` for lowest and highest point;
    -   `|delta| ≥ 500 m` of distance for a gradient band.
-   **Notes** always explain unknown values, for example "A: time
    metrics are unknown (planned route)". They also flag a different
    elevation source or kind, and always state that differences say
    nothing about conditions, technical difficulty, or safety.
-   Comparisons are recomputed on demand and not persisted. Their JSON
    form is `alpha.report.comparison_report` (`alpha compare --json`).

### 7.2 Scenario (ADR-005)

Implemented in `alpha.domain.scenarios` (formulas, registry) and
`alpha.application.scenarios` (observed times). A scenario is always
**estimated**; the analysis values it uses are **calculated**; recorded
activity times shown beside it are **observed**.

**Structure:** analysis + assumptions (with source) → registered method
→ result. The method is the formula; the assumptions say where its
numbers come from (`user`, `preset`, or, from Phase 7 and outside the
domain, `fitted`).

**Method `din33466`** (registry name, version "1"):

-   `horizontal_s = distance_m / horizontal_speed_m_h * 3600`
-   `vertical_s = (ascent_m / ascent_rate_m_h + descent_m / descent_rate_m_h) * 3600`
-   `moving_s = max(h, v) + min(h, v) / 2`
-   `total_s = moving_s + break_s + delay_s`

`distance_m` is the jitter-filtered 2D distance (§5.1). If ascent or
descent is unknown, `ScenarioInputError` is raised; a duration is never
computed from a missing value.

**Preset** "DIN 33466 standard" = 4000 m/h, 300 m/h up, 500 m/h down,
source `preset`. These are published reference values for an average
hiker on marked trails, not personal values. Overriding any speed
makes the assumptions `user`.

**Range:** each speed multiplier (default 1.2, 1.0, 0.8) scales all three
speeds. Labels are `faster` / `baseline` / `slower` for a symmetric
three-value set, otherwise `x<multiplier>`.

``` python
class AssumptionSource(StrEnum): USER, PRESET, FITTED

@dataclass(frozen=True)
class DinAssumptions:                 # validated: speeds > 0, times >= 0
    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float
    break_s: float = 0.0
    delay_s: float = 0.0
    source: AssumptionSource = AssumptionSource.USER
    label: str | None = None          # e.g. "DIN 33466 standard"

@dataclass(frozen=True)
class ScenarioBreakdown:
    horizontal_s: float
    vertical_s: float
    moving_s: float
    break_s: float
    delay_s: float                    # total_s = moving + break + delay

@dataclass(frozen=True)
class DurationScenario:
    label: str
    speed_multiplier: float
    estimated_duration_s: float
    breakdown: ScenarioBreakdown

@dataclass(frozen=True)
class ScenarioInputs:                 # calculated values used by the method
    distance_m: float
    ascent_m: float
    descent_m: float

@dataclass(frozen=True)
class ScenarioResult:
    method: str                       # registry name, e.g. "din33466"
    method_version: str
    assumptions: DinAssumptions
    algorithm_version: str            # of the analysis used
    params_hash: str
    inputs: ScenarioInputs
    scenarios: tuple[DurationScenario, ...]
    uncertainty_notes: tuple[str, ...]
    timeline: tuple[TimelinePoint, ...]   # Phase 14.1; empty without elevation

@dataclass(frozen=True)
class TimelinePoint:
    distance_m: float                 # along the profile
    elevation_m: float | None
    kind: str                         # start | top | bottom | highest |
                                      # turnaround | end | back (§7.17)
    moving_s: tuple[float, ...]       # one per speed multiplier
```

**Timeline** (Phase 14.1): the method applied to the route from the start
up to the end of each climb section (`top` for a climb, `bottom` for a
descent), the highest point, and the end. Distance, ascent, and descent up
to a point come from the profile bins, scaled so their totals equal the
route's (hysteresis ascent), so the last point equals the scenario's moving
time exactly. Breaks and delay are not placed along the route. A route
with a way back adds `turnaround` at the end of the first leg and, when the
end lies within 200 m of the start, names the end `back` (§7.17); each
takes the place of a point named in the same bin. JSON:
`timeline` with `provenance` `estimated`, `note`, and `points[]`
(`distance_m`, `elevation_m`, `kind`, `moving_s` by scenario label).

**Clock times** (Phase 15.8, ADR-036): with a start time (`HH:MM`,
`parse_start_time` -> seconds after midnight), `clock_times(result,
start_s)` gives per point and scenario start + moving time + (breaks +
delay) x moving time so far / moving time of the route; the end equals
start + estimated duration. JSON: `timeline.start_time` (`HH:MM`),
`timeline.clock_note`, `points[].clock_s` (by scenario label, seconds after
midnight of the start day, rounded to 60 s; above 86400 on the next day);
all null without a start time. CLI `alpha scenarios ID --start HH:MM`; API
`start=HH:MM` (422 when malformed).

**Elevation along the way** (Phase 15.11, ADR-039,
`alpha.domain.heights`): the scenario report's `heights` (provenance
`estimated`; null without a complete elevation profile). `bands[]`, highest
first, only those the route enters: `from_m`, `to_m` (edges at multiples
of `band_m`, 500), `distance_m` (profile bins scaled to the route's
distance), `moving_s` (baseline scenario, no breaks: the method's moving
time up to each bin's end minus up to its start, as the timeline, so the
bands add up to the scenario's moving time; a bin across an edge is split
in proportion to its elevation change). `stretches[]`, in route order: the
`stretch_count` (3) longest by estimated time of the stretches from a low
point to a high point without a fall of more than `stretch_drop_m` (50 m)
below the highest point so far and a net gain of at least
`stretch_min_gain_m` (100 m): `start_distance_m`, `end_distance_m`,
`from_elevation_m`, `to_elevation_m`, `ascent_m`, `descent_m` (the dips
inside), `moving_s`. `params` and `note`.

**Daylight** (Phase 15.9, ADR-037): `alpha.domain.daylight.daylight(day,
lat, lon)` (NOAA approximation; sea-level horizon, zenith 90.833 degrees,
civil 96 degrees) at the route's first point, converted by
`application.daylight.daylight_at_start` with this computer's time zone at
noon of the date (`on_clock` -> `DaylightClock`, seconds after local
midnight). JSON `daylight` (null without a start time or `date`):
`provenance` `calculated`, `date`, `utc_offset` (`+01:00`),
`civil_dawn_s`, `sunrise_s`, `sunset_s`, `civil_dusk_s` (null when the
event does not happen), `polar` (`day` | `night` | null), `note`. With a
start time, `points[].light` per scenario label: `day`, `dawn`, `dusk`, or
`dark` (`light_at`; next-day times use the same daylight). Times only,
never the place. CLI `--date YYYY-MM-DD`; API `date=` (default today with
a start time).

**Plan against activity** (Phase 14.2, `application.scenarios`): when a
comparison pairs a planned route with an activity (either order), the
comparison report carries `plan_against_activity`: `plan_id`,
`activity_id`, `recorded` (observed moving and elapsed time), and
`estimates[]` (provenance `estimated`): the plan's baseline moving time and
faster/slower range with the DIN 33466 standard and, when a personal model
is fitted, with the personal speeds (`source` `preset` or `fitted`). No
breaks; null for two activities or two plans, or without elevation.
Per timeline point (Phase 15.10, ADR-038), `points[]`: `kind`,
`distance_m` along the plan, `estimated_s[]` (baseline moving time from the
start, one per estimate, in the order of `estimates`), `recorded` (moving
and elapsed time from where the activity passed the plan's start to where
it passed the point; null if not passed or without times), and `offset_m`
(straight line from the plan point to the activity's nearest point of the
pass; null: not passed). The points are found in order within
`OverlapParams.point_distance_m` (100 m), each at least
`min_along_share` (0.5) of the plan's distance from the previous one along
the activity, less 100 m. `start_passed` false: recorded times count from
the activity's start. Empty without timestamps.

**Alternatives side by side** (Phase 14.3, `application.alternatives`): two
to four tracks in the order given, each with distance, ascent, descent,
highest point, `steep_m` (gradient bands `< -25`, `25..40`, `>= 40`),
uphill climb count and the largest, the estimates as above, and path type
and surface shares when OSM data is stored. No ranking. JSON: `items[]`,
`osm_available`, `note`.

**Uncertainty notes**:

-   Always: what the estimate does not include.
-   For a preset: that the values are not personal.
-   For fitted assumptions: that they come from the user's activities and
    describe how the user walked then (§7.6 adds what the fit rests on).
-   For a range of preset or user speeds: that it reflects pace only.
    For fitted speeds with their own range: that it is the user's
    variation between hikes.
-   With 0 breaks: that no breaks are included.
-   When the route has distance steeper than 25 %: that steepness beyond
    total ascent and descent is not modelled.

**Observed times** (application layer):

-   An activity shows its own recorded moving and elapsed time.
-   A planned route shows those of every activity linked to it.
-   Each carries an **implied speed multiplier**: DIN baseline moving
    time on that *activity's own* distance and ascent, divided by its
    recorded moving time. This is a single reference point, never
    presented as a personal model.

Scenarios are recomputed on demand and not stored (see §10). JSON:
`alpha.report.scenario_report` (`alpha scenarios --json`).

Invariant tests: lowering any speed never shortens a scenario; breaks
and delay add exactly their duration; moving time scales with
1 / multiplier.

### 7.3 Personal speed baseline (ADR-016)

``` python
@dataclass(frozen=True)
class ActivitySample:          # one eligible activity, one elevation series
    track_id: int
    group: int                 # route group: linked plan's ID, else own ID
    name: str | None
    started_at_utc: datetime | None
    distance_m: float          # jitter-filtered 2D distance (§5.1)
    ascent_m: float
    descent_m: float
    moving_time_s: float       # > 0
    effort: Effort | None = None

@dataclass(frozen=True)
class BaselineParams:
    min_groups: int = 5                     # model 1: distinct routes before fitting
    min_moving_s: float = 1800.0
    activity_types: tuple[str, ...] = ("hiking", "walking")
    reference: DinAssumptions = DIN_33466_STANDARD
    split_min_groups: int = 8               # model 2 (§7.4)
    split_min_ratio_range: float = 1.5      # model 2 (§7.4)
    effort: str = "normal"                  # normal | hard | easy | all (§7.5)
    trend_z: float = 1.96                   # trend checks (ADR-024)
    extrapolation_length_factor: float = 1.5  # "much longer" (ADR-024)
```

These are not analysis parameters: they do not change any analysis and
are not part of `params_hash`. The baseline is fitted with the same
`AnalysisParams` as the request (for example the same elevation series).

-   Per activity (observed ratio):
    `k_i = DIN moving time(reference) / moving_time_s`.
-   Fit (`MultiplierFit`):
    -   `multiplier = exp(mean over groups of mean ln k_i)`;
    -   `spread` = sample standard deviation of the group means of
        `ln k_i`;
    -   `average_interval` = `exp(mean ± t975(n−1)·spread/√n)`;
    -   `single_interval` = `exp(mean ± t975(n−1)·spread·√(1+1/n))`;
        `n` = number of groups.
-   `validation`: leave one route group out. `error_ratio` =
    `predicted / observed − 1` per activity; reported as the median and
    maximum of the absolute value.
-   `assumptions`: the reference speeds × `multiplier`, source `fitted`.
-   Status `not enough data` when `n < min_groups`. Then only the
    per-activity ratios are reported.
-   Exclusions carry a reason: activity type, no timestamps, moving time
    < `min_moving_s`, ascent unknown, or the requested DEM series not
    stored.
-   JSON: `alpha.report.baseline_report` (`alpha baseline --json`,
    `GET /baseline`), under `models.multiplier`.
-   **Trend checks** (`modelling.diagnostics.trend_checks`, ADR-024),
    once model 1 is fitted:
    -   per route group, the mean of `ln k_i` against the mean `ln` of the
        DIN vertical/horizontal time ratio ("steepness") and of the DIN
        reference moving time ("length");
    -   Spearman ρ, with ties at their mean rank;
    -   `flagged` when |ρ| > `trend_z / √(n_routes − 1)`.

    JSON `diagnostics.trends[]`: `against`, `provenance` (`calculated`),
    `spearman_rho`, `threshold`, `n_routes`, `flagged`. Descriptive: no
    fit or estimate changes.

### 7.4 Flat and vertical factors (ADR-017)

-   Per activity, at the reference speeds:
    -   `h_i = distance_m / H · 3600`;
    -   `v_i = (ascent_m / U + descent_m / D) · 3600`.
-   Model: `moving = max(h/kh, v/kv) + min(h/kh, v/kv) / 2`. The ascent
    and descent rates share `kv`, keeping DIN's U : D ratio.
-   Fit (`SplitFit`):
    -   minimises `Σ w_i · ln(pred_i / obs_i)²`, with `w_i = 1 / (size of
        its route group)`;
    -   grid over `ln k` from ln 0.2 to ln 8, step 0.02, then 0.001;
    -   an optimum on the edge gives `not identifiable`.
-   Gates (`BaselineParams`):
    -   `split_min_groups` [8] distinct routes;
    -   `ratio_range` = max/min over groups of the geometric-mean
        `v_i / h_i` must be ≥ `split_min_ratio_range` [1.5], otherwise
        `not identifiable`.
-   Reported:
    -   `horizontal_factor`, `vertical_factor`;
    -   95 % jackknife intervals over route groups;
    -   `residual_spread` (std of group mean log errors, `ddof=2`);
    -   leave-one-route-out `validation`;
    -   `assumptions`: `H·kh`, `U·kv`, `D·kv`, source `fitted`.
-   JSON: `models.split`, with `reason` when nothing is fitted. Each
    activity carries `vertical_horizontal_ratio`, `loo_error_multiplier`,
    and `loo_error_split`.

### 7.5 Effort (ADR-018)

-   `Effort` = `easy` | `normal` | `hard`, a user annotation per activity
    (`TrackRecord.effort`, `ActivitySample.effort`); null = not stated.
-   `BaselineParams.effort` selects what both models are fitted on:
    -   `normal` (default): normal and not stated;
    -   `hard`;
    -   `easy`;
    -   `all`.
-   Activities outside the selection are excluded with the reason
    `effort … (fitting '…' efforts)`, and reported:
    -   `effort_groups`: per label, `n_activities` and the **observed**
        geometric mean of `k_i`;
    -   `pace_vs_models`: per activity, DIN moving time with the fitted
        assumptions / observed moving time, for model 1 and model 2
        (null when a model is not fitted; > 1 = faster than predicted).
-   JSON `effort`: `fitted_on`, `included`, `observed_by_effort`,
    `outside_fit`.

### 7.6 Personal assumptions in scenarios (ADR-019)

-   `personal_assumptions(BaselineView) -> PersonalAssumptions`:
    -   picks the fitted model with the smallest leave-one-route-out
        median error (model 1 on a tie);
    -   raises `BaselineNotFittedError` when none is fitted.
-   `PersonalAssumptions`:
    -   `assumptions` (source `fitted`);
    -   `model` (`multiplier` | `split`);
    -   `n_activities`, `n_routes`, `effort`, `median_abs_error`;
    -   `range_multipliers` = (faster, 1, slower), from the single-hike
        95 % range:
        -   model 1: `single_interval / k`;
        -   model 2: `exp(±t975(n−2)·residual_spread·√(1+1/n))`;
    -   `fitted_track_ids`.
-   `estimate_personal(ws, track_id, params, baseline_params, break_s,
    delay_s, speed_multipliers=None)`: fits with the same `params` as the
    estimate, adds the user's breaks and delay, and adds notes for what
    the fit rests on, what the range means, and whether the track is part
    of the fit.
-   **Extrapolation** (`modelling.diagnostics.extrapolation`, ADR-024):
    the route against the fitted routes of model 2's samples (the same
    routes as model 1's):
    -   `steeper_than_fitted`: its vertical/horizontal ratio is above every
        fitted route's;
    -   `longer_than_fitted`: its DIN reference moving time is above
        `extrapolation_length_factor` × the longest fitted route's.

    Either flag adds an uncertainty note to the scenario and a caveat to
    its explanation.
-   JSON `personal`: `provenance` = `fitted`, `model`, `n_activities`,
    `n_routes`, `effort`, `loo_median_abs_error`, `range_multipliers`,
    `range_meaning`, `synthetic_data` (§7.8), and `extrapolation`
    (`provenance` `calculated`, `route_vertical_horizontal_ratio`,
    `max_fitted_vertical_horizontal_ratio`, `route_reference_moving_s`,
    `max_fitted_reference_moving_s`, `length_factor`,
    `steeper_than_fitted`, `longer_than_fitted`; null without fitted
    routes).

### 7.7 Explanations (ADR-020)

-   `Fact`: `key` (dotted, stable), `label`, `value`, `unit` (`duration`,
    `km`, `m`, `m/h`, `km/h`, `factor`, `percent`, `deg`, `count`, or
    `text`), `provenance` (`calculated`, `estimated`, `observed`,
    `fitted`, `reference`, or `label`), and `display()` (e.g. `3:53 h`,
    `8.33 km`, `x1.46`).
-   `Statement`: `text`, `facts` (the keys it cites), and `caveat`
    (a fixed qualification, never sent to a model and shown verbatim).
-   `explain(topic, report, rewrite=None, model=None, language="English")
    -> Explanation`:
    -   `topic` is `track`, `scenarios`, `elevation`, `baseline`,
        `comparison`, or `paths`;
    -   `report` is the JSON of `alpha scenarios`, `alpha enrich`,
        `alpha baseline`, `alpha compare A B`, or `alpha paths` (`--json`);
    -   for `comparison`, the entry points add the path comparison
        (`alpha paths A B --json`) under `paths` when OSM data exists
        (`report.comparison_explanation_input`), otherwise `paths` is
        null;
    -   for `track` and `comparison`, the entry points add `context`
        (`report.context_report`: `season`, `conditions`, `equipment`;
        for a comparison under `a` and `b`; Phase 12).
-   Track facts (`alpha show ID --json`): `track.id` (text), `route.distance`,
    `route.ascent`, `route.descent`, `track.lowest`, `track.highest`; for
    an activity `track.elapsed`, `track.moving`, `track.stopped`,
    `track.stops` (observed); `gradient.label` and `gradient.most` (the
    largest gradient band), `gradient.steep_up` / `gradient.steep_down`
    (steeper than 25 %); `climb.count` and the largest climb's
    `climb.from`, `climb.to`, `climb.gain`, `climb.mean`, `climb.max`.
    The GPX name is never a fact. Caveats: the elevation series and the
    analysis warnings, verbatim, and for an activity with a season or
    notes a context caveat ("Context: summer (meteorological season of the
    start date); conditions wet, mud; equipment poles. ...").
-   Season and notes are never facts and never reach a model: only a
    caveat names them, with fixed words for the fixed values
    (`SEASON_WORDS`, `CONDITION_WORDS`, `EQUIPMENT_WORDS`); other values
    are left out. The content guard rejects season, condition, and
    equipment words in a model's text unless the reworded draft has them.
-   Path facts (§5.9): `paths.total`, `paths.matched`, `paths.unmatched`
    with `paths.limit`, `paths.not_covered`, `type.<category>`,
    `surface.<group>`, and the longest climb's `climb.from`, `climb.to`,
    `climb.main`. Each type and surface fact has a `term`, the words that
    name it. A fixed caveat says that this is what OSM contributors
    mapped, not a rating.
-   Comparison facts: `a.*` / `b.*` (each track's distance, ascent,
    descent, highest point, moving time, largest gradient-band
    difference, steepest climb), `diff.*` (absolute difference) with
    `dir.*` (`longer`/`shorter`, `more`/`less`, `higher`/`lower`), and
    the track IDs as text. The report's `notes` become caveats, and with a
    season or notes on either track a context caveat for B and A that says
    ALPHA does not use them. Each value is written after its letter
    ("B 554 m, A 1192 m").
    -   With `paths`: `a.paths.on_ways` / `b.paths.on_ways`, and
        `a.type.<category>`, `b.type.<category>`, `a.surface.<group>`,
        `b.surface.<group>` as shares of each track's whole length, each
        after its word and its letter ("forest roads B 46 %, A 31 %"),
        plus the OSM caveat.
    -   OSM's `track` category is "forest roads" in explanations: the bare
        word "track" names the compared GPX tracks.
-   `Explanation`:
    -   `topic`, `statements`;
    -   `source` (`template` | `model`), `model`;
    -   `boundary` (fixed text from ALPHA);
    -   `fallback_reasons` (why a model answer was not used), `facts`.
-   Validation of model text (ADR-020):
    -   cited keys must exist;
    -   durations must match a duration fact within 1 min;
    -   other numbers must match a fact within half a unit of its display
        precision, including derived forms (a factor as a percentage);
    -   forbidden topics are rejected;
    -   at least as many statements as the draft (without caveats);
    -   per statement, every cited numeric fact must be stated, and every
        number must belong to a cited fact or be template wording;
    -   every numeric fact of the draft must reappear;
    -   guards against adversarial text (`alpha.explain.guards`):
        -   a number with a unit must match a fact of that unit, within
            the precision it is written with;
        -   no spelled-out quantities;
        -   numbers next to words of their own meaning (anchors);
        -   no advice, suitability, conditions, certainty, links,
            markup, or instructions;
        -   "measured" / "recorded" only for observed or calculated
            values;
        -   comparisons: an `a.*` / `b.*` value must follow its own
            letter (unless the number is ambiguous), and a statement
            citing `diff.X` must not use a word of the opposite direction
            to `dir.X` (English and German);
        -   terms: in a statement citing several facts with a `term`,
            each value must stand next to its own term, consistently
            before or after it.

        Words that the template's reworded statements use are allowed.
        Caveat text never counts as allowed wording.

        Words the template itself uses are allowed.
-   `language` must be one of `LANGUAGES` (`English`, `German`): the
    languages the word lists cover. The value enters the prompt, so free
    text is refused (CLI choices, API 422).
-   JSON: `alpha.report.explanation_report`: `topic`, `source`, `model`,
    `statements[{text, facts, caveat}]`, `boundary`, `fallback_reasons`,
    `notes`,
    and `facts[{key, label, display, provenance}]`.

### 7.8 Profiles and synthetic data (ADR-021)

-   A **profile** is a data folder with its own `alpha.db` and `files/`.
    `default` is the data directory itself (`data/local/`); others live
    in `<data directory>/profiles/<name>/` with a `profile.json`
    (`{"synthetic": bool}`). Names: `[a-z0-9][a-z0-9_-]{0,31}`. An
    unknown name is an error (`ProfileError`, API 404
    `PROFILE_NOT_FOUND`), never a new empty folder. Terrain tiles stay
    shared in `<data directory>/dem/`.
-   Generated hikes have the GPX activity type `synthetic-hiking`
    (`SYNTHETIC_ACTIVITY_TYPE`). It is not in
    `BaselineParams.activity_types`, so personal profiles exclude them
    with the usual reason.
-   A **synthetic** profile (`Workspace(..., synthetic=True)`) adds
    `synthetic-hiking` to the activity types of its fits. When any fitted
    activity is synthetic:
    -   `BaselineView.synthetic_track_ids` lists them; the baseline report
        has `synthetic_data: true` and `synthetic_track_ids`;
    -   `PersonalAssumptions.synthetic_data` is true, the assumptions'
        label ends with `[synthetic data]`, and the scenario report's
        `personal.synthetic_data` is true with an uncertainty note;
    -   explanations add a caveat that the speeds describe no real
        person (never sent to a model).
    -   in explanations, the activity and route counts are labels, not
        observed values, so model text calling them "recorded" is
        rejected. In personal fits they are observed.
-   `GET /health` reports `profile`, `synthetic_data`, and `osm_data`
    (OpenStreetMap path data is stored, so the page can skip path requests);
    `GET /profiles` lists names and flags (no folder paths);
    `PUT /profile {"name"}` switches the active profile of the running
    server.

### 7.9 Progress (ADR-026)

``` python
@dataclass(frozen=True)
class ProgressParams:             # not part of AnalysisParams or its hash
    min_climb_gain_m: float = 100.0  # > 0; climbs below it are no "best"
```

-   One point per activity of the personal models' types, by start time
    (undated last):
    -   `speed_factor` (observed) = DIN 33466 moving time at the standard
        speeds / recorded moving time; null without moving time or
        elevation;
    -   `route` = the linked plan's ID, else the activity's own (the
        route group of ADR-016); `in_fit` = used by model 1;
    -   `season`, `conditions`, `equipment` as on the track record, for
        colouring and highlighting on the page (descriptive only).
-   Months and years: calendar month or year of the start in UTC; sums
    of known values with `ascent_known` / `moving_known` counts; null if
    none is known.
-   Bests (observed): `longest`, `most_ascent`, `highest`,
    `longest_moving`, `fastest_climb`. Fastest climb = net ascent / time
    spent in the climb's profile bins (stops included), over uphill climb
    sections with at least `min_climb_gain_m`; every bin needs a time. Ties
    go to the earlier activity.
-   Repeated routes: route groups with two or more activities, in date
    order.
-   Same line, by shape (calculated, ADR-032): groups of activities that
    each follow every other member's line by at least `min_share` (the
    smaller `overlap` share, both ways; complete linkage). Members are in
    date order; `direction` is relative to the first: `same`, `reversed`,
    or `unclear` (out-and-back, or too little in common). `route` is the
    plan grouping above. Descriptive only: not used by the personal models.

``` python
@dataclass(frozen=True)
class RouteGroupParams:           # not part of AnalysisParams; provisional
    max_distance_m: float = 50.0  # reach, as plan suggestions
    sample_spacing_m: float = 25.0
    min_share: float = 0.8        # (0, 1]; both ways
    direction_share: float = 0.7  # (0.5, 1]; steps that go one way
    direction_min_steps: int = 4  # >= 1; fewer: unclear
```

-   JSON (`alpha progress --json`, `GET /progress`): `format_version`,
    `synthetic_data`, `params` (`min_climb_gain_m`,
    `same_line_min_share`, `same_line_max_distance_m`), `reference`,
    `fitted` (model 1's status, effort, counts, factor, 95 % intervals),
    `activities[]`, `months[]`, `years[]`,
    `bests[]` (with `climb` for the fastest climb), `repeated_routes[]`,
    `repeated_climbs[]` (16.3: `provenance`, `min_share`, `attempts[]`
    as §7.18 without the comparison to a reference),
    `same_line_routes[]` (`provenance`, `min_share` = weakest match,
    `activities[]` with `direction`, `route`, `moving_time_s`,
    `speed_factor`), `left_out[]` with reasons, and `notes`. No trend is
    stated.

### 7.10 Context factors (Phase 12.4, ADR-030)

``` python
@dataclass(frozen=True)
class ContextParams:              # gates, from the simulation study
    min_with: int = 8             # activities with the note
    min_with_routes: int = 5
    min_without_routes: int = 5
    max_overlap: float = 0.7      # |correlation| of two notes' indicators

def fit_context_factors(samples: list[ContextSample], params, baseline) -> ContextFit
```

-   Notes as keys `condition:<value>` / `equipment:<value>`; snow and ice
    are one key, `condition:snow_or_ice` (Phase 15.7); the season is not a
    note in the fit.
-   Model: `ln k_i = ln k + sum_j b_j x_ij`, least squares on model 1's
    fitted activities; factor `exp(b_j)` = pace with / without the note
    (fitted); 95 % interval cluster-robust by route, t on routes - 1;
    leave-one-route-out median error with and without the notes.
-   Per note: `status` (`fitted`, `not enough data`, `not identifiable`),
    `n_with`, `n_with_routes`, `n_without_routes`, `factor`,
    `interval_95`, `overlaps_with`.
-   JSON: `context_factors` in the baseline report (`status`,
    `provenance` `fitted`, `n_activities`, `n_routes`, `requirements`,
    `multiplier_without_notes`, `factors[]`, `validation`, `note`).
    Descriptive; not used in scenarios or explanations.

### 7.11 Weather of a past activity (Phase 12.3, ADR-029)

``` python
GRID_DEG = 0.1                    # the location sent is snapped to this grid
def coarse_location(lat_deg, lon_deg, grid_deg=GRID_DEG) -> tuple[float, float]

@dataclass(frozen=True)
class HourlyWeather:              # from the archive; None where it has none
    time_utc_s: tuple[int, ...]   # hour t, UTC
    temperature_c: tuple[float | None, ...]      # instant at t, 2 m
    precipitation_mm: tuple[float | None, ...]   # sum over (t - 1 h, t]
    snowfall_cm: tuple[float | None, ...]        # sum over (t - 1 h, t]
    wind_speed_m_s: tuple[float | None, ...]     # instant, 10 m
    wind_gusts_m_s: tuple[float | None, ...]

def summarise(hourly, start_utc_s, end_utc_s) -> WeatherSummary
```

-   Location sent: the centre of the track's bounding box, snapped to
    the 0.1 degree grid; dates: the UTC dates of the first and last
    timestamp. Only activities with timestamps.
-   Window: instant values at the hours from the one at or before the
    start to the one at or after the end; sums over the hours whose
    preceding hour overlaps the activity.
-   `WeatherSummary`: `hours`, `temperature_min_c` / `_max_c` / `_mean_c`,
    `precipitation_mm`, `wet_hours` (at least 0.1 mm), `snowfall_cm`,
    `wind_max_m_s`, `gusts_max_m_s`. A value is null when any hour it
    needs is missing, never zero.
-   JSON (`alpha weather ID --json`, `GET`/`POST /tracks/{id}/weather`):
    `format_version`, `track`, `request` (`host`, `first_date`,
    `last_date`, `grid_deg`), `stored`, `source` (`name`, `model`,
    `attribution`, `url`, `licence_url`, `retrieved_at_utc`,
    `cell_elevation_m`), `provenance` (`estimated`), `summary`,
    `hourly[]` (the window with an hour on each side), and `notes`. No
    coordinates.

### 7.12 Suggested plan (Phase 13.3) and suggested activities (Phase 15.4)

``` python
@dataclass(frozen=True)
class OverlapParams:
    max_distance_m: float = 50.0     # GPS error plus planning on a map
    sample_spacing_m: float = 25.0
    min_share: float = 0.6           # both ways: a suggestion

def overlap(a: Track, b: Track, params) -> Overlap  # a_on_b, b_on_a, score = min
```

-   Both lines are resampled every `sample_spacing_m` within each source
    segment (never across a gap), in a local flat projection. A sample
    follows the other line when it lies within `max_distance_m` of one of
    its pieces; direction does not matter.
-   `suggest_plans`: every stored planned route against the activity;
    plans with both shares at least `min_share`, best `score` first, at
    most 3. Nothing is linked; the user confirms (`alpha edit ID
    --planned-track N`, or "Link to #N" on the page).
-   JSON: `track_id`, `linked_plan_id`, `plans_compared`, `provenance`
    (`calculated`), `params`, `suggestions[]` (`plan_id`, `name`,
    `activity_on_plan`, `plan_walked`, `linked`). No coordinates.
-   `suggest_activities` (Phase 15.4): the same from a planned route. Every
    stored activity with both shares at least `min_share`, linked to this
    plan, to another, or to none; all of them (a plan can be walked many
    times), best `score` first (to 3 decimals), then by date. Only for
    planned routes (409 otherwise). Nothing is linked; the page's "Link"
    sets the activity's plan, also when it was linked to another.
-   JSON (`alpha suggest-activities PLAN --json`, `GET
    /tracks/{id}/activity-suggestions`): `plan_id`, `activities_compared`,
    `provenance` (`calculated`), `params`, `suggestions[]` (`track_id`,
    `name`, `started_at_utc`, `activity_on_plan`, `plan_walked`,
    `linked_plan_id`, `direction` `same` / `reversed` / `unclear` against
    the plan, as ADR-032). No coordinates.

### 7.13 Data check (Phase 13.5)

-   Per track, issues with `code`, `message`, and `to_fix`: a guessed kind
    (`KIND_GUESSED`), an activity without times (`NO_TIMES`), a likely
    duplicate (`LIKELY_DUPLICATE`, the 13.1 rule over the whole library),
    and ALPHA's reading and analysis warnings (recorded elevation).
    `RECORDING_GAP`, `GPS_JUMP_DETECTED`, `ELEVATION_SPIKE_DETECTED`,
    `DUPLICATE_POINTS`, `SOURCE_SEGMENT_GAP`, and `GRADIENT_OUTLIER` are
    recording notes (`to_fix` false): usual for GPS and handled by the
    analysis.
-   `unnoted_activity_ids`: activities without an effort, or without any
    condition or equipment.
-   JSON: `format_version`, `tracks_checked`, `items[]` (`track_id`,
    `name`, `kind`, `issues[]`), `unnoted_activity_ids`. Nothing is changed.

### 7.14 Plan export with estimated times (Phase 14.5, ADR-031)

-   `export_plan(ws, track_id, params, personal=False)`: planned routes
    only (`INVALID_EDIT` otherwise); personal speeds must be fitted
    (`BASELINE_NOT_FITTED`, no fallback).
-   GPX 1.1, creator `ALPHA (alpha-gpx)`: the track's points as read
    (`ele_raw_m`, no `<time>`), one `<trkseg>` per source segment, and a
    `<wpt>` per timeline point after the start (§7.2: `top`, `bottom`,
    `highest`, `turnaround`, `end`, `back`). With a way back (§7.17) the
    track is the whole route as walked.
-   Waypoint position: `positions_at(track, distances_m, min_step_m)`,
    linear between the neighbouring points at the timeline's
    `distance_m` on the profile axis; `<ele>` is the interpolated
    recorded elevation, rounded to 0.1 m.
-   Waypoint `name`: "Top of climb N" / "Bottom of descent N" / "Highest
    point" / "Turnaround" / "End" / "Back at the start", then ", about H:MM h" (baseline moving time from the
    start, rounded to 5 min). `desc`: the time to the minute, the range
    (fastest to slowest scenario), the assumptions, km, elevation of the
    analysis series, "An estimate, not a schedule."
-   With a start time (`--start HH:MM`, `start=`; ADR-036) and optional
    breaks (`--break-min`, `break_min=`): names carry the clock time
    (", about HH:MM", rounded to 5 min, "+1 d" on the next day), the
    description the clock range and the moving time.
-   CLI `alpha export-plan ID --out FILE [--force] [--personal] [--start
    HH:MM] [--break-min N]`; API
    `GET /tracks/{id}/export.gpx?assumptions=standard|personal&start=&break_min=`
    (`application/gpx+xml`, attachment
    `alpha_plan_{id}[_personal]_times.gpx`).

### 7.15 Pacing (Phase 15.2, ADR-033)

``` python
@dataclass(frozen=True)
class PacingParams:               # not part of AnalysisParams or its hash
    parts: int = 3                # 2-10 equal stretches of distance

def pacing(track, analysis, params) -> Pacing | None   # None: no usable time
```

-   Moving seconds per profile bin: the moving steps of ADR-007
    (`timing.step_states`) as a cumulative clock, interpolated along the
    bins' distance axis per source segment (as `elapsed_s` in §5.3).
    `not_moving_s` = `elapsed_s` − moving, at least 0: stops and recording
    gaps inside a source segment.
-   Bands: every gradient band of §5.6 plus `unknown`, in band order,
    empty ones included. `speed_m_s` = distance / moving time;
    `vertical_m_h` = Σ |elevation change| of its bins / moving hours; null
    when the moving time is 0 or the elevation is unknown.
-   Parts: bins by midpoint into `parts` equal stretches (fewer when the
    track has fewer bins). `ascent_m` / `descent_m` = the bins' positive /
    negative changes, scaled to the activity's ascent / descent;
    `din_moving_s` = DIN 33466 standard for the part's distance, ascent, and
    descent; `speed_factor` = `din_moving_s` / `moving_s`. Null without
    elevation.
-   `last_to_first` = speed factor of the last part / of the first; null
    if either is unknown or there are fewer than two parts. Descriptive,
    no cause is stated; synthetic noise floor about 0.82–1.07
    (`LAST_TO_FIRST_CHANCE`, for 3 parts). `last_to_first_beyond_chance`:
    outside that range; null when the ratio is unknown or `parts` is not
    3 (`chance_range` is then null too).
-   JSON (`alpha pacing ID --json`, `GET /tracks/{id}/pacing?parts=`):
    `format_version`, `track`, `provenance` (`calculated`), `analysis`,
    `elevation_series`, `params`, `unknown_reason` (planned route or no
    usable timestamps; then `bands` and `parts` are empty),
    `moving_time_s`, `bands[]`, `parts[]`, `last_to_first`,
    `last_to_first_beyond_chance`, `chance_range`, `notes`. No
    coordinates.

### 7.16 Walks of the same line (Phase 15.3, ADR-034)

``` python
@dataclass(frozen=True)
class LineComparisonParams:       # not part of AnalysisParams or its hash
    stretches: int = 5            # 2-20 equal stretches of the reference
    max_distance_m: float = 50.0  # as ADR-032
    sample_spacing_m: float = 25.0
    min_share: float = 0.8        # members: both ways, as ADR-032
    max_skip_bins: int = 3        # reference bins one walk bin may move on
    min_coverage: float = 0.8     # of a stretch, for a factor or difference

def compare_line(reference, others, params) -> LineComparison | None
```

-   Members: `route_groups.followers`, the activities whose line and the
    reference's follow each other by at least `min_share` (overlap score,
    §7.12), ordered by date after the reference.
-   Alignment: each walk's profile bins to the reference's bins at their
    midpoints; the monotone path with the smallest summed distance, each
    capped at `max_distance_m`, at most `max_skip_bins` per step, wrapping
    on a loop, resuming anywhere after a recording gap. Reversed when the
    fit against the reversed reference is less than half as far off.
-   Stretches: the reference's bins by midpoint into `stretches` equal
    stretches; `ascent_m` / `descent_m` scaled as in §7.15.
-   Per walk and stretch: `moving_s` and `not_moving_s` of the bins
    matched to it (moving clock of §7.15); `coverage` = share of the
    stretch's reference bins within `max_distance_m` of the walk's bins;
    `din_moving_s` for the stretch in the walk's direction (ascent and
    descent swapped when reversed) and `speed_factor` = `din_moving_s` /
    `moving_s`, null below `min_coverage`; `vs_reference_s` = moving time
    minus the reference's, walks the same way only, null below
    `min_coverage` in either; `vs_reference_min` = the difference of the
    two times in whole minutes as shown (half up), so a page's cells add
    up; `beyond_chance` = the ratio to the reference's time is outside
    `STRETCH_CHANCE` for this number of stretches (measured for 3, 5, and
    10; null otherwise, and for walks without a difference). Bins farther than `max_distance_m` from
    their matched bin count as `outside_moving_s` / `outside_not_moving_s`.
-   JSON (`alpha same-line ID --json`, `GET
    /tracks/{id}/same-line?stretches=`): `format_version`, `track`,
    `provenance` (`calculated`), `analysis`, `elevation_series`, `params`,
    `chance_range`, `unknown_reason` (planned route, no usable
    timestamps, or no other activity follows its line),
    `activities_compared`, `stretches[]`,
    `walks[]` (the reference first, `reference`, `direction` `same` /
    `reversed`, `share`, `moving_time_s`, outside times,
    `start_distance_m` and `end_distance_m`: the middle of the reference
    bin matched by the walk's first and last bin near the line, along the
    reference, null when never near it (16.1), `stretches[]`),
    `left_out[]` (followers without timestamps or without the DEM series),
    `notes`. Distances along the reference and times only; no coordinates.

### 7.17 Way back of a planned route (Phase 15, ADR-035)

-   `ReturnWay` (`alpha.domain.track`): `same` (the route reversed) or
    `plan` (another planned route, `return_track_id`). Set by the user
    only (`alpha edit ID --return same|ID|none`, `PATCH /tracks/{id}`
    with `return_way`, `return_track_id`, `clear_return`); stored in
    `plan_returns` (§10). ALPHA never chooses a way.
-   `alpha.domain.route`: `there_and_back(track)` appends the reversed
    points without repeating the turnaround and continues the last source
    segment through it; `with_way_back(route, back)` appends the second
    plan as new source segments (the gap is never counted), reversed when
    its end lies nearer the route's end than its start. Timestamps are
    NaN. `JoinedRoute`: `track`, `turnaround_index`, `back_reversed`,
    `gap_m`, `end_to_start_m`.
-   What is analysed (`application.tracks.track_for_analysis`): the joined
    route, with the elevation series of `params.elevation` for both legs
    (a DEM series needs a DEM profile of both; no fallback). Every view
    (summary, profile, climbs, paths, scenarios, timeline, comparison,
    alternatives, sheet, export, map geometry) therefore covers the whole
    hike. The stored points are unchanged.
-   Checks: planned routes only, at least two points each; the second plan
    must be planned and start or end within `MAX_RETURN_GAP_M` (1000 m,
    straight line) of the route's end (a check of the user's choice, not
    an analysis parameter).
-   Cached analyses are dropped when the way back changes, and for every
    plan coming back by a track whose analyses are dropped. A track that
    stops being a plan loses its way back, and so do the plans that came
    back by it; deleting the second plan's file removes the way back.
-   `route` in the stored track report (planned routes; null otherwise):
    `return_way`, `return_track_id`, `end_to_start_m` (straight line, as
    analysed), `turnaround_distance_m` (on the profile), `back_reversed`,
    `gap_m`, and `legs[]` (`track_id`, `reversed`, `distance_m`,
    `ascent_m`, `descent_m`: each leg analysed alone in the direction
    walked). Distances only, never coordinates.

### 7.18 Every walk up a climb (Phase 16.3, ADR-040)

-   For each uphill climb section of one track (an activity or a plan):
    the uphill climb sections of the stored activities that are the same
    climb by shape (§5.5), the track's own first, then by date. A lap of
    the same activity counts too.
-   Activities whose bounding box is not within `max_distance_m` of the
    track's are skipped before any analysis is loaded. Nearby activities
    without timestamps, or without the chosen DEM series, are listed in
    `left_out` with the reason.
-   Per walk (`domain.climb_performance.ClimbAttempt`, calculated):
    -   `moving_time_s`: the moving clock of pacing (ADR-033) over the
        section's profile bins; stops and recording gaps apart; null for a
        plan;
    -   `elapsed_time_s`: the time in those bins, stops included;
    -   `ascent_rate_m_h`: the section's net gain per moving hour;
    -   `din_moving_s`: DIN 33466 standard moving time for the section's
        length and its ascent and descent (per bin, scaled to the
        activity's own totals, as pacing);
    -   `speed_factor`: `din_moving_s / moving_time_s`;
    -   `vs_reference_s`: the moving time minus the track's own, and
        `beyond_chance` when the ratio lies outside `CLIMB_CHANCE` = (0.91,
        1.10), the 10–90 % range of one climb between walks by the same
        generated hiker (`scripts/eval_same_climb.py`).
-   JSON: `format_version`, `track`, `kind`, `provenance`, `analysis`,
    `elevation_series`, `params` (`min_share`, `max_distance_m`),
    `chance_range`, `activities_compared`, `climbs[]` (`index`,
    `start_distance_m`, `end_distance_m`, `gain_m`,
    `mean_gradient_percent`, `attempts[]`: `track_id`, `name`,
    `started_at_utc`, `reference`, `effort`, `conditions`, `climb_index`,
    `share`, `length_m`, `gain_m`, the times above), `left_out[]`,
    `notes`. Distances along each track and times; never coordinates.
-   Descriptive only: how long a walk took on a climb, not why.

### 7.19 Data export (Phase 17.2)

-   `alpha export-data --out DIR|FILE.zip [analysis options]` and `GET
    /export.zip?elevation=` (a ZIP with the folder
    `alpha_export_<YYYYMMDD-HHMM>/`). A local file the user asked for;
    nothing is sent. `--out` must be a new or empty folder, a folder with
    an earlier export (`--force` replaces it, its old reports included),
    or a `.zip` file.
-   `tracks.csv` (UTF-8 with a byte-order mark, comma-separated, a dot as
    decimal mark, one header row), one row per stored track by id. Columns
    (`report.DATA_EXPORT_COLUMNS`): `track_id`, `name`, `kind`,
    `kind_inferred_by`, `activity_type`, `source_file`, `source_type`
    (`trk`, `rte`, `fit`), `started_at_utc`, `season`, `effort`,
    `conditions` and `equipment` (`;`-separated), `planned_track_id`,
    `return_way`, `return_track_id`, `elevation_series`, `distance_m`,
    `ascent_m`, `descent_m`, `min_elevation_m`, `max_elevation_m`,
    `elapsed_time_s`, `moving_time_s`, `stopped_time_s`,
    `recording_gap_s` (§6 summary, rounded to 0.1 m and 1 s; elapsed =
    moving + stopped + gaps), `speed_factor_din` (DIN 33466 standard
    moving time / recorded moving time, as in Progress but always against
    the standard speeds), `warning_count`, `values_missing_reason`.
-   Empty means unknown, never 0. A track without the chosen DEM series
    keeps its row, without values and with the reason in
    `values_missing_reason`.
-   `trips.csv` (same format, `report.TRIP_EXPORT_COLUMNS`): one row per
    trip day: `trip_id`, `trip_name`, `first_date`, `day`, `date`,
    `start_time`, `planned_track_id`, `activity_track_id`. Track ids
    only; the values are in `tracks.csv`.
-   `reports/track_<id>.json`: the stored track report (`alpha show
    --json`) of each track with values. `manifest.json`: `format_version`,
    `package_version`, `algorithm_version`, `created_at_utc`, `elevation`,
    `params_hash`, `tracks`, `trips`, `without_values[]`, `files`,
    `columns`, `trip_columns`, `note`.
-   Never coordinates, places, or GPX text (tested on every exported
    file); the original files are kept by `alpha backup` (§10).

### 7.20 Trips (Phase 17.3, ADR-042)

-   A trip: a name, an optional first date, and days in order. A day has
    a planned route (kind `planned`), an activity (kind `activity`), or
    both, and an optional start time.
-   `alpha trip show ID [--personal] [--json]` and `GET
    /trips/{id}?assumptions=standard|personal`: every day's plan estimated
    alone (as `alpha scenarios` for that plan) with the same assumptions;
    personal speeds without a fit are an error, never the standard.
-   Per day (`days[]`): `position`, `date` (first date + position − 1, or
    null), `start_time`/`start_s`, `plan` and `activity` (`track_id`,
    `name`), `estimate` (estimated: `distance_m`, `ascent_m`, `descent_m`,
    `moving_s` and `duration_s` by scenario label, `end_clock_s` and
    `end_light` with a start time, `elevation_series`, `extrapolation`
    with personal speeds, `uncertainty_notes`), `estimate_problem`,
    `daylight` (§7.2, at the plan's start on the day's date),
    `recorded` (observed values of the activity), `recorded_problem`,
    `follows_plan`, `recorded_minus_estimate_s` (recorded moving time
    minus the baseline estimate).
-   `totals`: `days`; `estimated` (`days`, `distance_m`, `ascent_m`,
    `descent_m` as `{value, days}`, `moving_s` and `duration_s` by
    label); `recorded` (`days`, the same values as `{value, days}`). A
    total adds the days that have the value and says how many.
-   Top level: `format_version`, `trip` (`id`, `name`, `first_date`,
    `days`, `created_at_utc`), `elevation`, `assumptions`, `personal`
    (without `extrapolation`, which is per day), `notes`.
-   `alpha trip list --json` and `GET /trips`: `trips[]` with the same
    `trip` fields and `day_tracks[]` (`position`, `planned_track_id`,
    `activity_track_id`).
-   Each day on its own: no tiredness or recovery across days. Never
    coordinates.

## 8. Data quality

### 8.1 Read errors (`alpha.gpx.reader.GpxReadError`)

Raised only when nothing can be read. Everything else is a warning.

| Code | Cause |
|---|---|
| `EMPTY_FILE` | Zero bytes |
| `FILE_TOO_LARGE` | Above `max_bytes` (default 50 MB) |
| `UNSUPPORTED_ENCODING` | Declared encoding unknown to Python |
| `DECODE_ERROR` | Bytes invalid for the detected encoding |
| `INVALID_XML` | Not well-formed XML |
| `INVALID_GPX` | Well-formed XML that gpxpy rejects (e.g. non-numeric `lat`) |

Encoding is taken from the byte-order mark, then the XML declaration,
else UTF-8. gpxpy itself ignores the declaration, so the reader decodes.

### 8.2 Warnings

Thresholds live in `QualityParams` (provisional defaults in brackets).

``` python
@dataclass(frozen=True)
class QualityParams:
    gap_threshold_s: float = 60.0
    jump_speed_m_s: float = 5.0          # hiking
    max_vertical_speed_m_s: float = 3.0  # reference activities peak at 1.4 m/s
    source_segment_gap_m: float = 100.0
```

| Code | Trigger | Raised by |
|---|---|---|
| `NO_TRACKS` | No `<trk>` or `<rte>` with at least one valid point | reader (file) |
| `INVALID_COORDINATE` | Latitude/longitude missing, non-finite, or out of range; point excluded. Indices are positions in the file | reader (track) |
| `INSUFFICIENT_POINTS` | Fewer than 2 points | `check_track` |
| `MISSING_ELEVATION` | Any point without `<ele>`; coverage % reported | `check_track` |
| `MISSING_TIMESTAMPS` | Some but not all points have `<time>` | `check_track` |
| `DUPLICATE_POINTS` | Consecutive points with identical coordinates, elevation and time | `check_track` |
| `NON_MONOTONIC_TIME` | Timestamp not later than the previous one (exact duplicates excluded) | `check_track` |
| `RECORDING_GAP` | Step duration > `gap_threshold_s` [60 s] within a source segment | `check_track` |
| `GPS_JUMP_DETECTED` | Step speed > `jump_speed_m_s` [5 m/s] within a source segment | `check_track` |
| `ELEVATION_SPIKE_DETECTED` | Vertical speed > `max_vertical_speed_m_s` [3 m/s] within a source segment | `check_track` |
| `SOURCE_SEGMENT_GAP` | Boundary between source segments spans > `source_segment_gap_m` [100 m] | `check_track` |
| `KIND_INFERRED` / `ELEVATION_SOURCE_INFERRED` | Value guessed by heuristic, not stated by the user | `check_track` |
| `GRADIENT_OUTLIER` | Profile-bin gradient steeper than ±`gradient_outlier_percent` [100 %]; uses `bin_indices` | `analyse` |
| `ELEVATION_DRIFT` | Smoothed recorded-minus-reference difference (median per 100 m, rolling median over 500 m) spans ≥ `warn_range_m` [20 m] (ADR-014) | `compare_elevation` (elevation check only) |

Conventions:

-   Point indices refer to the track arrays; for step-based warnings
    the index is the first point of the step. Analysis warnings refer
    to profile bins through `bin_indices` instead.
-   Time-based checks need both timestamps of a step, so planned routes
    never get them.
-   Steps that cross a source-segment boundary are excluded from gap,
    jump, and spike checks.
-   Points are never silently dropped. An excluded point is counted in
    a warning with its index.

## 9. Provenance categories

Used consistently in code, API, and UI (matching PROJECT_VISION.md):

-   **Observed:** present in the GPX: coordinates, timestamps, raw
    elevation.
-   **Calculated:** deterministically derived: distance, ascent,
    gradient, moving time.
-   **Estimated:** produced by a method with assumptions: scenario
    durations.
-   **Fitted:** derived from the user's own activities by
    `alpha.modelling`: personal speeds, their ranges and errors. Always
    reported with the number of activities and routes it rests on.
-   **Unknown:** not available or not inferable: e.g. moving time of a
    planned route. Represented as `None`, never zero.

## 10. Persistence (SQLite, MVP; ADR-002)

Implemented in `alpha.persistence.schema` (schema version 7; additive
upgrades from older versions run automatically). The data
directory of a profile (default `data/local/`, git-ignored; §7.8) holds
`alpha.db` and `files/<sha256>.gpx`, an unmodified copy of every imported
file. IDs are
integers. Times are stored as naive UTC.

``` text
meta (schema_version)
source_files 1 ── * tracks 1 ── * track_points
                    tracks 1 ── * analyses 1 ── * profile_bins
                                 analyses 1 ── * climb_sections
                    tracks 1 ── * dem_profiles        (one per dataset)
                    tracks 1 ── * terrain_slopes      (one per dataset)
                    tracks 1 ── 0..1 track_annotations
                    tracks 1 ── * track_tags          (conditions, equipment)
                    tracks 1 ── 0..1 track_weather    (archive lookup, ADR-029)
                    tracks (planned) 1 ── 0..1 plan_returns ── 0..1 tracks (planned)
                    tracks (activity) * ── 0..1 tracks (planned)   via planned_track_id
                    trips 1 ── * trip_days ── 0..1 tracks (planned), 0..1 tracks (activity)
```

Schema history: 1 (Phase 3); 2 added `dem_profiles`; 3 added
`terrain_slopes`; 4 added `track_annotations`; 5 added `track_tags`; 6
added `track_weather`; 7 added `plan_returns`; 8 added `trips` and
`trip_days`. Each upgrade only adds
tables and runs automatically on first use (ADR-002), after a copy of the
database in `backups/alpha-<UTC time>-before-schema-<n>.db` beside it.

Backups (`alpha backup`): `<data dir>/backups/alpha-YYYYMMDD-HHMMSS-<reason>.db`
(reason `manual`, `before-restore`, or `before-schema-<n>`), made with
SQLite's online backup; original GPX and FIT files once each in
`backups/files/<sha256>.gpx` (or `.fit`). A restore checks the file (integrity, schema
not newer than this ALPHA), copies the current database first, and puts
back the original files the restored database refers to.

### `source_files`

-   `id`, `sha256` (unique; makes imports idempotent),
    `original_filename`, `stored_path` (relative to the data dir),
    `size_bytes`
-   `creator`, `gpx_version`, `waypoint_count`, `parser_name`,
    `parser_version`, `warnings_json` (file-level), `imported_at_utc`
-   FIT files (ADR-041): stored as `files/<sha256>.fit`; `creator` "FIT
    (manufacturer)", `gpx_version` null, `waypoint_count` 0,
    `parser_name` `alpha.fit`.

### `tracks`

-   `id`, `source_file_id` (cascade), `gpx_element` (`trk` | `rte` |
    `fit`: a FIT activity file, ADR-041),
    `index_in_element`
-   `name`, `activity_type`
-   `kind`, `kind_inferred_by`, `elevation_source`,
    `elevation_source_inferred_by` (`user` after `alpha edit`)
-   `planned_track_id` (nullable; set by the user to link an activity to
    the plan it followed; set to NULL when the plan is deleted)
-   `point_count`, `source_segment_count`, `has_elevation`,
    `has_timestamps`, `started_at_utc`, `read_warnings_json`

### `track_points` (WITHOUT ROWID, PK `track_id, idx`)

-   `track_id`, `idx`, `source_segment`, `lat_deg`, `lon_deg`,
    `ele_raw_m` (NULL = missing), `time_utc_s` (POSIX seconds; NULL =
    missing)

Relational rows are acceptable at this scale (≈25k points per long
activity). The original GPX remains the source of truth.

### `analyses` (unique `track_id, algorithm_version, params_hash`)

-   `id`, `track_id` (cascade), `algorithm_version`, `params_hash`,
    `params_json`
-   one column per `TrackSummary` field
-   `gradient_distribution_json`, `warnings_json`, `created_at_utc`

A cache: missing rows are computed on demand. Rows are deleted when the
user edits the track's kind or elevation source.

### `profile_bins` (WITHOUT ROWID, PK `analysis_id, bin_index`)

-   `start_distance_m`, `end_distance_m`, `ele_start_m`, `ele_end_m`,
    `ele_change_m`, `gradient_percent`, `elapsed_s`

### `climb_sections` (WITHOUT ROWID, PK `analysis_id, section_index`)

-   `direction`, `start_distance_m`, `end_distance_m`,
    `elevation_change_m`, `mean_gradient_percent`,
    `max_bin_gradient_percent`, `start_bin`, `end_bin`

### `dem_profiles` (schema 2, unique `track_id, dataset_id`; ADR-012)

-   `track_id` (cascade), `dataset_id`, `dataset_name`, `resolution_m`,
    `surface`, `vertical_datum`, `attribution`, `sample_spacing_m`,
    `tiles_json`, `retrieved_at_utc`, `created_at_utc`, `point_count`
-   `elevation_blob`: one float64 (little-endian) per track point; NaN =
    no data

### `terrain_slopes` (schema 3, unique `track_id, dataset_id`; ADR-015)

-   `track_id` (cascade), `dataset_id`, `baseline_m`, `sample_spacing_m`,
    `created_at_utc`, `point_count`
-   `slope_blob`: one float64 (little-endian) per track point, degrees;
    NaN = unknown

### `track_annotations` (schema 4; ADR-018)

-   `track_id` (primary key, cascade), `effort` (`easy` | `normal` |
    `hard` | null), `updated_at_utc`
-   User annotations that the GPX does not contain; set only by
    `alpha edit` / `PATCH`, never inferred.

### `track_tags` (schema 5; ADR-028)

-   Primary key `track_id` (cascade), `category` (`condition` |
    `equipment`), `tag` (a value of `Condition` / `Equipment`);
    `updated_at_utc`.
-   One row per noted value; set only by `alpha edit --conditions /
    --equipment` or `PATCH /tracks/{id}`, never inferred.

### `track_weather` (schema 6; ADR-029)

-   Primary key `track_id` (cascade); `source` (`open-meteo`), `model`
    (`best_match`), `grid_deg`, `cell_elevation_m`, `attribution`,
    `hourly_json` (the `HourlyWeather` columns), `retrieved_at_utc`.
-   Written only by `alpha weather ID --yes` or `POST
    /tracks/{id}/weather`. The location that was sent is not stored.

### `plan_returns` (schema 7; ADR-035)

-   Primary key `track_id` (cascade); `way` (`same` | `plan`),
    `return_track_id` (nullable, cascade: deleting the second plan removes
    the way back), `updated_at_utc`.
-   Set only by `alpha edit --return` or `PATCH /tracks/{id}`.

### `trips`, `trip_days` (schema 8; ADR-042)

-   `trips`: `id`, `name`, `first_date` (nullable), `created_at_utc`.
-   `trip_days`: `id`, `trip_id` (cascade), `position` (1, 2, …; unique
    per trip), `planned_track_id` and `activity_track_id` (nullable, `SET
    NULL` when the track is deleted: the day stays), `start_s` (seconds
    after local midnight, nullable).
-   Written only by `alpha trip …` and the `/trips` endpoints.

DEM tiles themselves are cached as files in `<data dir>/dem/<dataset>/`
with a JSON sidecar (bounds, retrieval time). Local tiles (`BY_DGM1`) are
indexed in `_index.json` (ADR-013).

### `scenarios` (deferred; not created, ADR-005)

-   `id`, `analysis_id`, `method`, `method_version`, `assumptions_json`,
    `results_json`, `created_at_utc`

Deleting a source file cascades to all derived rows and removes the
stored GPX copy.
