"""Pydantic schemas of the HTTP API (DATA_MODEL.md §6.1, ADR-011).

Responses are produced by ``alpha.report`` (the single place that turns domain
results into JSON) and validated against these models. ``extra="forbid"``
makes any drift between the two fail in tests instead of silently changing the
documented API.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from alpha.domain.track import (
    Condition,
    Effort,
    ElevationSource,
    Equipment,
    ReturnWay,
    Season,
    TrackKind,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- shared ---------------------------------------------------------------------


class ErrorBody(Strict):
    code: str = Field(description="machine-readable error code, e.g. TRACK_NOT_FOUND")
    message: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(Strict):
    error: ErrorBody


class Health(Strict):
    status: Literal["ok"]
    version: str
    profile: str
    synthetic_data: bool = Field(
        description="the active profile is for generated hikes (ADR-021)"
    )
    osm_data: bool = Field(
        description="OpenStreetMap path data is stored (alpha get-osm)"
    )


class ProfileItem(Strict):
    name: str
    synthetic_data: bool
    active: bool


class Profiles(Strict):
    active: str
    profiles: list[ProfileItem]


class ProfileSelection(Strict):
    name: str


class Metric(Strict):
    value: float | int | None = Field(description="null means unknown, never zero")
    unit: str
    provenance: Literal["calculated", "unknown"]


class Summary(Strict):
    distance_m: Metric
    distance_raw_m: Metric
    distance_3d_m: Metric
    ascent_m: Metric
    descent_m: Metric
    min_elevation_m: Metric
    max_elevation_m: Metric
    elapsed_time_s: Metric
    moving_time_s: Metric
    stopped_time_s: Metric
    recording_gap_s: Metric
    stop_count: Metric
    distance_while_stopped_m: Metric


class Warning(Strict):
    code: str
    message: str
    count: int | None = None
    point_indices: list[int] | None = None
    bin_indices: list[int] | None = None


class InferredValue(Strict):
    value: str
    inferred_by: Literal["user", "heuristic", "default"]


class Climb(Strict):
    direction: Literal["up", "down"]
    start_distance_m: float
    end_distance_m: float
    elevation_change_m: float
    mean_gradient_percent: float
    max_bin_gradient_percent: float
    start_bin: int
    end_bin: int
    elapsed_s: float | None = Field(
        description="observed time in the climb's bins, stops included; null for a plan"
    )
    rate_m_h: float | None = Field(description="metres per hour up or down; observed")


class ProfileBin(Strict):
    index: int
    start_distance_m: float
    end_distance_m: float
    ele_start_m: float | None
    ele_end_m: float | None
    ele_change_m: float | None
    gradient_percent: float | None
    elapsed_s: float | None


class ElevationSeries(Strict):
    """Which elevation the elevation-dependent values use (ADR-012)."""

    source: Literal["recorded", "dem"]
    dataset_id: str | None = None
    dataset_name: str | None = None
    resolution_m: float | None = None
    surface: str | None = None
    vertical_datum: str | None = None
    sample_spacing_m: float | None = None
    retrieved_at_utc: str | None = None
    attribution: str | None = Field(
        default=None, description="must be shown with any DEM-derived value"
    )


class ElevationSeriesPair(Strict):
    a: ElevationSeries
    b: ElevationSeries


class StoredRef(Strict):
    id: int
    source_filename: str
    planned_track_id: int | None


# --- tracks ---------------------------------------------------------------------


class TrackRecord(Strict):
    id: int
    source_file_id: int
    source_filename: str
    gpx_element: Literal["trk", "rte", "fit"] = Field(
        description="where the track came from: a GPX <trk> or <rte>, or a FIT "
        "activity file (16.4)"
    )
    index_in_element: int
    name: str | None
    activity_type: str | None
    kind: InferredValue
    elevation_source: InferredValue
    planned_track_id: int | None
    point_count: int
    has_elevation: bool
    has_timestamps: bool
    started_at_utc: str | None = Field(description="ISO 8601, UTC")
    effort: Effort | None = Field(description="set by the user only (ADR-018)")
    conditions: list[Condition] = Field(description="noted by the user (Phase 12)")
    equipment: list[Equipment] = Field(description="noted by the user (Phase 12)")
    season: Season | None = Field(
        description="meteorological season of the start, by hemisphere (Phase 12)"
    )
    return_way: ReturnWay | None = Field(
        description="planned routes: the way back set by the user (Phase 15)"
    )
    return_track_id: int | None = Field(
        description="the planned route used as the way back ('plan')"
    )
    imported_at_utc: str | None
    read_warnings: list[Warning]


class TrackListItem(Strict):
    record: TrackRecord
    summary: Summary
    dem_datasets: list[str] = Field(description="datasets with a stored DEM profile")


class TrackInfo(Strict):
    name: str | None
    activity_type: str | None
    kind: InferredValue
    elevation_source: InferredValue
    point_count: int
    source_segment_count: int
    elevation_coverage: float | None
    time_coverage: float | None


class AnalysisInfo(Strict):
    algorithm_version: str
    params_hash: str
    params: dict[str, Any]


class RouteLeg(Strict):
    track_id: int
    reversed: bool = Field(description="walked against the route's own direction")
    distance_m: float | None
    ascent_m: float | None
    descent_m: float | None


class Route(Strict):
    """A planned route's way back (Phase 15, ADR-035). Distances only."""

    return_way: ReturnWay | None
    return_track_id: int | None
    end_to_start_m: float | None = Field(
        description="straight line from the end to the start, as analysed"
    )
    turnaround_distance_m: float | None = Field(description="along the profile")
    back_reversed: bool
    gap_m: float | None = Field(description="between the legs; not counted")
    legs: list[RouteLeg] = Field(description="each leg alone; empty without")


