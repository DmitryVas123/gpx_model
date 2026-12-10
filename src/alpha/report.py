"""JSON-ready analysis reports (DATA_MODEL.md §6, §9).

Output is deterministic: the same track and params give byte-identical JSON.
Floats are rounded here, at the boundary, never inside calculations.
"""

import csv
import dataclasses
import hashlib
import io
import json
import math
import zipfile
from collections.abc import Sequence
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from typing import Any

from alpha import __version__
from alpha.application.alternatives import Alternatives
from alpha.application.baseline import BaselineView, PersonalAssumptions
from alpha.application.check import DataCheck
from alpha.application.climbs import ClimbsView
from alpha.application.data_export import DataExport, ExportedTrack
from alpha.application.elevation import ElevationView
from alpha.application.pacing import PacingView
from alpha.application.paths import PathComparisonView, PathView
from alpha.application.plans import ActivitySuggestions, PlanSuggestions
from alpha.application.profiles import Profile
from alpha.application.progress import ProgressView
from alpha.application.same_line import SameLineView
from alpha.application.scenarios import ObservedTime, PlanAgainstActivity
from alpha.application.tracks import ProfilePreview, RouteInfo, TrackView
from alpha.application.trips import Total, TripDayView, TripTotals, TripView
from alpha.application.weather import WeatherView
from alpha.domain.analysis import (
    ALGORITHM_VERSION,
    Analysis,
    TrackSummary,
    params_hash,
)
from alpha.domain.climb_performance import CLIMB_CHANCE, ClimbAttempt
from alpha.domain.climbs import ClimbSection, climb_elapsed_s
from alpha.domain.comparison import ComparisonResult
from alpha.domain.daylight import DaylightClock, light_at
from alpha.domain.geometry import TrackGeometry
from alpha.domain.heights import HeightProfile
from alpha.domain.line_comparison import STRETCH_CHANCE
from alpha.domain.pacing import LAST_TO_FIRST_CHANCE
from alpha.domain.paths import PathDifference, PathSummary, surface_group
from alpha.domain.profile import ProfileBin
from alpha.domain.quality import QualityWarning
from alpha.domain.reference_elevation import ElevationDrift
from alpha.domain.scenarios import (
    DinAssumptions,
    ScenarioResult,
    clock_times,
    format_clock,
)
from alpha.domain.terrain import TerrainSlopeSummary
from alpha.domain.track import Track
from alpha.explain import Explanation
from alpha.gpx.reader import GpxDocument, SourceTrack
from alpha.llm import OllamaStatus
from alpha.modelling import (
    ContextFit,
    ContextParams,
    Extrapolation,
    SampleResult,
    Validation,
)
from alpha.persistence import DemProfileRecord, TrackRecord, TripRecord
from alpha.weather import HOST as WEATHER_HOST
from alpha.weather import LICENCE_URL as WEATHER_LICENCE_URL
from alpha.weather import SOURCE_URL as WEATHER_SOURCE_URL

# 2: summary gained distance_raw_m; distance_in_stops_m -> distance_while_stopped_m
# 3: "elevation_series" (recorded or DEM, with provenance and attribution)
# 4: elevation check report; list items gained "dem_datasets"
# 5: elevation check gained "comparison.drift" and "warnings" (ELEVATION_DRIFT)
# 6: elevation check gained "terrain_slope" and "terrain_slope_note"
# 7: personal baseline report (Phase 7)
# 8: baseline report holds two models ("models": multiplier, split)
# 9: track records gained "effort"; baseline report gained "effort"
# 10: scenario report gained "personal" (fitted assumptions, ADR-019)
# 11: explanation report (ADR-020)
REPORT_FORMAT_VERSION = "42"


def elevation_series_report(dem: DemProfileRecord | None) -> dict[str, Any]:
    """Which elevation the elevation-dependent values use. DEM provenance and
    the dataset's attribution travel with every result derived from it."""
    if dem is None:  # same keys either way, so CLI and API JSON are identical
        return {
            "source": "recorded",
            **dict.fromkeys(
                (
                    "dataset_id",
                    "dataset_name",
                    "resolution_m",
                    "surface",
                    "vertical_datum",
                    "sample_spacing_m",
                    "retrieved_at_utc",
                    "attribution",
                )
            ),
        }
    return {
        "source": "dem",
        "dataset_id": dem.dataset_id,
        "dataset_name": dem.dataset_name,
        "resolution_m": dem.resolution_m,
        "surface": dem.surface,
        "vertical_datum": dem.vertical_datum,
        "sample_spacing_m": dem.sample_spacing_m,
        "retrieved_at_utc": dem.retrieved_at_utc.isoformat(),
        "attribution": dem.attribution,
    }


# Summary field -> (unit, decimals). Every summary value is calculated from the
# GPX; a missing value is reported as "unknown", never as zero.
SUMMARY_UNITS: dict[str, tuple[str, int]] = {
    "distance_m": ("m", 1),
    "distance_raw_m": ("m", 1),
    "distance_3d_m": ("m", 1),
    "ascent_m": ("m", 1),
    "descent_m": ("m", 1),
    "min_elevation_m": ("m", 1),
    "max_elevation_m": ("m", 1),
    "elapsed_time_s": ("s", 1),
    "moving_time_s": ("s", 1),
    "stopped_time_s": ("s", 1),
    "recording_gap_s": ("s", 1),
    "stop_count": ("count", 0),
    "distance_while_stopped_m": ("m", 1),
}


def _round(value: float | None, decimals: int) -> float | int | None:
    if value is None:
        return None
    if decimals == 0:
        return round(value)
    rounded = round(float(value), decimals)
    return 0.0 if rounded == 0 else rounded  # avoid "-0.0"


def summary_report(summary: TrackSummary) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for f in fields(summary):
        unit, decimals = SUMMARY_UNITS[f.name]
        value = getattr(summary, f.name)
        result[f.name] = {
            "value": _round(value, decimals),
            "unit": unit,
            "provenance": "unknown" if value is None else "calculated",
        }
    return result


def warning_report(w: QualityWarning) -> dict[str, Any]:
    report: dict[str, Any] = {"code": str(w.code), "message": w.message}
    if w.count is not None:
        report["count"] = w.count
    if w.point_indices:
        report["point_indices"] = list(w.point_indices)
    if w.bin_indices:
        report["bin_indices"] = list(w.bin_indices)
    return report


def track_report(
    track: Track, analysis: Analysis, dem: DemProfileRecord | None = None
) -> dict[str, Any]:
    return {
        "elevation_series": elevation_series_report(dem),
        "track": {
            "name": track.name,
            "activity_type": track.activity_type,
            "kind": {
                "value": str(track.kind),
                "inferred_by": str(track.kind_inferred_by),
            },
            "elevation_source": {
                "value": str(track.elevation_source),
                "inferred_by": str(track.elevation_source_inferred_by),
            },
            "point_count": track.point_count,
            "source_segment_count": track.source_segment_count,
            "elevation_coverage": _round(track.elevation_coverage, 4),
            "time_coverage": _round(track.time_coverage, 4),
        },
        "analysis": {
            "algorithm_version": analysis.algorithm_version,
            "params_hash": analysis.params_hash,
            "params": _params(analysis),
        },
        "summary": summary_report(analysis.summary),
        "gradient_distribution_m": {
            band: _round(metres, 1)
            for band, metres in analysis.gradient_distribution.items()
        },
        "climb_sections": [_climb_report(c, analysis.profile) for c in analysis.climbs],
        "profile": [
            {
                "index": b.index,
                "start_distance_m": _round(b.start_distance_m, 1),
                "end_distance_m": _round(b.end_distance_m, 1),
                "ele_start_m": _round(b.ele_start_m, 1),
                "ele_end_m": _round(b.ele_end_m, 1),
                "ele_change_m": _round(b.ele_change_m, 2),
                "gradient_percent": _round(b.gradient_percent, 2),
                "elapsed_s": _round(b.elapsed_s, 1),
            }
            for b in analysis.profile
        ],
        "warnings": [warning_report(w) for w in analysis.warnings],
    }


def _params(analysis: Analysis) -> dict[str, Any]:
    p = analysis.params
    result: dict[str, Any] = {
        f.name: getattr(p, f.name) for f in fields(p) if f.name != "quality"
    }
    result["quality"] = {f.name: getattr(p.quality, f.name) for f in fields(p.quality)}
    return result