class TrackAnalysis(Strict):
    """Full analysis of a stored track (``alpha show --json``)."""

    stored: StoredRef
    elevation_series: ElevationSeries
    track: TrackInfo
    analysis: AnalysisInfo
    summary: Summary
    gradient_distribution_m: dict[str, float | None]
    climb_sections: list[Climb]
    profile: list[ProfileBin]
    warnings: list[Warning]
    route: Route | None = Field(description="planned routes only (Phase 15)")


class SourceFileInfo(Strict):
    id: int
    sha256: str
    original_filename: str
    size_bytes: int


class LikelyDuplicate(Strict):
    track_id: int
    of_track_id: int = Field(description="the stored track it looks like")
    start_difference_s: float
    length_difference: float = Field(description="relative, 0.01 = 1 %")


class ImportResult(Strict):
    created: bool = Field(description="false: identical bytes were already imported")
    source_file: SourceFileInfo
    tracks: list[TrackRecord]
    likely_duplicates: list[LikelyDuplicate] = Field(
        description="new tracks starting within 2 min of a stored one, with a "
        "length within 3 % (only flagged)"
    )


class TrackEdit(Strict):
    """User corrections; values set here are stored with inferred_by=user."""

    kind: TrackKind | None = None
    elevation_source: ElevationSource | None = None
    planned_track_id: int | None = Field(
        default=None, description="link this activity to a planned route"
    )
    clear_planned_track: bool = False
    effort: Effort | None = Field(
        default=None, description="your own judgement of the activity (ADR-018)"
    )
    clear_effort: bool = False
    conditions: list[Condition] | None = Field(
        default=None, description="replaces the noted conditions; [] clears them"
    )
    equipment: list[Equipment] | None = Field(
        default=None, description="replaces the noted equipment; [] clears it"
    )
    return_way: ReturnWay | None = Field(
        default=None,
        description="planned routes: 'same' (reversed) or 'plan' with "
        "return_track_id (Phase 15)",
    )
    return_track_id: int | None = None
    clear_return: bool = False


class Deletion(Strict):
    source_file_id: int
    source_filename: str
    tracks: list[TrackRecord]
    deleted: bool


# --- comparison ---------------------------------------------------------------------


class MetricComparison(Strict):
    metric: str
    unit: str
    a: float | int | None
    b: float | int | None
    delta: float | int | None
    ratio: float | None
    material: bool | None = Field(description="display hint, not a verdict")


class BandComparison(Strict):
    band: str
    a: float | None
    b: float | None
    delta: float | None
    material: bool


class ClimbPair(Strict):
    a: Climb | None
    b: Climb | None


class AnalysisRef(Strict):
    algorithm_version: str
    params_hash: str


class Comparison(Strict):
    format_version: str
    a: StoredRef
    b: StoredRef
    analysis: AnalysisRef
    metrics: list[MetricComparison]
    gradient_bands_m: list[BandComparison]
    biggest_climb: ClimbPair
    steepest_climb: ClimbPair
    notes: list[str]
    elevation_series: ElevationSeriesPair
    plan_against_activity: "PlanAgainstActivity | None" = Field(
        description="when one is a plan and the other an activity (Phase 14.2)"
    )


class PlanRecorded(Strict):
    provenance: Literal["observed"]
    moving_time_s: float | None
    elapsed_time_s: float | None


class PlanEstimate(Strict):
    provenance: Literal["estimated"]
    source: str = Field(description="preset (DIN 33466 standard) or fitted")
    label: str
    moving_s: float
    range_s: list[float] = Field(description="faster, slower scenario")


class PlanPoint(Strict):
    kind: str
    distance_m: int
    estimated_s: list[int]  # baseline, aligned with estimates
    recorded: PlanRecorded
    offset_m: float | None


class PlanAgainstActivity(Strict):
    plan_id: int
    activity_id: int
    recorded: PlanRecorded
    estimates: list[PlanEstimate]
    note: str
    start_passed: bool
    points: list[PlanPoint]
    points_note: str


# --- scenarios ---------------------------------------------------------------------


class Method(Strict):
    name: str
    version: str


class Assumptions(Strict):
    source: Literal["user", "preset", "fitted"]
    label: str | None
    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float
    break_s: float
    delay_s: float


class ScenarioInputs(Strict):
    provenance: Literal["calculated"]
    distance_m: float | None
    ascent_m: float | None
    descent_m: float | None


class Breakdown(Strict):
    horizontal: float | int | None
    vertical: float | int | None
    moving: float | int | None
    # "break" is a Python keyword, so the field is aliased.
    break_: float | int | None = Field(alias="break")
    delay: float | int | None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class DurationScenario(Strict):
    label: str
    speed_multiplier: float
    estimated_duration_s: float | int | None
    breakdown_s: Breakdown


class Observed(Strict):
    provenance: Literal["observed"]
    track_id: int
    name: str | None
    relation: Literal["same track", "linked activity"]
    moving_time_s: float | int | None
    elapsed_time_s: float | int | None
    implied_speed_multiplier: float | None


class PersonalInfo(Strict):
    provenance: Literal["fitted"]
    model: Literal["multiplier", "split"]
    n_activities: int
    n_routes: int
    effort: str
    loo_median_abs_error: float
    range_multipliers: list[float]
    range_meaning: str
    synthetic_data: bool
    extrapolation: "PersonalExtrapolation | None"


class PersonalExtrapolation(Strict):
    provenance: Literal["calculated"]
    route_vertical_horizontal_ratio: float
    max_fitted_vertical_horizontal_ratio: float
    route_reference_moving_s: float
    max_fitted_reference_moving_s: float
    length_factor: float
    steeper_than_fitted: bool
    longer_than_fitted: bool


class Scenarios(Strict):
    format_version: str
    track: StoredRef
    provenance: Literal["estimated"]
    method: Method
    analysis: AnalysisRef
    assumptions: Assumptions
    inputs: ScenarioInputs
    scenarios: list[DurationScenario]
    observed: list[Observed]
    uncertainty_notes: list[str]
    timeline: "Timeline"
    daylight: "Daylight | None" = Field(
        description="with a start time or a date: at the route's start (15.9)"
    )
    heights: "Heights | None" = Field(
        description="height bands and climbing stretches (15.11); null without "
        "a complete elevation profile"
    )
    elevation_series: ElevationSeries
    personal: PersonalInfo | None = Field(
        description="what fitted personal speeds rest on (ADR-019)"
    )


class HeightBand(Strict):
    from_m: int
    to_m: int
    distance_m: int
    moving_s: int


class ClimbStretch(Strict):
    start_distance_m: int
    end_distance_m: int
    from_elevation_m: float | None
    to_elevation_m: float | None
    ascent_m: int
    descent_m: int
    moving_s: int


class HeightParams(Strict):
    stretch_drop_m: float
    stretch_min_gain_m: float
    stretch_count: int


class Heights(Strict):
    """Phase 15.11 (ADR-039): bands highest first, stretches in route order."""

    provenance: Literal["estimated"]
    band_m: float
    bands: list[HeightBand]
    stretches: list[ClimbStretch]
    params: HeightParams
    note: str


class Daylight(Strict):
    """Phase 15.9 (ADR-037): seconds after local midnight of ``date``, in
    this computer's time zone; null when it does not happen that day."""

    provenance: Literal["calculated"]
    date: str
    utc_offset: str
    civil_dawn_s: float | None
    sunrise_s: float | None
    sunset_s: float | None
    civil_dusk_s: float | None
    polar: Literal["day", "night"] | None
    note: str


class TimelinePoint(Strict):
    distance_m: float
    elevation_m: float | None
    kind: Literal["start", "top", "bottom", "highest", "turnaround", "end", "back"]
    moving_s: dict[str, float] = Field(description="per scenario label")
    clock_s: dict[str, float] | None = Field(
        description="with a start time: seconds after midnight of the start day, "
        "per scenario label (Phase 15.8)"
    )
    light: dict[str, Literal["day", "dawn", "dusk", "dark"]] | None = Field(
        description="with a start time: daylight at the clock time (Phase 15.9)"
    )


class Timeline(Strict):
    provenance: Literal["estimated"]
    note: str
    start_time: str | None = Field(description="HH:MM given by the user (15.8)")
    clock_note: str | None
    points: list[TimelinePoint] = Field(description="empty without complete elevation")


# --- DEM elevation (ADR-012) ------------------------------------------------------


class DemDataset(Strict):
    id: str
    name: str
    resolution_m: float
    surface: str
    vertical_datum: str
    attribution: str
    source: Literal["opentopography", "local"] = Field(
        description="local: read from GeoTIFF tiles in the data directory, "
        "never downloaded"
    )
    obtain: str | None = Field(description="where to get tiles for a local dataset")


class DemDatasets(Strict):
    datasets: list[DemDataset]
    downloads_available: bool = Field(
        description="OpenTopography datasets: false when the server has no API "
        "key; then only cached tiles can be used"
    )


class ElevationDrift(Strict):
    """Smoothed recorded-minus-DEM difference (median per 100 m, rolling
    median over window_m)."""

    range_m: float
    start_m: float
    end_m: float
    min_m: float
    min_at_m: float
    max_m: float
    max_at_m: float
    window_m: float