def file_report(
    file_name: str,
    data: bytes,
    doc: GpxDocument,
    results: Sequence[tuple[SourceTrack, Analysis]],
) -> dict[str, Any]:
    """Full report for one GPX file: file facts, then one entry per track."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "file": {
            "name": file_name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
            "creator": doc.creator,
            "gpx_version": doc.gpx_version,
            "waypoint_count": doc.waypoint_count,
        },
        "warnings": [warning_report(w) for w in doc.warnings],
        "tracks": [
            {
                "source": {
                    "element": str(source.element),
                    "index": source.index_in_element,
                },
                "read_warnings": [warning_report(w) for w in source.read_warnings],
                **track_report(source.track, analysis),
            }
            for source, analysis in results
        ],
    }


def to_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _climb_report(
    c: ClimbSection | None, profile: Sequence[ProfileBin] = ()
) -> dict[str, Any] | None:
    if c is None:
        return None
    elapsed = climb_elapsed_s(tuple(profile), c) if profile else None
    return {
        "direction": str(c.direction),
        "start_distance_m": _round(c.start_distance_m, 1),
        "end_distance_m": _round(c.end_distance_m, 1),
        "elevation_change_m": _round(c.elevation_change_m, 1),
        "mean_gradient_percent": _round(c.mean_gradient_percent, 2),
        "max_bin_gradient_percent": _round(c.max_bin_gradient_percent, 2),
        "start_bin": c.start_bin,
        "end_bin": c.end_bin,
        # Observed (recorded times): stops included; null for a plan.
        "elapsed_s": _round(elapsed, 0),
        "rate_m_h": None
        if elapsed is None
        else round(c.elevation_change_m / elapsed * 3600),
    }


def stored_track_ref(
    track_id: int, source_filename: str, planned_track_id: int | None
) -> dict[str, Any]:
    return {
        "id": track_id,
        "source_filename": source_filename,
        "planned_track_id": planned_track_id,
    }


def comparison_report(
    ref_a: dict[str, Any],
    ref_b: dict[str, Any],
    result: ComparisonResult,
    dem_a: DemProfileRecord | None = None,
    dem_b: DemProfileRecord | None = None,
    plan: PlanAgainstActivity | None = None,
) -> dict[str, Any]:
    """B compared against A. Unknown values are null, never zero."""

    def decimals(metric: str) -> int:
        return SUMMARY_UNITS[metric][1]

    return {
        "format_version": REPORT_FORMAT_VERSION,
        "a": ref_a,
        "b": ref_b,
        "analysis": {
            "algorithm_version": result.algorithm_version,
            "params_hash": result.params_hash,
        },
        "metrics": [
            {
                "metric": d.metric,
                "unit": SUMMARY_UNITS[d.metric][0],
                "a": _round(d.a, decimals(d.metric)),
                "b": _round(d.b, decimals(d.metric)),
                "delta": _round(d.delta, decimals(d.metric)),
                "ratio": _round(d.ratio, 4),
                "material": d.material,
            }
            for d in result.metrics
        ],
        "gradient_bands_m": [
            {
                "band": b.band,
                "a": _round(b.a_m, 1),
                "b": _round(b.b_m, 1),
                "delta": _round(b.delta_m, 1),
                "material": b.material,
            }
            for b in result.bands
        ],
        "biggest_climb": {
            "a": _climb_report(result.biggest_climb_a),
            "b": _climb_report(result.biggest_climb_b),
        },
        "steepest_climb": {
            "a": _climb_report(result.steepest_climb_a),
            "b": _climb_report(result.steepest_climb_b),
        },
        "notes": list(result.notes),
        "elevation_series": {
            "a": elevation_series_report(dem_a),
            "b": elevation_series_report(dem_b),
        },
        "plan_against_activity": _plan_report(plan),
    }


def _plan_report(p: PlanAgainstActivity | None) -> dict[str, Any] | None:
    """The plan's estimated moving time next to the recorded one (14.2)."""
    if p is None:
        return None
    return {
        "plan_id": p.plan_id,
        "activity_id": p.activity_id,
        "recorded": {
            "provenance": "observed",
            "moving_time_s": _round(p.recorded_moving_s, 0),
            "elapsed_time_s": _round(p.recorded_elapsed_s, 0),
        },
        "estimates": [
            {
                "provenance": "estimated",
                "source": e.source,
                "label": e.label,
                "moving_s": round(e.moving_s),
                "range_s": [round(e.range_s[0]), round(e.range_s[1])],
            }
            for e in p.estimates
        ],
        "note": PLAN_NOTE,
        "start_passed": p.start_passed,
        "points": [
            {
                "kind": x.kind,
                "distance_m": round(x.distance_m),
                "estimated_s": [round(v) for v in x.estimated_s],
                "recorded": {
                    "provenance": "observed",
                    "moving_time_s": _round(x.recorded_moving_s, 0),
                    "elapsed_time_s": _round(x.recorded_elapsed_s, 0),
                },
                "offset_m": _round(x.offset_m, 0),
            }
            for x in p.points
        ],
        "points_note": PLAN_POINTS_NOTE if p.start_passed else PLAN_POINTS_NOTE_OFF,
    }


PLAN_NOTE = (
    "Estimated moving time of the plan (no breaks) next to the recorded moving "
    "time. The activity may have taken a different line or conditions than "
    "planned; the difference is what happened, not a judgement."
)

PLAN_POINTS_NOTE = (
    "Per timeline point: the estimated moving time from the plan's start "
    "(baseline, per estimate) and the recorded moving and elapsed time from "
    "where the activity passed the start to where it passed the point (its "
    "nearest point, the offset in metres). Points the activity did not pass "
    "have no recorded time."
)
PLAN_POINTS_NOTE_OFF = (
    PLAN_POINTS_NOTE
    + " The activity did not pass the plan's start: its recorded times count "
    "from the activity's own start."
)


def scenario_report(
    ref: dict[str, Any],
    result: ScenarioResult,
    observed: Sequence[ObservedTime],
    dem: DemProfileRecord | None = None,
    personal: PersonalAssumptions | None = None,
    start_s: float | None = None,
    daylight: DaylightClock | None = None,
) -> dict[str, Any]:
    """Scenario estimates with their assumptions, plus observed times. With
    ``start_s`` (seconds after midnight, Phase 15.8) the timeline carries
    estimated clock times."""
    a = result.assumptions
    clocks = None if start_s is None else clock_times(result, start_s)
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": ref,
        "provenance": "estimated",
        "method": {"name": result.method, "version": result.method_version},
        "analysis": {
            "algorithm_version": result.algorithm_version,
            "params_hash": result.params_hash,
        },
        "assumptions": {
            "source": str(a.source),
            "label": a.label,
            "horizontal_speed_m_h": a.horizontal_speed_m_h,
            "ascent_rate_m_h": a.ascent_rate_m_h,
            "descent_rate_m_h": a.descent_rate_m_h,
            "break_s": a.break_s,
            "delay_s": a.delay_s,
        },
        "inputs": {
            "provenance": "calculated",
            "distance_m": _round(result.inputs.distance_m, 1),
            "ascent_m": _round(result.inputs.ascent_m, 1),
            "descent_m": _round(result.inputs.descent_m, 1),
        },
        "scenarios": [
            {
                "label": s.label,
                "speed_multiplier": s.speed_multiplier,
                "estimated_duration_s": _round(s.estimated_duration_s, 0),
                "breakdown_s": {
                    "horizontal": _round(s.breakdown.horizontal_s, 0),
                    "vertical": _round(s.breakdown.vertical_s, 0),
                    "moving": _round(s.breakdown.moving_s, 0),
                    "break": _round(s.breakdown.break_s, 0),
                    "delay": _round(s.breakdown.delay_s, 0),
                },
            }
            for s in result.scenarios
        ],
        "observed": [
            {
                "provenance": "observed",
                "track_id": o.track_id,
                "name": o.name,
                "relation": str(o.relation),
                "moving_time_s": _round(o.moving_time_s, 0),
                "elapsed_time_s": _round(o.elapsed_time_s, 0),
                "implied_speed_multiplier": _round(o.implied_speed_multiplier, 3),
            }
            for o in observed
        ],
        "uncertainty_notes": list(result.uncertainty_notes),
        # Phase 14.1: moving time from the start to points of the route.
        "timeline": {
            "provenance": "estimated",
            "note": TIMELINE_NOTE,
            "start_time": None if start_s is None else format_clock(start_s),
            "clock_note": None if start_s is None else CLOCK_NOTE,
            "points": [
                {
                    "distance_m": round(p.distance_m, 0),
                    "elevation_m": _round(p.elevation_m, 0),
                    "kind": p.kind,
                    "moving_s": {
                        s.label: round(m, 0)
                        for s, m in zip(result.scenarios, p.moving_s, strict=True)
                    },
                    # Seconds after midnight of the start day (Phase 15.8).
                    "clock_s": None
                    if clocks is None
                    else {
                        s.label: round(c / 60) * 60
                        for s, c in zip(result.scenarios, clocks[i], strict=True)
                    },
                    # Daylight at that clock time (Phase 15.9).
                    "light": None
                    if clocks is None or daylight is None
                    else {
                        s.label: light_at(daylight, c)
                        for s, c in zip(result.scenarios, clocks[i], strict=True)
                    },
                }
                for i, p in enumerate(result.timeline)
            ],
        },
        "daylight": daylight_report(daylight),
        "heights": heights_report(result.heights),
        "elevation_series": elevation_series_report(dem),
        "personal": _personal_report(personal),
    }


HEIGHTS_NOTE = (
    "Distance and estimated moving time (baseline scenario, no breaks) in "
    "each height band, from the elevation profile; a stretch of the profile "
    "that crosses a band edge is split in proportion. Climbing stretches: "
    "from a low point to a high point without a descent of more than {drop} "
    "m in between, the longest by estimated time. Elevation only: it says "
    "nothing about weather, snow, or conditions at that height."
)


def heights_report(h: HeightProfile | None) -> dict[str, Any] | None:
    """Phase 15.11: height bands and climbing stretches, estimated."""
    if h is None:
        return None
    p = h.params
    return {
        "provenance": "estimated",
        "band_m": p.band_m,
        "bands": [
            {
                "from_m": round(b.from_m),
                "to_m": round(b.to_m),
                "distance_m": round(b.distance_m),
                "moving_s": round(b.moving_s),
            }
            for b in h.bands
        ],
        "stretches": [
            {
                "start_distance_m": round(x.start_distance_m),
                "end_distance_m": round(x.end_distance_m),
                "from_elevation_m": _round(x.from_elevation_m, 0),
                "to_elevation_m": _round(x.to_elevation_m, 0),
                "ascent_m": round(x.ascent_m),
                "descent_m": round(x.descent_m),
                "moving_s": round(x.moving_s),
            }
            for x in h.stretches
        ],
        "params": {
            "stretch_drop_m": p.stretch_drop_m,
            "stretch_min_gain_m": p.stretch_min_gain_m,
            "stretch_count": p.stretch_count,
        },
        "note": HEIGHTS_NOTE.format(drop=f"{p.stretch_drop_m:g}"),
    }


DAYLIGHT_NOTE = (
    "Sunrise and sunset at the route's start for this date, in this "
    "computer's time zone, for a sea-level horizon: mountains can hide the "
    "sun earlier, and a summit sees it longer. Civil dusk: about when it "
    "gets too dark to see without a lamp in open terrain; earlier in a "
    "forest or a valley."
)


def daylight_report(d: DaylightClock | None) -> dict[str, Any] | None:
    """Phase 15.9: times only, never the place they were computed for."""
    if d is None:
        return None
    sign = "-" if d.utc_offset_s < 0 else "+"
    minutes = round(abs(d.utc_offset_s) / 60)
    return {
        "provenance": "calculated",
        "date": d.day.isoformat(),
        "utc_offset": f"{sign}{minutes // 60:02d}:{minutes % 60:02d}",
        "civil_dawn_s": _round(d.civil_dawn_s, 0),
        "sunrise_s": _round(d.sunrise_s, 0),
        "sunset_s": _round(d.sunset_s, 0),
        "civil_dusk_s": _round(d.civil_dusk_s, 0),
        "polar": d.polar,
        "note": DAYLIGHT_NOTE,
    }


CLOCK_NOTE = (
    "Clock times: the start time you gave plus the estimated time; breaks and "
    "delay are spread in proportion to the moving time, so the end includes "
    "them all. An estimate, not a schedule; daylight and conditions are yours "
    "to check."
)

TIMELINE_NOTE = (
    "Moving time from the start, by the same method and speeds as the "
    "scenarios, applied to the route up to each point. Breaks and delay are "
    "not placed along the route; add your own. Times are estimates, not a "
    "schedule to keep."
)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def record_report(r: TrackRecord) -> dict[str, Any]:
    """Stored track metadata (no points, no coordinates)."""
    return {
        "id": r.id,
        "source_file_id": r.source_file_id,
        "source_filename": r.source_filename,
        "gpx_element": r.gpx_element,
        "index_in_element": r.index_in_element,
        "name": r.name,
        "activity_type": r.activity_type,
        "kind": {"value": str(r.kind), "inferred_by": str(r.kind_inferred_by)},
        "elevation_source": {
            "value": str(r.elevation_source),
            "inferred_by": str(r.elevation_source_inferred_by),
        },
        "planned_track_id": r.planned_track_id,
        "point_count": r.point_count,
        "has_elevation": r.has_elevation,
        "has_timestamps": r.has_timestamps,
        "started_at_utc": _iso(r.started_at_utc),
        "effort": None if r.effort is None else str(r.effort),
        "conditions": [str(c) for c in r.conditions],
        "equipment": [str(e) for e in r.equipment],
        "season": None if r.season is None else str(r.season),
        "return_way": None if r.return_way is None else str(r.return_way),
        "return_track_id": r.return_track_id,
        "imported_at_utc": _iso(r.imported_at_utc),
        "read_warnings": [warning_report(w) for w in r.read_warnings],
    }


def list_item_report(
    record: TrackRecord, summary: TrackSummary, dem_datasets: Sequence[str] = ()
) -> dict[str, Any]:
    return {
        "record": record_report(record),
        "summary": summary_report(summary),
        "dem_datasets": list(dem_datasets),
    }


def elevation_check_report(ref: dict[str, Any], view: ElevationView) -> dict[str, Any]:
    """Recorded elevation compared with a stored DEM profile (ADR-012)."""
    p, c = view.profile, view.comparison
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": ref,
        "elevation_series": elevation_series_report(p),
        "tiles": list(p.tiles),
        "downloaded_tiles": list(view.downloaded_tiles),
        "reused_stored_profile": view.reused,
        "comparison": {
            "provenance": "calculated",
            "difference": "recorded minus DEM",
            "compared_points": c.compared_points,
            "reference_coverage": _round(c.reference_coverage, 4),
            "median_difference_m": _round(c.median_difference_m, 1),
            "mean_difference_m": _round(c.mean_difference_m, 1),
            "std_difference_m": _round(c.std_difference_m, 1),
            "p95_abs_difference_m": _round(c.p95_abs_difference_m, 1),
            "max_abs_difference_m": _round(c.max_abs_difference_m, 1),
            "max_abs_difference_at_m": _round(c.max_abs_difference_at_m, 0),
            "ascent_recorded_m": _round(c.ascent_recorded_m, 1),
            "descent_recorded_m": _round(c.descent_recorded_m, 1),
            "ascent_dem_m": _round(c.ascent_reference_m, 1),
            "descent_dem_m": _round(c.descent_reference_m, 1),
            "drift": _drift_report(c.drift),
        },
        "warnings": [warning_report(w) for w in c.warnings],
        "terrain_slope": _slope_report(view.slope),
        "terrain_slope_note": view.slope_note,
    }


def _slope_report(s: TerrainSlopeSummary | None) -> dict[str, Any] | None:
    if s is None:
        return None
    return {
        "provenance": "calculated",
        "meaning": "steepness of the ground around the track, not the track "
        "gradient and not a hazard rating",
        "baseline_m": s.baseline_m,
        "bands_m": [
            {"band_deg": b.label, "distance_m": _round(b.distance_m, 0)}
            for b in s.bands
        ],
        "unknown_m": _round(s.unknown_m, 0),
        "median_deg": _round(s.median_deg, 1),
        "p90_deg": _round(s.p90_deg, 1),
        "max_deg": _round(s.max_deg, 1),
        "max_at_m": _round(s.max_at_m, 0),
    }


def _drift_report(d: ElevationDrift | None) -> dict[str, Any] | None:
    if d is None:
        return None
    return {
        "range_m": _round(d.range_m, 1),
        "start_m": _round(d.start_m, 1),
        "end_m": _round(d.end_m, 1),
        "min_m": _round(d.min_m, 1),
        "min_at_m": _round(d.min_at_m, 0),
        "max_m": _round(d.max_m, 1),
        "max_at_m": _round(d.max_at_m, 0),
        "window_m": d.window_m,
    }


def baseline_report(view: BaselineView) -> dict[str, Any]:
    """Personal speed models on DIN 33466 (ADR-016, ADR-017). Per-activity
    ratios are observed; factors, intervals, and errors are fitted."""
    f, s, bp = view.fit, view.split, view.baseline_params
    ref = f.reference

    def interval(i: tuple[float, float] | None) -> list[float] | None:
        return None if i is None else [round(i[0], 3), round(i[1], 3)]

    def assumptions(a: DinAssumptions | None) -> dict[str, Any] | None:
        if a is None:
            return None
        return {
            "source": str(a.source),
            "label": a.label,
            "horizontal_speed_m_h": round(a.horizontal_speed_m_h, 1),
            "ascent_rate_m_h": round(a.ascent_rate_m_h, 1),
            "descent_rate_m_h": round(a.descent_rate_m_h, 1),
        }

    def validation(v: Validation | None) -> dict[str, Any] | None:
        if v is None:
            return None
        return {
            "method": "leave one route out",
            "folds": v.folds,
            "median_abs_error": round(v.median_abs_error, 4),
            "max_abs_error": round(v.max_abs_error, 4),
        }

    multiplier = {
        "status": str(f.status),
        "min_routes": f.min_groups,
        "provenance": "fitted" if f.multiplier is not None else None,
        "speed_multiplier": _round(f.multiplier, 3),
        "spread_log": _round(f.spread, 4),
        "average_interval_95": interval(f.average_interval),
        "single_activity_interval_95": interval(f.single_interval),
        "assumptions": assumptions(f.assumptions),
        "validation": validation(f.validation),
    }
    split = {
        "status": str(s.status),
        "reason": s.reason,
        "min_routes": s.min_groups,
        "ratio_range": _round(s.ratio_range, 3),
        "min_ratio_range": s.min_ratio_range,
        "provenance": "fitted" if s.horizontal_factor is not None else None,
        "horizontal_factor": _round(s.horizontal_factor, 3),
        "vertical_factor": _round(s.vertical_factor, 3),
        "horizontal_interval_95": interval(s.horizontal_interval),
        "vertical_interval_95": interval(s.vertical_interval),
        "residual_spread_log": _round(s.residual_spread, 4),
        "assumptions": assumptions(s.assumptions),
        "validation": validation(s.validation),
    }
    split_by_track = {r.sample.track_id: r for r in s.samples}

    def activity(r: SampleResult) -> dict[str, Any]:
        x = r.sample
        sp = split_by_track[x.track_id]
        return {
            "track_id": x.track_id,
            "name": x.name,
            "route": x.group,
            "started_at_utc": _iso(x.started_at_utc),
            "distance_m": _round(x.distance_m, 1),
            "ascent_m": _round(x.ascent_m, 1),
            "descent_m": _round(x.descent_m, 1),
            "moving_time_s": _round(x.moving_time_s, 0),
            "effort": str(x.effort) if x.effort else None,
            "reference_moving_s": _round(r.reference_moving_s, 0),
            "vertical_horizontal_ratio": _round(
                sp.reference_vertical_s / sp.reference_horizontal_s, 3
            ),
            "implied_speed_multiplier": round(r.implied_multiplier, 3),
            "loo_error_multiplier": _round(r.error_ratio, 4),
            "loo_error_split": _round(sp.error_ratio, 4),
        }

    return {
        "format_version": REPORT_FORMAT_VERSION,
        "method": "din33466",
        "elevation": view.params.elevation,
        "analysis": {
            "algorithm_version": ALGORITHM_VERSION,
            "params_hash": params_hash(view.params),
        },
        "reference": {
            "label": ref.label,
            "horizontal_speed_m_h": ref.horizontal_speed_m_h,
            "ascent_rate_m_h": ref.ascent_rate_m_h,
            "descent_rate_m_h": ref.descent_rate_m_h,
        },
        "requirements": {
            "min_moving_s": bp.min_moving_s,
            "activity_types": list(bp.activity_types),
        },
        "n_activities": f.n_activities,
        "n_routes": f.n_groups,
        # Generated activities among the fitted ones (synthetic profile, ADR-021).
        "synthetic_data": view.synthetic_data,
        "synthetic_track_ids": list(view.synthetic_track_ids),
        "models": {"multiplier": multiplier, "split": split},
        # Does the per-route factor trend with the route? (ADR-024)
        "diagnostics": {
            "trends": [
                {
                    "against": t.against,
                    "provenance": "calculated",
                    "spearman_rho": round(t.spearman_rho, 3),
                    "threshold": round(t.threshold, 3),
                    "n_routes": t.n_routes,
                    "flagged": t.flagged,
                }
                for t in view.trends
            ],
        },
        "effort": {
            "fitted_on": bp.effort,
            "included": [str(e) if e else "not stated" for e in bp.efforts],
            "observed_by_effort": [
                {
                    "effort": str(g.effort) if g.effort else "not stated",
                    "n_activities": g.n_activities,
                    "provenance": "observed",
                    "mean_implied_multiplier": round(g.mean_implied_multiplier, 3),
                }
                for g in view.effort_groups
            ],
            "outside_fit": [
                {
                    "track_id": p.sample.track_id,
                    "name": p.sample.name,
                    "effort": str(p.sample.effort) if p.sample.effort else None,
                    "pace_vs_multiplier": _round(p.vs_multiplier, 3),
                    "pace_vs_split": _round(p.vs_split, 3),
                }
                for p in view.outside_effort
            ],
        },
        "context_factors": _context_report(view.context),
        "activities": [activity(r) for r in f.samples],
        "excluded": [
            {"track_id": e.track_id, "name": e.name, "reason": e.reason}
            for e in view.excluded
        ],
    }