class ElevationDifference(Strict):
    provenance: Literal["calculated"]
    difference: Literal["recorded minus DEM"]
    compared_points: int
    reference_coverage: float | None
    median_difference_m: float | None
    mean_difference_m: float | None
    std_difference_m: float | None
    p95_abs_difference_m: float | None
    max_abs_difference_m: float | None
    max_abs_difference_at_m: float | None
    ascent_recorded_m: float | None
    descent_recorded_m: float | None
    ascent_dem_m: float | None
    descent_dem_m: float | None
    drift: ElevationDrift | None


class SlopeBand(Strict):
    band_deg: str
    distance_m: float | None


class TerrainSlope(Strict):
    """Steepness of the ground around the track from the DEM (ADR-015)."""

    provenance: Literal["calculated"]
    meaning: str
    baseline_m: float
    bands_m: list[SlopeBand]
    unknown_m: float | None
    median_deg: float | None
    p90_deg: float | None
    max_deg: float | None
    max_at_m: float | None


class ElevationCheck(Strict):
    format_version: str
    track: StoredRef
    elevation_series: ElevationSeries
    tiles: list[str]
    downloaded_tiles: list[str]
    reused_stored_profile: bool
    comparison: ElevationDifference
    warnings: list[Warning] = Field(description="e.g. ELEVATION_DRIFT")
    terrain_slope: TerrainSlope | None
    terrain_slope_note: str | None


# --- personal baseline (Phase 7, ADR-016 to ADR-019) ---------------------------------


class BaselineAssumptions(Strict):
    source: Literal["fitted"]
    label: str | None
    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float


class BaselineValidation(Strict):
    method: Literal["leave one route out"]
    folds: int
    median_abs_error: float
    max_abs_error: float


class MultiplierModel(Strict):
    status: Literal["fitted", "not enough data", "not identifiable"]
    min_routes: int
    provenance: Literal["fitted"] | None
    speed_multiplier: float | None
    spread_log: float | None
    average_interval_95: list[float] | None
    single_activity_interval_95: list[float] | None
    assumptions: BaselineAssumptions | None
    validation: BaselineValidation | None


class SplitModel(Strict):
    status: Literal["fitted", "not enough data", "not identifiable"]
    reason: str | None
    min_routes: int
    ratio_range: float | None
    min_ratio_range: float
    provenance: Literal["fitted"] | None
    horizontal_factor: float | None
    vertical_factor: float | None
    horizontal_interval_95: list[float] | None
    vertical_interval_95: list[float] | None
    residual_spread_log: float | None
    assumptions: BaselineAssumptions | None
    validation: BaselineValidation | None


class BaselineTrend(Strict):
    against: Literal["steepness", "length"]
    provenance: Literal["calculated"]
    spearman_rho: float
    threshold: float
    n_routes: int
    flagged: bool


class BaselineDiagnostics(Strict):
    trends: list[BaselineTrend]


class BaselineModels(Strict):
    multiplier: MultiplierModel
    split: SplitModel


class EffortObserved(Strict):
    effort: str
    n_activities: int
    provenance: Literal["observed"]
    mean_implied_multiplier: float


class EffortOutside(Strict):
    track_id: int
    name: str | None
    effort: str | None
    pace_vs_multiplier: float | None
    pace_vs_split: float | None


class BaselineEffort(Strict):
    fitted_on: str
    included: list[str]
    observed_by_effort: list[EffortObserved]
    outside_fit: list[EffortOutside]


class BaselineActivity(Strict):
    track_id: int
    name: str | None
    route: int
    started_at_utc: str | None
    distance_m: float | None
    ascent_m: float | None
    descent_m: float | None
    moving_time_s: float | None
    effort: str | None
    reference_moving_s: float | None
    vertical_horizontal_ratio: float | None
    implied_speed_multiplier: float
    loo_error_multiplier: float | None
    loo_error_split: float | None


class BaselineExcluded(Strict):
    track_id: int
    name: str | None
    reason: str


class BaselineReference(Strict):
    label: str | None
    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float


class BaselineRequirements(Strict):
    min_moving_s: float
    activity_types: list[str]


class Baseline(Strict):
    format_version: str
    method: Literal["din33466"]
    elevation: str
    analysis: AnalysisRef
    reference: BaselineReference
    requirements: BaselineRequirements
    n_activities: int
    n_routes: int
    synthetic_data: bool
    synthetic_track_ids: list[int]
    models: BaselineModels
    diagnostics: "BaselineDiagnostics"
    effort: BaselineEffort
    context_factors: "ContextFactors | None"
    activities: list[BaselineActivity]
    excluded: list[BaselineExcluded]


class ContextRequirements(Strict):
    min_with: int
    min_with_routes: int
    min_without_routes: int
    max_overlap: float


class ContextFactorItem(Strict):
    note: str = Field(description='e.g. "condition:mud", "equipment:poles"')
    status: Literal["fitted", "not enough data", "not identifiable"]
    n_with: int
    n_with_routes: int
    n_without_routes: int
    factor: float | None = Field(description="pace with / without the note")
    interval_95: list[float] | None
    overlaps_with: list[str]


class ContextValidationReport(Strict):
    folds: int
    median_abs_error: float
    median_abs_error_without_notes: float


class ContextFactors(Strict):
    status: Literal["fitted", "not enough data", "not identifiable"]
    provenance: Literal["fitted"]
    n_activities: int
    n_routes: int
    requirements: ContextRequirements
    multiplier_without_notes: float | None
    factors: list[ContextFactorItem]
    validation: ContextValidationReport | None
    note: str


# --- explanations (Phase 8, ADR-020) ---------------------------------------------


class ExplanationStatement(Strict):
    text: str
    facts: list[str]
    caveat: bool = Field(description="fixed qualification, never reworded by a model")


class ExplanationFact(Strict):
    key: str
    label: str
    display: str
    provenance: str


class Explanation(Strict):
    format_version: str
    topic: Literal["track", "scenarios", "elevation", "baseline", "comparison", "paths"]
    source: Literal["template", "model"]
    model: str | None
    statements: list[ExplanationStatement]
    boundary: str
    fallback_reasons: list[str] = Field(
        description="why a model's answer was not used (template shown instead)"
    )
    notes: list[str]
    facts: list[ExplanationFact]


class GeometryPart(Strict):
    lat_deg: list[float]
    lon_deg: list[float]
    distance_m: list[float] = Field(description="along the profile axis")


class TrackGeometry(Strict):
    """Simplified track coordinates for the local map (ADR-022)."""

    format_version: str
    track: StoredRef
    tolerance_m: float
    point_count_raw: int
    point_count: int
    bbox_deg: list[float] | None = Field(description="west, south, east, north")
    parts: list[GeometryPart] = Field(description="one per source segment")


class MapInfo(Strict):
    basemap: bool = Field(description="an offline basemap file is present")
    attribution: str
    build: str | None = Field(description="Protomaps build the file was cut from")


class PathSummary(Strict):
    total_m: float
    matched_m: float
    unmatched_m: float
    not_covered_m: float
    by_category_m: dict[str, float]
    by_surface_group_m: dict[str, float]
    by_surface_m: dict[str, float]


class PathRegion(Strict):
    id: str
    name: str


class PathSource(Strict):
    data: Literal["OpenStreetMap"]
    attribution: str | None
    regions: list[PathRegion]
    created_utc: str | None


class PathSection(Strict):
    direction: str
    start_distance_m: float
    end_distance_m: float
    paths: PathSummary


class PathBin(Strict):
    start_distance_m: float
    end_distance_m: float
    status: Literal["matched", "unmatched", "not_covered"]
    category: str | None
    highway: str | None
    surface: str | None
    surface_group: Literal["paved", "unpaved", "unknown"] | None
    tracktype: str | None


class TrackPreview(Strict):
    track_id: int
    distance_m: float | None
    elevation_m: list[float | None] | None


class Previews(Strict):
    """Small profiles for the track list (calculated). No coordinates."""

    format_version: str
    elevation: str
    points: int
    tracks: list[TrackPreview]


class TrackPaths(Strict):
    """Path type and surface as mapped in OpenStreetMap (ADR-025)."""

    format_version: str
    track: StoredRef
    provenance: Literal["as mapped"]
    source: PathSource
    params: dict[str, float]
    note: str
    total: PathSummary
    climb_sections: list[PathSection]
    bins: list[PathBin]


class PathCoverage(Strict):
    total_m: float
    matched_m: float
    unmatched_m: float
    not_covered_m: float


class PathDifference(Strict):
    key: str
    a_m: float
    b_m: float
    delta_m: float
    a_share: float | None
    b_share: float | None


class PathComparison(Strict):
    """Path type and surface of B against A, as mapped (ADR-025)."""

    format_version: str
    a: StoredRef
    b: StoredRef
    provenance: Literal["as mapped"]
    source: PathSource
    params: dict[str, float]
    note: str
    coverage: dict[Literal["a", "b"], PathCoverage]
    by_category: list[PathDifference]
    by_surface_group: list[PathDifference]


# --- progress (Phase 11.3, ADR-026) ---------------------------------------------------


class ProgressFitted(Strict):
    status: str
    provenance: Literal["fitted"] | None
    effort: str
    n_activities: int
    n_routes: int
    speed_multiplier: float | None
    average_interval_95: list[float] | None
    single_activity_interval_95: list[float] | None


class ProgressActivity(Strict):
    track_id: int
    name: str | None
    started_at_utc: str | None
    effort: str | None
    route: int = Field(description="route group: the linked plan's ID, else its own")
    distance_m: float
    ascent_m: float | None
    moving_time_s: float | None
    max_elevation_m: float | None
    speed_factor: float | None = Field(
        description="observed: DIN 33466 standard moving time / own moving time"
    )
    in_fit: bool
    season: Season | None
    conditions: list[Condition]
    equipment: list[Equipment]