CONTEXT_PARAMS = ContextParams()  # the gates personal_baseline uses
CONTEXT_NOTE = (
    "A context factor compares the pace of your fitted activities with and "
    "without a note, other notes held equal: 0.85 means 15 % slower with it. "
    "It describes what went together, not a cause, and is not used in "
    "scenarios. Notes on only some of the activities that had a condition "
    "make the factor look weaker than it is."
)


def _context_report(c: ContextFit | None) -> dict[str, Any] | None:
    """Context factors (Phase 12.4, ADR-030): fitted from the user's notes."""
    if c is None:
        return None

    def interval(i: tuple[float, float] | None) -> list[float] | None:
        return None if i is None else [round(i[0], 3), round(i[1], 3)]

    v = c.validation
    return {
        "status": str(c.status),
        "provenance": "fitted",
        "n_activities": c.n_activities,
        "n_routes": c.n_routes,
        "requirements": {
            "min_with": CONTEXT_PARAMS.min_with,
            "min_with_routes": CONTEXT_PARAMS.min_with_routes,
            "min_without_routes": CONTEXT_PARAMS.min_without_routes,
            "max_overlap": CONTEXT_PARAMS.max_overlap,
        },
        "multiplier_without_notes": _round(c.multiplier, 3),
        "factors": [
            {
                "note": x.note,
                "status": str(x.status),
                "n_with": x.n_with,
                "n_with_routes": x.n_with_routes,
                "n_without_routes": x.n_without_routes,
                "factor": _round(x.factor, 3),
                "interval_95": interval(x.interval),
                "overlaps_with": list(x.overlaps_with),
            }
            for x in c.factors
        ],
        "validation": None
        if v is None
        else {
            "folds": v.folds,
            "median_abs_error": round(v.median_abs_error, 4),
            "median_abs_error_without_notes": round(v.median_abs_error_without, 4),
        },
        "note": CONTEXT_NOTE,
    }


def _personal_report(p: PersonalAssumptions | None) -> dict[str, Any] | None:
    """What fitted assumptions rest on (ADR-019); null for preset/user ones."""
    if p is None:
        return None
    return {
        "provenance": "fitted",
        "model": p.model,
        "n_activities": p.n_activities,
        "n_routes": p.n_routes,
        "effort": p.effort,
        "loo_median_abs_error": round(p.median_abs_error, 4),
        "range_multipliers": [round(k, 4) for k in p.range_multipliers],
        "range_meaning": "95 % range for a single new hike (own variation)",
        "synthetic_data": p.synthetic_data,
        "extrapolation": _extrapolation_report(p.extrapolation),
    }


def _extrapolation_report(e: Extrapolation | None) -> dict[str, Any] | None:
    """The route against the fitted routes (ADR-024); calculated."""
    if e is None:
        return None
    return {
        "provenance": "calculated",
        "route_vertical_horizontal_ratio": round(e.route_ratio, 3),
        "max_fitted_vertical_horizontal_ratio": round(e.max_fitted_ratio, 3),
        "route_reference_moving_s": round(e.route_reference_s, 0),
        "max_fitted_reference_moving_s": round(e.max_fitted_reference_s, 0),
        "length_factor": e.length_factor,
        "steeper_than_fitted": e.steeper_than_fitted,
        "longer_than_fitted": e.longer_than_fitted,
    }


def explanation_report(e: Explanation, notes: Sequence[str] = ()) -> dict[str, Any]:
    """A plain-language explanation and the facts it may use (ADR-020)."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "topic": e.topic,
        "source": e.source,
        "model": e.model,
        "statements": [
            {"text": s.text, "facts": list(s.facts), "caveat": s.caveat}
            for s in e.statements
        ],
        "boundary": e.boundary,
        "fallback_reasons": list(e.fallback_reasons),
        "notes": list(notes),
        "facts": [
            {
                "key": f.key,
                "label": f.label,
                "display": f.display(),
                "provenance": f.provenance,
            }
            for f in (e.facts or ())
        ],
    }


def profiles_report(profiles: Sequence[Profile], active: Profile) -> dict[str, Any]:
    """Local profiles (ADR-021). Paths are not reported: the page needs only
    names, and the folder layout stays on this computer."""
    return {
        "active": active.name,
        "profiles": [
            {"name": p.name, "synthetic_data": p.synthetic, "active": p == active}
            for p in profiles
        ],
    }


def geometry_report(ref: dict[str, Any], geometry: TrackGeometry) -> dict[str, Any]:
    """Coordinates for the local map (ADR-022). The only output of ALPHA
    with coordinates: served to the page, never printed by the CLI, logged,
    put into another report, or sent to a language model."""
    parts = [
        {
            "lat_deg": [round(float(v), 6) for v in part.lat_deg],
            "lon_deg": [round(float(v), 6) for v in part.lon_deg],
            "distance_m": [round(float(v), 1) for v in part.distance_m],
        }
        for part in geometry.parts
    ]
    lats = [v for p in parts for v in p["lat_deg"]]
    lons = [v for p in parts for v in p["lon_deg"]]
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": ref,
        "tolerance_m": geometry.tolerance_m,
        "point_count_raw": geometry.point_count_raw,
        "point_count": geometry.point_count,
        "bbox_deg": [min(lons), min(lats), max(lons), max(lats)] if lats else None,
        "parts": parts,
    }


PATH_NOTE = (
    "What OpenStreetMap contributors have mapped near the track: path type and "
    "surface, as mapped. Not a difficulty or safety rating. 'unmatched': no "
    "mapped way within max_distance_m (off-trail, or missing in OSM); "
    "'not_covered': outside the OSM regions that were read."
)


def _path_summary(s: PathSummary) -> dict[str, Any]:
    def metres(d: dict[str, float]) -> dict[str, float]:
        return {k: round(v, 1) for k, v in d.items()}

    return {
        "total_m": round(s.total_m, 1),
        "matched_m": round(s.matched_m, 1),
        "unmatched_m": round(s.unmatched_m, 1),
        "not_covered_m": round(s.not_covered_m, 1),
        "by_category_m": metres(s.by_category_m),
        "by_surface_group_m": metres(s.by_surface_group_m),
        "by_surface_m": metres(s.by_surface_m),
    }


def _path_source(view: PathView) -> dict[str, Any]:
    return {
        "data": "OpenStreetMap",
        "attribution": view.source.get("attribution"),
        "regions": [
            {"id": r["id"], "name": r["name"]} for r in view.source.get("regions", [])
        ],
        "created_utc": view.source.get("created_utc"),
    }


def path_report(ref: dict[str, Any], view: PathView) -> dict[str, Any]:
    """Path type and surface along a track (ADR-025). No coordinates."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": ref,
        "provenance": "as mapped",
        "source": _path_source(view),
        "params": {"max_distance_m": view.params.max_distance_m},
        "note": PATH_NOTE,
        "total": _path_summary(view.total),
        "climb_sections": [
            {
                "direction": str(c.direction),
                "start_distance_m": round(c.start_distance_m, 1),
                "end_distance_m": round(c.end_distance_m, 1),
                "paths": _path_summary(summary),
            }
            for c, summary in view.sections
        ],
        "bins": [
            {
                "start_distance_m": round(b.start_distance_m, 1),
                "end_distance_m": round(b.end_distance_m, 1),
                "status": b.status,
                "category": b.category,
                "highway": b.highway,
                "surface": b.surface,
                "surface_group": (
                    surface_group(b.surface) if b.status == "matched" else None
                ),
                "tracktype": b.tracktype,
            }
            for b in view.bins
        ],
    }


def _share(m: float, total_m: float) -> float | None:
    return round(m / total_m, 3) if total_m > 0 else None


def _path_differences(
    rows: tuple[PathDifference, ...], total_a: float, total_b: float
) -> list[dict[str, Any]]:
    return [
        {
            "key": r.key,
            "a_m": round(r.a_m, 1),
            "b_m": round(r.b_m, 1),
            "delta_m": round(r.delta_m, 1),
            "a_share": _share(r.a_m, total_a),
            "b_share": _share(r.b_m, total_b),
        }
        for r in rows
    ]


def path_comparison_report(
    ref_a: dict[str, Any], ref_b: dict[str, Any], view: PathComparisonView
) -> dict[str, Any]:
    """Path type and surface of B against A (ADR-025). Shares are of each
    track's whole length, so unmatched parts are visible. No coordinates."""
    c = view.comparison

    def coverage(s: PathSummary) -> dict[str, float]:
        return {
            "total_m": round(s.total_m, 1),
            "matched_m": round(s.matched_m, 1),
            "unmatched_m": round(s.unmatched_m, 1),
            "not_covered_m": round(s.not_covered_m, 1),
        }

    return {
        "format_version": REPORT_FORMAT_VERSION,
        "a": ref_a,
        "b": ref_b,
        "provenance": "as mapped",
        "source": _path_source(view.a),
        "params": {"max_distance_m": view.a.params.max_distance_m},
        "note": PATH_NOTE,
        "coverage": {"a": coverage(c.a), "b": coverage(c.b)},
        "by_category": _path_differences(c.by_category, c.a.total_m, c.b.total_m),
        "by_surface_group": _path_differences(
            c.by_surface_group, c.a.total_m, c.b.total_m
        ),
    }