class ProgressMonth(Strict):
    month: str
    activities: int
    distance_m: float
    ascent_m: float | None
    ascent_known: int
    moving_time_s: float | None
    moving_known: int


class ProgressYear(Strict):
    year: str
    activities: int
    distance_m: float
    ascent_m: float | None
    ascent_known: int
    moving_time_s: float | None
    moving_known: int


class ProgressClimb(Strict):
    start_distance_m: float
    end_distance_m: float
    gain_m: float
    elapsed_s: float


class ProgressBest(Strict):
    key: Literal["longest", "most_ascent", "highest", "longest_moving", "fastest_climb"]
    value: float
    unit: Literal["m", "s", "m/h"]
    provenance: Literal["observed"]
    track_id: int
    name: str | None
    started_at_utc: str | None
    climb: ProgressClimb | None


class ProgressRouteActivity(Strict):
    track_id: int
    name: str | None
    started_at_utc: str | None
    moving_time_s: float | None
    speed_factor: float | None


class ProgressRoute(Strict):
    route: int
    activities: list[ProgressRouteActivity]


class ProgressSameLineActivity(Strict):
    track_id: int
    name: str | None
    started_at_utc: str | None
    direction: Literal["same", "reversed", "unclear"]
    route: int
    moving_time_s: float | None
    speed_factor: float | None


class ProgressSameLine(Strict):
    provenance: Literal["calculated"]
    min_share: float
    activities: list[ProgressSameLineActivity]


class ClimbAttemptTimes(Strict):
    """One walk up a climb (Phase 16.3, ADR-040)."""

    climb_index: int = Field(description="the climb section's index in that walk")
    share: float = Field(description="overlap with the climb, both ways")
    length_m: float
    gain_m: float
    moving_time_s: float | None
    elapsed_time_s: float | None
    ascent_rate_m_h: float | None = Field(description="net gain per moving hour")
    din_moving_s: float | None
    speed_factor: float | None


class ProgressClimbAttempt(ClimbAttemptTimes):
    track_id: int
    name: str | None
    started_at_utc: str | None


class ProgressRepeatedClimb(Strict):
    provenance: Literal["calculated"]
    min_share: float
    attempts: list[ProgressClimbAttempt]


class ProgressLeftOut(Strict):
    track_id: int
    name: str | None
    reason: str


class Progress(Strict):
    """Activities over time (ADR-026): observed values, a fitted band."""

    format_version: str
    synthetic_data: bool
    params: dict[str, float]
    reference: str | None
    fitted: ProgressFitted
    activities: list[ProgressActivity]
    months: list[ProgressMonth]
    years: list[ProgressYear]
    bests: list[ProgressBest]
    repeated_routes: list[ProgressRoute]
    repeated_climbs: list[ProgressRepeatedClimb]
    same_line_routes: list[ProgressSameLine]
    left_out: list[ProgressLeftOut]
    notes: list[str]


# --- weather (Phase 12.3, ADR-029) ------------------------------------------------


class WeatherRequestInfo(Strict):
    host: str
    first_date: str = Field(description="UTC date of the activity's start")
    last_date: str
    grid_deg: float = Field(description="the location sent is snapped to this grid")


class WeatherSource(Strict):
    name: str
    model: str
    attribution: str
    url: str
    licence_url: str
    retrieved_at_utc: str | None
    cell_elevation_m: float | None


class WeatherSummary(Strict):
    start_utc: str | None
    end_utc: str | None
    hours: int
    temperature_min_c: float | None
    temperature_max_c: float | None
    temperature_mean_c: float | None
    precipitation_mm: float | None
    wet_hours: int | None
    snowfall_cm: float | None
    wind_max_m_s: float | None
    gusts_max_m_s: float | None


class WeatherHour(Strict):
    time_utc: str | None
    temperature_c: float | None
    precipitation_mm: float | None = Field(description="sum of the preceding hour")
    snowfall_cm: float | None = Field(description="sum of the preceding hour")
    wind_speed_m_s: float | None
    wind_gusts_m_s: float | None


class Weather(Strict):
    format_version: str
    track: StoredRef
    request: WeatherRequestInfo
    stored: bool
    source: WeatherSource | None
    provenance: Literal["estimated"]
    summary: WeatherSummary | None
    hourly: list[WeatherHour]
    notes: list[str]


# --- suggested plan (Phase 13.3) --------------------------------------------------


class PlanSuggestionItem(Strict):
    plan_id: int
    name: str | None
    activity_on_plan: float = Field(description="share of the activity near the plan")
    plan_walked: float = Field(description="share of the plan near the activity")
    linked: bool


class PlanSuggestionParams(Strict):
    max_distance_m: float
    sample_spacing_m: float
    min_share: float


class PlanSuggestions(Strict):
    format_version: str
    track_id: int
    linked_plan_id: int | None
    plans_compared: int
    provenance: Literal["calculated"]
    params: PlanSuggestionParams
    suggestions: list[PlanSuggestionItem]


class ActivitySuggestionItem(Strict):
    track_id: int
    name: str | None
    started_at_utc: str | None
    activity_on_plan: float = Field(description="share of the activity near the plan")
    plan_walked: float = Field(description="share of the plan near the activity")
    linked_plan_id: int | None = Field(description="the plan it is linked to now")
    direction: Literal["same", "reversed", "unclear"]


class ActivitySuggestions(Strict):
    """Activities that seem to have followed a plan (Phase 15.4); nothing is
    linked."""

    format_version: str
    plan_id: int
    activities_compared: int
    provenance: Literal["calculated"]
    params: PlanSuggestionParams
    suggestions: list[ActivitySuggestionItem]


# --- pacing (Phase 15.2, ADR-033) -------------------------------------------------


class PacingBand(Strict):
    band: str
    distance_m: float
    climb_m: float | None
    moving_s: float
    not_moving_s: float = Field(description="stops and recording gaps")
    speed_m_s: float | None
    vertical_m_h: float | None


class PacingPart(Strict):
    index: int
    start_distance_m: float
    end_distance_m: float
    ascent_m: float | None
    descent_m: float | None
    moving_s: float
    not_moving_s: float
    din_moving_s: float | None
    speed_factor: float | None


class Pacing(Strict):
    """Where an activity's time went; descriptive, not a fatigue estimate."""

    format_version: str
    track: StoredRef
    provenance: Literal["calculated"]
    analysis: AnalysisRef
    elevation_series: ElevationSeries
    params: dict[str, int]
    unknown_reason: str | None
    moving_time_s: float | None
    bands: list[PacingBand]
    parts: list[PacingPart]
    last_to_first: float | None
    last_to_first_beyond_chance: bool | None
    chance_range: list[float] | None
    notes: list[str]


# --- walks of the same line (Phase 15.3, ADR-034) ---------------------------------


class SameLineStretch(Strict):
    index: int
    start_distance_m: float
    end_distance_m: float
    ascent_m: float | None
    descent_m: float | None


class SameLineWalkStretch(Strict):
    index: int
    moving_s: float
    not_moving_s: float
    coverage: float = Field(description="share of the stretch near the walk")
    din_moving_s: float | None
    speed_factor: float | None
    vs_reference_s: float | None = Field(
        description="moving time minus the reference's; walks the same way only"
    )
    vs_reference_min: int | None = Field(
        description="the same in whole minutes, from the times as shown"
    )
    beyond_chance: bool | None


class SameLineWalk(Strict):
    track_id: int
    name: str | None
    started_at_utc: str | None
    reference: bool
    direction: Literal["same", "reversed"]
    share: float
    moving_time_s: float
    outside_moving_s: float
    outside_not_moving_s: float
    start_distance_m: float | None = Field(
        description="where on this line the walk began (16.1); null: not near it"
    )
    end_distance_m: float | None
    stretches: list[SameLineWalkStretch]


class SameLine(Strict):
    """An activity and the walks of its line, stretch by stretch; descriptive."""

    format_version: str
    track: StoredRef
    provenance: Literal["calculated"]
    analysis: AnalysisRef
    elevation_series: ElevationSeries
    params: dict[str, int | float]
    chance_range: list[float] | None
    unknown_reason: str | None
    activities_compared: int
    stretches: list[SameLineStretch]
    walks: list[SameLineWalk]
    left_out: list[ProgressLeftOut]
    notes: list[str]


# --- climb performance (Phase 16.3, ADR-040) --------------------------------------


class ClimbAttempt(ClimbAttemptTimes):
    track_id: int
    name: str | None
    started_at_utc: str | None
    reference: bool
    effort: str | None
    conditions: list[str]
    vs_reference_s: float | None = Field(
        description="moving time minus this track's on the climb"
    )
    beyond_chance: bool | None


class ClimbWalks(Strict):
    index: int
    start_distance_m: float
    end_distance_m: float
    gain_m: float
    mean_gradient_percent: float
    attempts: list[ClimbAttempt] = Field(description="this track's walk first")


class Climbs(Strict):
    """Each uphill climb of a track and every walk up the same climb."""

    format_version: str
    track: StoredRef
    kind: str
    provenance: Literal["calculated"]
    analysis: AnalysisRef
    elevation_series: ElevationSeries
    params: dict[str, float]
    chance_range: list[float]
    activities_compared: int
    climbs: list[ClimbWalks]
    left_out: list[ProgressLeftOut]
    notes: list[str]


# --- data check (Phase 13.5) ------------------------------------------------------


class DataIssue(Strict):
    code: str = Field(
        description="a warning code, KIND_GUESSED, NO_TIMES, or LIKELY_DUPLICATE"
    )
    message: str
    to_fix: bool = Field(
        description="false: a recording note, usual for GPS, handled by the analysis"
    )
    related_track_id: int | None = Field(description="the track a duplicate looks like")