def context_report(r: TrackRecord) -> dict[str, Any]:
    """The season and the user's notes of a track (fixed values only), for
    explanations (Phase 12)."""
    return {
        "season": None if r.season is None else str(r.season),
        "conditions": [str(c) for c in r.conditions],
        "equipment": [str(e) for e in r.equipment],
    }


def comparison_explanation_input(
    comparison: dict[str, Any],
    paths: dict[str, Any] | None,
    records: tuple[TrackRecord, ...] | None = None,
) -> dict[str, Any]:
    """What the comparison explanation reads: the comparison report, when
    OSM data exists the path comparison report under ``paths``, and the
    season and notes of A and B under ``context``."""
    out = {**comparison, "paths": paths}
    if records is not None:
        out["context"] = {
            "a": context_report(records[0]),
            "b": context_report(records[1]),
        }
    return out


def track_explanation_input(view: TrackView) -> dict[str, Any]:
    """What the track explanation reads: the stored track report and the
    season and notes under ``context``."""
    return {**stored_track_report(view), "context": context_report(view.record)}


def stored_track_report(view: TrackView) -> dict[str, Any]:
    """``alpha show ID --json`` and ``GET /tracks/{id}``."""
    r = view.record
    return {
        "stored": stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        **track_report(view.track, view.analysis, view.dem),
        "route": route_report(view.route),
    }


def route_report(route: RouteInfo | None) -> dict[str, Any] | None:
    """A planned route's way back (Phase 15, ADR-035); null for other
    tracks. Distances only, never coordinates."""
    if route is None:
        return None
    return {
        "return_way": None if route.return_way is None else str(route.return_way),
        "return_track_id": route.return_track_id,
        "end_to_start_m": _round(route.end_to_start_m, 0),
        "turnaround_distance_m": _round(route.turnaround_distance_m, 1),
        "back_reversed": route.back_reversed,
        "gap_m": _round(route.gap_m, 0),
        "legs": [
            {
                "track_id": leg.track_id,
                "reversed": leg.reversed,
                "distance_m": _round(leg.summary.distance_m, 1),
                "ascent_m": _round(leg.summary.ascent_m, 1),
                "descent_m": _round(leg.summary.descent_m, 1),
            }
            for leg in route.legs
        ],
    }


# --- progress (Phase 11.3, ADR-026) ---------------------------------------------------

PROGRESS_NOTES = (
    "Speed factor (observed): the DIN 33466 moving time at the standard speeds "
    "divided by your recorded moving time; above 1 is faster than the standard "
    "hiker. It compares activities on different routes, so terrain explains part "
    "of the differences.",
    "The band is your fitted personal factor and the 95 % range for one new "
    "hike (alpha baseline). ALPHA shows the points; it does not claim a trend "
    "over time.",
    "Fastest climb: net ascent over the time spent on the climb section, stops "
    "included.",
    "Months are calendar months of the start time in UTC.",
    "Seasons are meteorological (whole months; winter is December to February "
    "in the northern hemisphere, June to August in the southern one). "
    "Conditions and equipment are your own notes; ALPHA does not judge them.",
    "Same line: activities that each follow the other's line for at least the "
    "share shown, recognised by their shape (provisional thresholds). "
    "Calculated, not linked: your personal speeds still group routes by the "
    "linked plan.",
)


# Relative to the first activity of a same-line group (ADR-032).
_DIRECTION = {True: "same", False: "reversed", None: "unclear"}


def progress_report(view: ProgressView) -> dict[str, Any]:
    """Activities over time, monthly volume, repeated routes, and personal
    bests. Values are observed or calculated; only the band is fitted."""
    f = view.baseline.fit

    def interval(i: tuple[float, float] | None) -> list[float] | None:
        return None if i is None else [round(i[0], 3), round(i[1], 3)]

    def who(a: Any) -> dict[str, Any]:
        return {
            "track_id": a.track_id,
            "name": a.name,
            "started_at_utc": _iso(a.started_at_utc),
        }

    points = {a.track_id: a for a in view.points}
    notes = list(PROGRESS_NOTES)
    undated = sum(1 for a in view.points if a.started_at_utc is None)
    if undated:
        notes.append(f"{undated} activities have no start time: not in months.")
    if f.multiplier is None:
        notes.append(
            f"No band: the personal model is not fitted ({f.n_groups} of "
            f"{f.min_groups} routes with effort "
            f"'{view.baseline.baseline_params.effort}')."
        )
    if not view.repeated:
        notes.append(
            "Repeated routes come from activities linked to the same planned "
            "route (Followed plan); none has two or more yet."
        )
    if view.climbs:
        notes.append(
            "Repeated climbs: uphill climb sections of different activities "
            "that run within 50 m of each other for at least 80 % of both; "
            "times on the climb only. Between walks by the same hiker, about "
            "0.91 to 1.10 times is day-to-day pace."
        )
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "synthetic_data": view.baseline.synthetic_data,
        "params": {
            "min_climb_gain_m": view.params.min_climb_gain_m,
            "same_line_min_share": view.route_group_params.min_share,
            "same_line_max_distance_m": view.route_group_params.max_distance_m,
        },
        "reference": f.reference.label,
        "fitted": {
            "status": str(f.status),
            "provenance": "fitted" if f.multiplier is not None else None,
            "effort": view.baseline.baseline_params.effort,
            "n_activities": f.n_activities,
            "n_routes": f.n_groups,
            "speed_multiplier": _round(f.multiplier, 3),
            "average_interval_95": interval(f.average_interval),
            "single_activity_interval_95": interval(f.single_interval),
        },
        "activities": [
            {
                **who(a),
                "effort": None if a.effort is None else str(a.effort),
                "route": a.route,
                "distance_m": round(a.distance_m, 1),
                "ascent_m": _round(a.ascent_m, 1),
                "moving_time_s": _round(a.moving_time_s, 0),
                "max_elevation_m": _round(a.max_elevation_m, 1),
                "speed_factor": _round(a.speed_factor, 3),
                "in_fit": a.in_fit,
                "season": None if a.season is None else str(a.season),
                "conditions": [str(c) for c in a.conditions],
                "equipment": [str(e) for e in a.equipment],
            }
            for a in view.points
        ],
        "months": [
            {
                "month": m.period,
                "activities": m.activities,
                "distance_m": round(m.distance_m, 1),
                "ascent_m": _round(m.ascent_m, 1),
                "ascent_known": m.ascent_known,
                "moving_time_s": _round(m.moving_time_s, 0),
                "moving_known": m.moving_known,
            }
            for m in view.months
        ],
        "years": [
            {
                "year": y.period,
                "activities": y.activities,
                "distance_m": round(y.distance_m, 1),
                "ascent_m": _round(y.ascent_m, 1),
                "ascent_known": y.ascent_known,
                "moving_time_s": _round(y.moving_time_s, 0),
                "moving_known": y.moving_known,
            }
            for y in view.years
        ],
        "bests": [
            {
                "key": b.key,
                "value": round(b.value, 1),
                "unit": b.unit,
                "provenance": "observed",
                **who(b.point),
                "climb": None
                if b.climb is None
                else {
                    "start_distance_m": round(b.climb.start_distance_m, 1),
                    "end_distance_m": round(b.climb.end_distance_m, 1),
                    "gain_m": round(b.climb.gain_m, 1),
                    "elapsed_s": round(b.climb.elapsed_s, 0),
                },
            }
            for b in view.bests
        ],
        "repeated_routes": [
            {
                "route": r.route,
                "activities": [
                    {
                        **who(a),
                        "moving_time_s": _round(a.moving_time_s, 0),
                        "speed_factor": _round(a.speed_factor, 3),
                    }
                    for a in r.activities
                ],
            }
            for r in view.repeated
        ],
        "repeated_climbs": [
            {
                "provenance": "calculated",
                "min_share": round(g.min_score, 3),
                "attempts": [
                    {**who(points[a.track_id]), **_climb_attempt(a)} for a in g.attempts
                ],
            }
            for g in view.climbs
        ],
        "same_line_routes": [
            {
                "provenance": "calculated",
                "min_share": round(g.min_score, 3),
                "activities": [
                    {
                        **who(points[m.track_id]),
                        "direction": _DIRECTION[m.same_direction],
                        "route": points[m.track_id].route,
                        "moving_time_s": _round(points[m.track_id].moving_time_s, 0),
                        "speed_factor": _round(points[m.track_id].speed_factor, 3),
                    }
                    for m in g.members
                ],
            }
            for g in view.same_line
        ],
        "left_out": [
            {"track_id": x.track_id, "name": x.name, "reason": x.reason}
            for x in view.left_out
        ],
        "notes": notes,
    }


def previews_report(
    previews: Sequence[ProfilePreview], points: int, elevation: str
) -> dict[str, Any]:
    """Small profiles for the track list: elevation at evenly spaced
    distances (calculated from each track's profile). No coordinates."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "elevation": elevation,
        "points": points,
        "tracks": [
            {
                "track_id": pv.track_id,
                "distance_m": _round(pv.distance_m, 1),
                "elevation_m": None if pv.elevation_m is None else list(pv.elevation_m),
            }
            for pv in previews
        ],
    }


# --- weather of a past activity (Phase 12.3, ADR-029) -------------------------------

WEATHER_NOTES = (
    "Reanalysis: modelled weather for a grid cell of about 11 km around the "
    "track, at the cell's own elevation. Weather on the trail can differ, "
    "most of all in the mountains.",
    "ALPHA shows the weather of a past activity only. It gives no forecast "
    "and does not judge conditions; the values are not used in any other "
    "calculation.",
)


def weather_report(view: WeatherView) -> dict[str, Any]:
    """Stored weather of an activity, summarised over its time window. No
    coordinates: the coarse location that was sent is not kept."""
    r, q, w, s = view.record, view.request, view.stored, view.summary
    hours: list[dict[str, Any]] = []
    if w is not None and s is not None:
        h = w.hourly
        first = s.start_utc_s - 3600
        last = s.end_utc_s + 3600
        hours = [
            {
                "time_utc": _iso(datetime.fromtimestamp(t, UTC)),
                "temperature_c": _round(h.temperature_c[i], 1),
                "precipitation_mm": _round(h.precipitation_mm[i], 1),
                "snowfall_cm": _round(h.snowfall_cm[i], 2),
                "wind_speed_m_s": _round(h.wind_speed_m_s[i], 1),
                "wind_gusts_m_s": _round(h.wind_gusts_m_s[i], 1),
            }
            for i, t in enumerate(h.time_utc_s)
            if first <= t <= last
        ]
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        "request": {
            "host": WEATHER_HOST,
            "first_date": q.first_date.isoformat(),
            "last_date": q.last_date.isoformat(),
            "grid_deg": q.grid_deg,
        },
        "stored": w is not None,
        "source": None
        if w is None
        else {
            "name": w.source,
            "model": w.model,
            "attribution": w.attribution,
            "url": WEATHER_SOURCE_URL,
            "licence_url": WEATHER_LICENCE_URL,
            "retrieved_at_utc": _iso(w.retrieved_at_utc),
            "cell_elevation_m": _round(w.cell_elevation_m, 0),
        },
        "provenance": "estimated",
        "summary": None
        if s is None
        else {
            "start_utc": _iso(datetime.fromtimestamp(s.start_utc_s, UTC)),
            "end_utc": _iso(datetime.fromtimestamp(s.end_utc_s, UTC)),
            "hours": s.hours,
            "temperature_min_c": _round(s.temperature_min_c, 1),
            "temperature_max_c": _round(s.temperature_max_c, 1),
            "temperature_mean_c": _round(s.temperature_mean_c, 1),
            "precipitation_mm": _round(s.precipitation_mm, 1),
            "wet_hours": s.wet_hours,
            "snowfall_cm": _round(s.snowfall_cm, 1),
            "wind_max_m_s": _round(s.wind_max_m_s, 1),
            "gusts_max_m_s": _round(s.gusts_max_m_s, 1),
        },
        "hourly": hours,
        "notes": list(WEATHER_NOTES),
    }


# --- pacing (Phase 15.2, ADR-033) ----------------------------------------------

PACING_NOTES = (
    "Pacing is calculated from your recording: moving time for every 50 m of "
    "the way, with stops and recording gaps counted apart as not moving.",
    "The speed factor of a part is the time a standard hiker (DIN 33466) needs "
    "for its distance, ascent, and descent, divided by your moving time there: "
    "above 1 is faster than the standard hiker. Last against first compares "
    "the two for their terrain; it does not say why one was slower "
    "(tiredness, path surface, weather, or a short stop not recognised as one "
    "all look the same).",
    "On generated hikes without any slowdown, last against first ranged from "
    "about 0.82 to 1.07 in three parts: a single hike in that range shows no "
    "difference ALPHA can tell apart from chance.",
)


def pacing_report(view: PacingView) -> dict[str, Any]:
    """Pace by gradient band and by part of an activity. Descriptive only."""
    r, p = view.record, view.pacing
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        "provenance": "calculated",
        "analysis": {
            "algorithm_version": view.analysis.algorithm_version,
            "params_hash": view.analysis.params_hash,
        },
        "elevation_series": elevation_series_report(view.dem),
        "params": {"parts": view.params.parts},
        "unknown_reason": view.unknown_reason,
        "moving_time_s": None if p is None else round(p.moving_s, 0),
        "bands": []
        if p is None
        else [
            {
                "band": b.band,
                "distance_m": round(b.distance_m, 1),
                "climb_m": _round(b.climb_m, 1),
                "moving_s": round(b.moving_s, 0),
                "not_moving_s": round(b.not_moving_s, 0),
                "speed_m_s": _round(b.speed_m_s, 3),
                "vertical_m_h": _round(b.vertical_m_h, 0),
            }
            for b in p.bands
        ],
        "parts": []
        if p is None
        else [
            {
                "index": x.index,
                "start_distance_m": round(x.start_distance_m, 1),
                "end_distance_m": round(x.end_distance_m, 1),
                "ascent_m": _round(x.ascent_m, 1),
                "descent_m": _round(x.descent_m, 1),
                "moving_s": round(x.moving_s, 0),
                "not_moving_s": round(x.not_moving_s, 0),
                "din_moving_s": _round(x.din_moving_s, 0),
                "speed_factor": _round(x.speed_factor, 3),
            }
            for x in p.parts
        ],
        "last_to_first": None if p is None else _round(p.last_to_first, 3),
        "last_to_first_beyond_chance": None
        if p is None
        else p.last_to_first_beyond_chance,
        "chance_range": list(LAST_TO_FIRST_CHANCE) if view.params.parts == 3 else None,
        "notes": list(PACING_NOTES),
    }


# --- walks of the same line (Phase 15.3, ADR-034) --------------------------------

SAME_LINE_NOTES = (
    "Each walk is matched to this activity's line every 50 m; its moving and "
    "not-moving time go to the stretch of the line it was on. Time more than "
    "50 m from the line counts as outside the line.",
    "The speed factor of a stretch is the time a standard hiker (DIN 33466) "
    "needs for the stretch in the walk's direction, divided by the walk's "
    "moving time there; unknown where the walk covered less than 80 % of the "
    "stretch. The minutes compare a walk the same way round with this "
    "activity. It shows where a walk took longer, not why.",
    "On generated repeats by the same hiker, a stretch's moving time against "
    "this activity's ranged from about 0.90 to 1.12 times in five stretches "
    "(0.92 to 1.08 in three, 0.85 to 1.16 in ten): a difference in that range "
    "is not distinguishable from chance. Differences outside it are marked.",
)


def _shown_minutes(seconds: float) -> int:
    """Whole minutes as the page and the CLI show a time (half up)."""
    return math.floor(round(seconds, 0) / 60 + 0.5)


def _minutes_apart(
    moving_s: float, reference_s: float, difference_s: float | None
) -> int | None:
    """The difference of the two times as shown, so it adds up on the page."""
    if difference_s is None:
        return None
    return _shown_minutes(moving_s) - _shown_minutes(reference_s)


def same_line_report(view: SameLineView) -> dict[str, Any]:
    """One activity and the walks that follow its line, stretch by stretch.
    Distances along the line and times; no coordinates."""
    r, c, lp = view.record, view.comparison, view.params
    ref_moving = (
        {} if c is None else {x.index: x.moving_s for x in c.walks[0].stretches}
    )
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        "provenance": "calculated",
        "analysis": {
            "algorithm_version": view.analysis.algorithm_version,
            "params_hash": view.analysis.params_hash,
        },
        "elevation_series": elevation_series_report(view.dem),
        "params": {
            "stretches": lp.stretches,
            "max_distance_m": lp.max_distance_m,
            "min_share": lp.min_share,
            "min_coverage": lp.min_coverage,
        },
        "chance_range": None
        if lp.stretches not in STRETCH_CHANCE
        else list(STRETCH_CHANCE[lp.stretches]),
        "unknown_reason": view.unknown_reason,
        "activities_compared": view.activities_compared,
        "stretches": []
        if c is None
        else [
            {
                "index": x.index,
                "start_distance_m": round(x.start_distance_m, 1),
                "end_distance_m": round(x.end_distance_m, 1),
                "ascent_m": _round(x.ascent_m, 1),
                "descent_m": _round(x.descent_m, 1),
            }
            for x in c.stretches
        ],
        "walks": []
        if c is None
        else [
            {
                "track_id": w.track_id,
                "name": view.walks[w.track_id].name,
                "started_at_utc": _iso(view.walks[w.track_id].started_at_utc),
                "reference": w.track_id == r.id,
                "direction": "reversed" if w.reversed else "same",
                "share": round(w.score, 3),
                "moving_time_s": round(w.moving_s, 0),
                "outside_moving_s": round(w.outside_moving_s, 0),
                "outside_not_moving_s": round(w.outside_not_moving_s, 0),
                "start_distance_m": _round(w.start_distance_m, 0),
                "end_distance_m": _round(w.end_distance_m, 0),
                "stretches": [
                    {
                        "index": x.index,
                        "moving_s": round(x.moving_s, 0),
                        "not_moving_s": round(x.not_moving_s, 0),
                        "coverage": round(x.coverage, 3),
                        "din_moving_s": _round(x.din_moving_s, 0),
                        "speed_factor": _round(x.speed_factor, 3),
                        "vs_reference_s": _round(x.vs_reference_s, 0),
                        "vs_reference_min": _minutes_apart(
                            x.moving_s, ref_moving[x.index], x.vs_reference_s
                        ),
                        "beyond_chance": x.beyond_chance,
                    }
                    for x in w.stretches
                ],
            }
            for w in c.walks
        ],
        "left_out": [
            {"track_id": x.track_id, "name": x.name, "reason": x.reason}
            for x in view.left_out
        ],
        "notes": list(SAME_LINE_NOTES),
    }


# --- suggested plan (Phase 13.3) ------------------------------------------------


def plan_suggestions_report(v: PlanSuggestions) -> dict[str, Any]:
    """Plans the activity seems to have followed; shares, no coordinates."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track_id": v.track_id,
        "linked_plan_id": v.linked_plan_id,
        "plans_compared": v.plans_compared,
        "provenance": "calculated",
        "params": {
            "max_distance_m": v.params.max_distance_m,
            "sample_spacing_m": v.params.sample_spacing_m,
            "min_share": v.params.min_share,
        },
        "suggestions": [
            {
                "plan_id": s.plan_id,
                "name": s.name,
                "activity_on_plan": round(s.activity_on_plan, 3),
                "plan_walked": round(s.plan_walked, 3),
                "linked": s.linked,
            }
            for s in v.suggestions
        ],
    }