class DataCheckItem(Strict):
    track_id: int
    name: str | None
    kind: TrackKind
    issues: list[DataIssue]


class DataCheck(Strict):
    format_version: str
    tracks_checked: int
    items: list[DataCheckItem]
    unnoted_activity_ids: list[int] = Field(
        description="activities without an effort, or without any condition "
        "or equipment"
    )


# --- local model status (Phase 13.6) ----------------------------------------------


class ModelStatus(Strict):
    reachable: bool = Field(description="a local Ollama server answered")
    version: str | None
    model: str
    model_installed: bool
    model_loaded: bool = Field(description="in memory now (unloads after a while)")
    on_gpu: bool | None = Field(description="null: not loaded")
    problem: str | None = Field(description="what to do, when something is not ready")


# --- alternatives side by side (Phase 14.3) -------------------------------------


class AlternativePaths(Strict):
    provenance: Literal["as mapped"]
    by_category: dict[str, float] = Field(description="share of the length")
    by_surface_group: dict[str, float]


class AlternativeItem(Strict):
    track: StoredRef
    name: str | None
    kind: TrackKind
    provenance: Literal["calculated"]
    distance_m: float
    ascent_m: float | None
    descent_m: float | None
    max_elevation_m: float | None
    steep_m: float = Field(description="steeper than 25 % up or down")
    climbs: int
    largest_climb_m: float | None
    estimates: list[PlanEstimate]
    paths: AlternativePaths | None


class Alternatives(Strict):
    format_version: str
    osm_available: bool
    items: list[AlternativeItem]
    note: str


# --- trips (Phase 17.3, ADR-042) -----------------------------------------------------


class TripRef(Strict):
    id: int
    name: str
    first_date: str | None
    days: int
    created_at_utc: str


class TripDayTracks(Strict):
    position: int
    planned_track_id: int | None
    activity_track_id: int | None


class TripListItem(TripRef):
    day_tracks: list[TripDayTracks]


class TripList(Strict):
    format_version: str
    trips: list[TripListItem]


class TripTrackRef(Strict):
    track_id: int
    name: str | None


class TripEstimate(Strict):
    provenance: Literal["estimated"]
    distance_m: float | None
    ascent_m: float | None
    descent_m: float | None
    moving_s: dict[str, float | None] = Field(description="by scenario label")
    duration_s: dict[str, float | None]
    end_clock_s: dict[str, float | None] | None = Field(
        description="seconds after local midnight; null without a start time"
    )
    end_light: dict[str, str] | None
    elevation_series: ElevationSeries
    extrapolation: PersonalExtrapolation | None
    uncertainty_notes: list[str]


class TripRecorded(Strict):
    provenance: Literal["observed"]
    started_at_utc: str | None
    distance_m: float | None
    ascent_m: float | None
    descent_m: float | None
    moving_time_s: float | None
    elapsed_time_s: float | None


class TripDay(Strict):
    position: int
    date: str | None
    start_time: str | None
    start_s: float | None
    plan: TripTrackRef | None
    estimate: TripEstimate | None
    estimate_problem: str | None
    daylight: Daylight | None
    activity: TripTrackRef | None
    recorded: TripRecorded | None
    recorded_problem: str | None
    follows_plan: bool
    recorded_minus_estimate_s: float | None


class TripTotal(Strict):
    value: float | None
    days: int


class TripEstimatedTotals(Strict):
    provenance: Literal["estimated"]
    days: int
    distance_m: TripTotal
    ascent_m: TripTotal
    descent_m: TripTotal
    moving_s: dict[str, float | None]
    duration_s: dict[str, float | None]


class TripRecordedTotals(Strict):
    provenance: Literal["observed"]
    days: int
    distance_m: TripTotal
    ascent_m: TripTotal
    descent_m: TripTotal
    moving_time_s: TripTotal
    elapsed_time_s: TripTotal


class TripTotals(Strict):
    days: int
    estimated: TripEstimatedTotals
    recorded: TripRecordedTotals


class TripAssumptions(Strict):
    source: Literal["user", "preset", "fitted"]
    label: str | None
    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float


class Trip(Strict):
    format_version: str
    trip: TripRef
    elevation: str
    assumptions: TripAssumptions | None
    personal: PersonalInfo | None
    days: list[TripDay]
    totals: TripTotals
    notes: list[str]


class TripCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    first_date: date | None = Field(default=None, description="date of day 1")


class TripEdit(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    first_date: date | None = None
    clear_first_date: bool = False


class TripDayCreate(Strict):
    planned_track_id: int | None = None
    activity_track_id: int | None = None
    start_time: str | None = Field(default=None, description="HH:MM, 24 h")
    position: int | None = Field(default=None, description="default: at the end")


class TripDayEdit(Strict):
    planned_track_id: int | None = None
    clear_plan: bool = False
    activity_track_id: int | None = None
    clear_activity: bool = False
    start_time: str | None = Field(default=None, description="HH:MM, 24 h")
    clear_start: bool = False


class TripDeletion(Strict):
    trip_id: int
    deleted: bool