def activity_suggestions_report(v: ActivitySuggestions) -> dict[str, Any]:
    """Activities that seem to have followed the plan (Phase 15.4); shares,
    no coordinates."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "plan_id": v.plan_id,
        "activities_compared": v.activities_compared,
        "provenance": "calculated",
        "params": {
            "max_distance_m": v.params.max_distance_m,
            "sample_spacing_m": v.params.sample_spacing_m,
            "min_share": v.params.min_share,
        },
        "suggestions": [
            {
                "track_id": s.track_id,
                "name": s.name,
                "started_at_utc": _iso(s.started_at_utc),
                "activity_on_plan": round(s.activity_on_plan, 3),
                "plan_walked": round(s.plan_walked, 3),
                "linked_plan_id": s.linked_plan_id,
                "direction": _DIRECTION[s.same_direction],
            }
            for s in v.suggestions
        ],
    }


# --- data check (Phase 13.5) -------------------------------------------------


def data_check_report(c: DataCheck) -> dict[str, Any]:
    """Tracks with something to check, and activities not noted yet."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "tracks_checked": c.tracks_checked,
        "items": [
            {
                "track_id": i.track_id,
                "name": i.name,
                "kind": str(i.kind),
                "issues": [
                    {
                        "code": x.code,
                        "message": x.message,
                        "to_fix": x.to_fix,
                        "related_track_id": x.related_track_id,
                    }
                    for x in i.issues
                ],
            }
            for i in c.items
        ],
        "unnoted_activity_ids": list(c.unnoted_activity_ids),
    }


# --- local model status (Phase 13.6) --------------------------------------------


def model_status_report(s: OllamaStatus) -> dict[str, Any]:
    return {
        "reachable": s.reachable,
        "version": s.version,
        "model": s.model,
        "model_installed": s.model_installed,
        "model_loaded": s.model_loaded,
        "on_gpu": s.on_gpu,
        "problem": s.problem,
    }


# --- alternatives side by side (Phase 14.3) ----------------------------------------


def alternatives_report(v: Alternatives) -> dict[str, Any]:
    """Two to four tracks side by side; calculated values and estimates,
    never a ranking."""

    def shares(by: dict[str, float], total: float) -> dict[str, float]:
        return {k: round(m / total, 3) for k, m in by.items()} if total > 0 else {}

    return {
        "format_version": REPORT_FORMAT_VERSION,
        "osm_available": v.osm_available,
        "items": [
            {
                "track": stored_track_ref(
                    a.record.id, a.record.source_filename, a.record.planned_track_id
                ),
                "name": a.record.name,
                "kind": str(a.record.kind),
                "provenance": "calculated",
                "distance_m": round(a.distance_m, 1),
                "ascent_m": _round(a.ascent_m, 1),
                "descent_m": _round(a.descent_m, 1),
                "max_elevation_m": _round(a.max_elevation_m, 1),
                "steep_m": round(a.steep_m, 1),
                "climbs": a.climbs,
                "largest_climb_m": _round(a.largest_climb_m, 1),
                "estimates": [
                    {
                        "provenance": "estimated",
                        "source": e.source,
                        "label": e.label,
                        "moving_s": round(e.moving_s),
                        "range_s": [round(e.range_s[0]), round(e.range_s[1])],
                    }
                    for e in a.estimates
                ],
                "paths": None
                if a.paths is None
                else {
                    "provenance": "as mapped",
                    "by_category": shares(a.paths.by_category_m, a.paths.total_m),
                    "by_surface_group": shares(
                        a.paths.by_surface_group_m, a.paths.total_m
                    ),
                },
            }
            for a in v.items
        ],
        "note": ALTERNATIVES_NOTE,
    }


ALTERNATIVES_NOTE = (
    "Side by side, not ranked: steep distance is steeper than 25 % up or "
    "down; estimated moving times exclude breaks; path types are as mapped in "
    "OpenStreetMap. Which route suits the day is your decision."
)


# --- climb performance (Phase 16.3, ADR-040) --------------------------------------

CLIMB_NOTES = (
    "The same climb is found by shape: an uphill climb section of another "
    "activity that runs within 50 m of this one for at least 80 % of both. A "
    "walk that joined the climb partway, or went on climbing beyond it, has a "
    "different climb section and is not listed.",
    "Moving time leaves out stops on the climb; elapsed time includes them. "
    "The rate is the climb's net gain per moving hour. The speed factor is the "
    "time a standard hiker (DIN 33466) needs for the climb, divided by the "
    "moving time: above 1 is faster than the standard.",
    "On generated repeats by the same hiker, the moving time on one climb "
    "ranged from about 0.91 to 1.10 times another walk's: a difference in that "
    "range is not distinguishable from day-to-day pace. Differences outside it "
    "are marked. It shows how long a walk took, not why.",
)


def _climb_attempt(a: ClimbAttempt) -> dict[str, Any]:
    return {
        "climb_index": a.climb_index,
        "share": round(a.score, 3),
        "length_m": round(a.length_m, 0),
        "gain_m": round(a.gain_m, 0),
        "moving_time_s": _round(a.moving_s, 0),
        "elapsed_time_s": _round(a.elapsed_s, 0),
        "ascent_rate_m_h": _round(a.rate_m_h, 0),
        "din_moving_s": _round(a.din_moving_s, 0),
        "speed_factor": _round(a.speed_factor, 3),
    }


def climbs_report(view: ClimbsView) -> dict[str, Any]:
    """Each uphill climb of a track and every walk up the same climb.
    Distances along each track and times; no coordinates."""
    r = view.record
    low, high = CLIMB_CHANCE

    def attempt(a: ClimbAttempt, first: ClimbAttempt) -> dict[str, Any]:
        rec = view.records[a.track_id]
        vs = beyond = None
        if a is not first and a.moving_s is not None and first.moving_s:
            vs = a.moving_s - first.moving_s
            beyond = not low <= a.moving_s / first.moving_s <= high
        return {
            "track_id": a.track_id,
            "name": rec.name,
            "started_at_utc": _iso(rec.started_at_utc),
            "reference": a is first,
            "effort": None if rec.effort is None else str(rec.effort),
            "conditions": [str(c) for c in rec.conditions],
            **_climb_attempt(a),
            "vs_reference_s": _round(vs, 0),
            "beyond_chance": beyond,
        }

    return {
        "format_version": REPORT_FORMAT_VERSION,
        "track": stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        "kind": str(r.kind),
        "provenance": "calculated",
        "analysis": {
            "algorithm_version": view.analysis.algorithm_version,
            "params_hash": view.analysis.params_hash,
        },
        "elevation_series": elevation_series_report(view.dem),
        "params": {
            "min_share": view.params.min_share,
            "max_distance_m": view.params.max_distance_m,
        },
        "chance_range": [low, high],
        "activities_compared": view.activities_compared,
        "climbs": [
            {
                "index": w.index,
                "start_distance_m": round(w.climb.start_distance_m, 1),
                "end_distance_m": round(w.climb.end_distance_m, 1),
                "gain_m": round(w.climb.elevation_change_m, 0),
                "mean_gradient_percent": round(w.climb.mean_gradient_percent, 1),
                "attempts": [attempt(a, w.attempts[0]) for a in w.attempts],
            }
            for w in view.climbs
        ],
        "left_out": [
            {"track_id": x.track_id, "name": x.name, "reason": x.reason}
            for x in view.left_out
        ],
        "notes": list(CLIMB_NOTES),
    }


# --- data export (Phase 17.2) ---------------------------------------------------

# One CSV row per track. Units in the names; empty = unknown, never 0.
DATA_EXPORT_COLUMNS = (
    "track_id",
    "name",
    "kind",
    "kind_inferred_by",
    "activity_type",
    "source_file",
    "source_type",
    "started_at_utc",
    "season",
    "effort",
    "conditions",
    "equipment",
    "planned_track_id",
    "return_way",
    "return_track_id",
    "elevation_series",
    "distance_m",
    "ascent_m",
    "descent_m",
    "min_elevation_m",
    "max_elevation_m",
    "elapsed_time_s",
    "moving_time_s",
    "stopped_time_s",
    "recording_gap_s",
    "speed_factor_din",
    "warning_count",
    "values_missing_reason",
)

TRIP_EXPORT_COLUMNS = (
    "trip_id",
    "trip_name",
    "first_date",
    "day",
    "date",
    "start_time",
    "planned_track_id",
    "activity_track_id",
)

DATA_EXPORT_NOTE = (
    "One row per stored track, values with the elevation series named in "
    "elevation_series. Empty means unknown (never 0); time values of a planned "
    "route are unknown. speed_factor_din is the DIN 33466 moving time at the "
    "standard speeds divided by the recorded moving time: above 1 is faster "
    "than the standard hiker. elapsed_time_s is moving + stopped + "
    "recording_gap_s. values_missing_reason says why a row has no values. "
    "trips.csv has one row per trip day, with track ids. Calculated from the "
    "stored files; no coordinates or places are exported (the original files "
    "are in alpha backup)."
)


def _export_row(t: ExportedTrack) -> dict[str, Any]:
    r = t.record
    row: dict[str, Any] = {
        "track_id": r.id,
        "name": r.name,
        "kind": str(r.kind),
        "kind_inferred_by": str(r.kind_inferred_by),
        "activity_type": r.activity_type,
        "source_file": r.source_filename,
        "source_type": r.gpx_element,
        "started_at_utc": _iso(r.started_at_utc),
        "season": None if r.season is None else str(r.season),
        "effort": None if r.effort is None else str(r.effort),
        "conditions": ";".join(str(c) for c in r.conditions),
        "equipment": ";".join(str(e) for e in r.equipment),
        "planned_track_id": r.planned_track_id,
        "return_way": None if r.return_way is None else str(r.return_way),
        "return_track_id": r.return_track_id,
        "elevation_series": None,
        "speed_factor_din": _round(t.speed_factor, 3),
        "warning_count": None,
        "values_missing_reason": t.note,
    }
    if t.view is not None:
        s = t.view.analysis.summary
        row |= {
            "elevation_series": t.view.analysis.params.elevation,
            "distance_m": _round(s.distance_m, 1),
            "ascent_m": _round(s.ascent_m, 1),
            "descent_m": _round(s.descent_m, 1),
            "min_elevation_m": _round(s.min_elevation_m, 1),
            "max_elevation_m": _round(s.max_elevation_m, 1),
            "elapsed_time_s": _round(s.elapsed_time_s, 0),
            "moving_time_s": _round(s.moving_time_s, 0),
            "stopped_time_s": _round(s.stopped_time_s, 0),
            "recording_gap_s": _round(s.recording_gap_s, 0),
            "warning_count": len(t.view.analysis.warnings),
        }
    return {c: row.get(c) for c in DATA_EXPORT_COLUMNS}


def data_export_csv(export: DataExport) -> str:
    """``tracks.csv``: comma-separated, a dot as decimal mark, one header row."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(DATA_EXPORT_COLUMNS)
    for t in export.tracks:
        row = _export_row(t)
        writer.writerow("" if row[c] is None else row[c] for c in DATA_EXPORT_COLUMNS)
    return buffer.getvalue()


def trips_export_csv(export: DataExport) -> str:
    """``trips.csv``: one row per trip day; days refer to tracks by id."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(TRIP_EXPORT_COLUMNS)
    for trip in export.trips:
        for d in trip.days:
            day = None
            if trip.first_date is not None:
                day = (trip.first_date + timedelta(days=d.position - 1)).isoformat()
            row = (
                trip.id,
                trip.name,
                None if trip.first_date is None else trip.first_date.isoformat(),
                d.position,
                day,
                None if d.start_s is None else format_clock(d.start_s),
                d.planned_track_id,
                d.activity_track_id,
            )
            writer.writerow("" if v is None else v for v in row)
    return buffer.getvalue()


def data_export_manifest(
    export: DataExport, created_at_utc: datetime
) -> dict[str, Any]:
    p = export.params
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "package_version": __version__,
        "algorithm_version": ALGORITHM_VERSION,
        "created_at_utc": _iso(created_at_utc),
        "elevation": p.elevation,
        "params_hash": params_hash(p),
        "tracks": len(export.tracks),
        "trips": len(export.trips),
        "without_values": [
            {"track_id": t.record.id, "note": t.note}
            for t in export.tracks
            if t.view is None
        ],
        "files": {
            "tracks.csv": "one row per track (columns: see columns)",
            "trips.csv": "one row per trip day (columns: see trip_columns)",
            "reports/track_<id>.json": "the stored track report (alpha show "
            "--json); none for a track without values",
        },
        "columns": list(DATA_EXPORT_COLUMNS),
        "trip_columns": list(TRIP_EXPORT_COLUMNS),
        "note": DATA_EXPORT_NOTE,
    }


def data_export_files(export: DataExport, created_at_utc: datetime) -> dict[str, bytes]:
    """The exported files by name. The CSV starts with a byte-order mark so
    spreadsheet programs read it as UTF-8."""
    files = {
        "manifest.json": to_json(data_export_manifest(export, created_at_utc)).encode(
            "utf-8"
        ),
        "tracks.csv": data_export_csv(export).encode("utf-8-sig"),
        "trips.csv": trips_export_csv(export).encode("utf-8-sig"),
    }
    for t in export.tracks:
        if t.view is not None:
            files[f"reports/track_{t.record.id}.json"] = to_json(
                stored_track_report(t.view)
            ).encode("utf-8")
    return files


def data_export_zip(files: dict[str, bytes], folder: str) -> bytes:
    """The files in one ZIP under ``folder/``, with a fixed date on every
    entry, so the same data gives the same bytes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{folder}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[name])
    return buffer.getvalue()


# --- trips (Phase 17.3, ADR-042) ------------------------------------------------------

TRIP_NOTES = (
    "Each day is estimated on its own, with the same assumptions: tiredness "
    "or recovery from earlier days is not in the estimate.",
    "Day n is on the trip's first date plus n - 1 days; without a first date "
    "there are no dates and no daylight.",
    "Totals add up the days that have the value and say how many days they cover.",
    "Estimates are not schedules: daylight, weather, and conditions are yours "
    "to check.",
)


def _track_ref(r: TrackRecord | None) -> dict[str, Any] | None:
    return None if r is None else {"track_id": r.id, "name": r.name}


def _trip_estimate(d: TripDayView) -> dict[str, Any] | None:
    if d.estimate is None:
        return None
    result = d.estimate.result
    i = result.inputs
    durations = {s.label: s.estimated_duration_s for s in result.scenarios}
    end = (
        None
        if d.start_s is None
        else {label: d.start_s + s for label, s in durations.items()}
    )
    personal = d.estimate.personal
    return {
        "provenance": "estimated",
        "distance_m": _round(i.distance_m, 1),
        "ascent_m": _round(i.ascent_m, 1),
        "descent_m": _round(i.descent_m, 1),
        "moving_s": {
            s.label: _round(s.breakdown.moving_s, 0) for s in result.scenarios
        },
        "duration_s": {label: _round(s, 0) for label, s in durations.items()},
        "end_clock_s": None
        if end is None
        else {label: _round(s, 0) for label, s in end.items()},
        "end_light": None
        if end is None or d.daylight is None
        else {label: light_at(d.daylight, s) for label, s in end.items()},
        "elevation_series": elevation_series_report(d.estimate.dem),
        "extrapolation": None
        if personal is None
        else _extrapolation_report(personal.extrapolation),
        "uncertainty_notes": list(result.uncertainty_notes),
    }


def _trip_recorded(d: TripDayView) -> dict[str, Any] | None:
    s = d.recorded
    if s is None or d.activity is None:
        return None
    return {
        "provenance": "observed",
        "started_at_utc": _iso(d.activity.started_at_utc),
        "distance_m": _round(s.distance_m, 1),
        "ascent_m": _round(s.ascent_m, 1),
        "descent_m": _round(s.descent_m, 1),
        "moving_time_s": _round(s.moving_time_s, 0),
        "elapsed_time_s": _round(s.elapsed_time_s, 0),
    }


def _total_report(t: Total, decimals: int) -> dict[str, Any]:
    return {"value": _round(t.value, decimals), "days": t.days}


def _trip_totals(t: TripTotals, days: int) -> dict[str, Any]:
    return {
        "days": days,
        "estimated": {
            "provenance": "estimated",
            "days": t.estimated_days,
            "distance_m": _total_report(t.distance_m, 1),
            "ascent_m": _total_report(t.ascent_m, 1),
            "descent_m": _total_report(t.descent_m, 1),
            "moving_s": {k: _round(v, 0) for k, v in t.moving_s.items()},
            "duration_s": {k: _round(v, 0) for k, v in t.duration_s.items()},
        },
        "recorded": {
            "provenance": "observed",
            "days": t.recorded_days,
            "distance_m": _total_report(t.recorded_distance_m, 1),
            "ascent_m": _total_report(t.recorded_ascent_m, 1),
            "descent_m": _total_report(t.recorded_descent_m, 1),
            "moving_time_s": _total_report(t.recorded_moving_s, 0),
            "elapsed_time_s": _total_report(t.recorded_elapsed_s, 0),
        },
    }


def trip_ref(trip: TripRecord) -> dict[str, Any]:
    return {
        "id": trip.id,
        "name": trip.name,
        "first_date": None if trip.first_date is None else trip.first_date.isoformat(),
        "days": len(trip.days),
        "created_at_utc": _iso(trip.created_at_utc),
    }


def trips_report(trips: Sequence[TripRecord]) -> dict[str, Any]:
    """``alpha trip list --json`` and ``GET /trips``."""
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "trips": [
            {
                **trip_ref(t),
                "day_tracks": [
                    {
                        "position": d.position,
                        "planned_track_id": d.planned_track_id,
                        "activity_track_id": d.activity_track_id,
                    }
                    for d in t.days
                ],
            }
            for t in trips
        ],
    }


def trip_report(view: TripView) -> dict[str, Any]:
    """``alpha trip show ID --json`` and ``GET /trips/{id}``."""
    first = next((d.estimate for d in view.days if d.estimate is not None), None)
    a = None if first is None else first.result.assumptions
    personal = view.personal
    if personal is not None:
        personal = dataclasses.replace(personal, extrapolation=None)  # per day
    days = []
    for d in view.days:
        days.append(
            {
                "position": d.position,
                "date": None if d.date is None else d.date.isoformat(),
                "start_time": None if d.start_s is None else format_clock(d.start_s),
                "start_s": _round(d.start_s, 0),
                "plan": _track_ref(d.plan),
                "estimate": _trip_estimate(d),
                "estimate_problem": d.estimate_problem,
                "daylight": daylight_report(d.daylight),
                "activity": _track_ref(d.activity),
                "recorded": _trip_recorded(d),
                "recorded_problem": d.recorded_problem,
                "follows_plan": d.follows_plan,
                "recorded_minus_estimate_s": _round(d.recorded_minus_estimate_s, 0),
            }
        )
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "trip": trip_ref(view.trip),
        "elevation": view.params.elevation,
        "assumptions": None
        if a is None
        else {
            "source": str(a.source),
            "label": a.label,
            "horizontal_speed_m_h": a.horizontal_speed_m_h,
            "ascent_rate_m_h": a.ascent_rate_m_h,
            "descent_rate_m_h": a.descent_rate_m_h,
        },
        "personal": _personal_report(personal),
        "days": days,
        "totals": _trip_totals(view.totals, len(view.days)),
        "notes": list(TRIP_NOTES),
    }
