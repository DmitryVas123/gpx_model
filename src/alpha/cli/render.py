"""Plain-text rendering for the CLI. Formatting only: no calculations."""

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from alpha.application.alternatives import Alternatives
from alpha.application.archive import ArchiveOutcome
from alpha.application.backup import BackupInfo, BackupOutcome, RestoreOutcome
from alpha.application.baseline import BaselineView
from alpha.application.basemap import BasemapResult, OfflinePlan
from alpha.application.check import DataCheck
from alpha.application.climbs import ClimbsView
from alpha.application.data_export import DataExport
from alpha.application.elevation import ElevationView, EnrichBatch, TilePlan
from alpha.application.export import PlanExport
from alpha.application.pacing import PacingView
from alpha.application.paths import (
    OfflineOsmPlan,
    OsmResult,
    PathComparisonView,
    PathView,
)
from alpha.application.plans import ActivitySuggestions, PlanSuggestions
from alpha.application.progress import ProgressView
from alpha.application.same_line import SameLineView
from alpha.application.scenarios import PlanAgainstActivity, ScenarioView
from alpha.application.tracks import (
    LikelyDuplicate,
    RouteInfo,
    TrackComparison,
    TrackListItem,
)
from alpha.application.trips import Total, TripDayView, TripView
from alpha.application.weather import WeatherView
from alpha.dem import DATASETS
from alpha.domain.analysis import Analysis
from alpha.domain.climb_performance import CLIMB_CHANCE, ClimbAttempt
from alpha.domain.climbs import ClimbSection
from alpha.domain.comparison import MetricDelta
from alpha.domain.daylight import DaylightClock, light_at
from alpha.domain.heights import HeightProfile
from alpha.domain.profile import GRADIENT_BANDS, UNKNOWN_BAND
from alpha.domain.quality import QualityWarning, check_track
from alpha.domain.scenarios import (
    SCENARIO_METHODS,
    DinAssumptions,
    clock_times,
    format_clock,
)
from alpha.domain.track import Inference, Track
from alpha.explain import Explanation
from alpha.gpx.reader import GpxDocument, SourceTrack
from alpha.llm import OllamaStatus
from alpha.modelling import Validation
from alpha.persistence import DemProfileRecord, TrackRecord, TripRecord
from alpha.report import (
    CLOCK_NOTE,
    CONTEXT_NOTE,
    CONTEXT_PARAMS,
    DAYLIGHT_NOTE,
    TRIP_NOTES,
    WEATHER_NOTES,
)

UNKNOWN = "unknown"


# --- value formatting --------------------------------------------------------------


def km(metres: float | None) -> str:
    return UNKNOWN if metres is None else f"{metres / 1000:.2f} km"


def m(metres: float | None) -> str:
    return UNKNOWN if metres is None else f"{metres:.0f} m"


def hm(seconds: float | None) -> str:
    if seconds is None:
        return UNKNOWN
    minutes = round(seconds / 60)
    return f"{minutes // 60}:{minutes % 60:02d} h"


def _signed(value: float | None, fmt: str) -> str:
    if value is None:
        return "-"
    sign = "+" if value >= 0 else "-"
    magnitude = abs(value)
    if fmt == "km":
        return f"{sign}{magnitude / 1000:.2f} km"
    if fmt == "h":
        return f"{sign}{hm(magnitude)}"
    return f"{sign}{magnitude:.0f} m"


def _guess(inferred_by: Inference) -> str:
    return "?" if inferred_by is Inference.HEURISTIC else ""


# --- files and tracks --------------------------------------------------------------


def file_header(file_name: str, data: bytes, doc: GpxDocument, out: TextIO) -> None:
    sha = hashlib.sha256(data).hexdigest()
    print(
        f"File:     {file_name}  ({len(data) / 1024:.0f} KiB, sha256 {sha[:12]})",
        file=out,
    )
    print(
        f"Creator:  {doc.creator or '-'}   GPX {doc.gpx_version or '?'}   "
        f"waypoints: {doc.waypoint_count}",
        file=out,
    )
    warnings(doc.warnings, out, indent="")


def inspected_track(source: SourceTrack, out: TextIO) -> None:
    t = source.track
    print(file=out)
    print(
        f"Track {source.element}[{source.index_in_element}]  "
        f'"{t.name or "(unnamed)"}"  type: {t.activity_type or "-"}',
        file=out,
    )
    print(
        f"  points: {t.point_count}   source segments: {t.source_segment_count}",
        file=out,
    )
    print(
        f"  kind: {t.kind} ({t.kind_inferred_by})   elevation source: "
        f"{t.elevation_source} ({t.elevation_source_inferred_by})",
        file=out,
    )
    print(
        f"  elevation: {t.elevation_coverage:.0%} of points   "
        f"timestamps: {t.time_coverage:.0%} of points",
        file=out,
    )
    warnings(source.read_warnings + check_track(t), out, indent="  ")


def track_title(title: str, track: Track, out: TextIO) -> None:
    print(file=out)
    print(
        f'{title}  "{track.name or "(unnamed)"}"  {track.kind} '
        f"({track.kind_inferred_by}), elevation {track.elevation_source} "
        f"({track.elevation_source_inferred_by})",
        file=out,
    )


def elevation_line(dem: DemProfileRecord | None) -> str:
    if dem is None:
        return "elevation: recorded"
    return (
        f"elevation: DEM {dem.dataset_name} ({dem.resolution_m:g} m {dem.surface} "
        f"model, {dem.vertical_datum}), sampled every {dem.sample_spacing_m:g} m"
    )


def attribution(dems: Sequence[DemProfileRecord | None], out: TextIO) -> None:
    """Print each DEM attribution once; required wherever DEM data is used."""
    for text in dict.fromkeys(d.attribution for d in dems if d is not None):
        print(f"  Attribution: {text}", file=out)


def analysis(
    a: Analysis,
    read_warnings: Sequence[QualityWarning],
    out: TextIO,
    dem: DemProfileRecord | None = None,
) -> None:
    print(
        f"  algorithm {a.algorithm_version}, params {a.params_hash[:12]}; "
        f"{elevation_line(dem)}",
        file=out,
    )
    _summary(a, out)
    _distribution(a, out)
    _climbs(a, out)
    warnings(tuple(read_warnings) + a.warnings, out, indent="  ")
    attribution([dem], out)


def _summary(a: Analysis, out: TextIO) -> None:
    s = a.summary
    p = a.params
    rows = [
        (
            "Distance",
            f"{km(s.distance_m)}   (3D {km(s.distance_3d_m)}; unfiltered "
            f"{km(s.distance_raw_m)}; steps < {p.distance_min_step_m:g} m ignored)",
        ),
        (
            "Ascent / descent",
            f"{m(s.ascent_m)} / {m(s.descent_m)}   "
            f"(hysteresis {p.ascent_threshold_m:g} m)",
        ),
        ("Elevation range", f"{m(s.min_elevation_m)} .. {m(s.max_elevation_m)}"),
        ("Elapsed time", hm(s.elapsed_time_s)),
        (
            "Moving time",
            hm(s.moving_time_s)
            if s.moving_time_s is None
            else f"{hm(s.moving_time_s)}   (speed > {p.moving_min_speed_m_s:g} m/s "
            f"over {p.moving_window_s:g} s)",
        ),
    ]
    if s.moving_time_s is not None:
        rows += [
            (
                "Stopped time",
                f"{hm(s.stopped_time_s)}   ({s.stop_count} stops >= "
                f"{p.stop_min_duration_s:g} s)",
            ),
            ("Recording gaps", hm(s.recording_gap_s)),
            (
                "While stopped",
                f"{km(s.distance_while_stopped_m)}   (included in distance)",
            ),
        ]
    print(file=out)
    for label, value in rows:
        print(f"  {label:<18}{value}", file=out)


def _band_labels() -> list[str]:
    return [label for label, _, _ in GRADIENT_BANDS] + [UNKNOWN_BAND]


def _band_name(label: str) -> str:
    return label if label == UNKNOWN_BAND else f"{label} %"


def _distribution(a: Analysis, out: TextIO) -> None:
    total = sum(a.gradient_distribution.values())
    if total <= 0:
        return
    print(file=out)
    print(f"  Gradient distribution ({a.params.profile_bin_m:g} m bins)", file=out)
    for label in _band_labels():
        metres = a.gradient_distribution[label]
        if label == UNKNOWN_BAND and metres == 0:
            continue
        share = metres / total
        bar = "#" * round(share * 40)
        print(
            f"    {_band_name(label):>11}  {metres / 1000:6.2f} km  "
            f"{share:4.0%}  {bar}",
            file=out,
        )


def _climb_text(c: ClimbSection) -> str:
    sign = "+" if c.direction == "up" else "-"
    return (
        f"{sign}{c.elevation_change_m:.0f} m over {c.length_m / 1000:.2f} km "
        f"from km {c.start_distance_m / 1000:.2f}, "
        f"mean {c.mean_gradient_percent:+.0f} %, "
        f"steepest bin {c.max_bin_gradient_percent:+.0f} %"
    )


def _climbs(a: Analysis, out: TextIO) -> None:
    print(file=out)
    p = a.params
    print(
        f"  Climb sections (>= {p.climb_min_gradient_percent:g} %, "
        f">= {p.climb_min_elevation_change_m:g} m)",
        file=out,
    )
    if not a.climbs:
        print("    none", file=out)
    for c in a.climbs:
        print(f"    {c.direction:<4} {_climb_text(c)}", file=out)


def warnings(items: Sequence[QualityWarning], out: TextIO, indent: str) -> None:
    if not items:
        return
    print(file=out)
    print(f"{indent}Warnings", file=out)
    for w in items:
        print(f"{indent}  {w.code}: {w.message}", file=out)


# --- stored tracks -----------------------------------------------------------------


def record_line(r: TrackRecord) -> str:
    effort = f"  {r.season}" if r.season else ""
    effort += f"  [{r.effort} effort]" if r.effort else ""
    noted = [str(c) for c in r.conditions] + [str(e) for e in r.equipment]
    effort += f"  [{', '.join(noted)}]" if noted else ""
    return (
        f"#{r.id} {r.kind}{_guess(r.kind_inferred_by)}  "
        f'"{r.name or "(unnamed)"}"  from {r.source_filename}{effort}'
    )


def _dem_label(item: TrackListItem) -> str:
    return ",".join(item.dem_datasets) or "-"


def track_list(items: Sequence[TrackListItem], out: TextIO) -> None:
    if not items:
        print("No tracks imported yet. Use: alpha import FILE.gpx", file=out)
        return
    dem_w = max(len(_dem_label(i)) for i in items) + 2
    print(
        f"{'ID':>4}  {'KIND':<10}{'DATE (UTC)':<12}{'DISTANCE':>10}{'ASCENT':>9}"
        f"{'MOVING':>9}  {'DEM':<{dem_w}}NAME",
        file=out,
    )
    guessed = False
    for item in items:
        r, s = item.record, item.summary
        guessed |= r.kind_inferred_by is Inference.HEURISTIC
        date = r.started_at_utc.strftime("%Y-%m-%d") if r.started_at_utc else "-"
        moving = hm(s.moving_time_s) if s.moving_time_s is not None else "-"
        link = f"  (plan #{r.planned_track_id})" if r.planned_track_id else ""
        dem = _dem_label(item)
        print(
            f"{r.id:>4}  {str(r.kind) + _guess(r.kind_inferred_by):<10}{date:<12}"
            f"{km(s.distance_m):>10}{m(s.ascent_m):>9}{moving:>9}  {dem:<{dem_w}}"
            f"{r.name or '(unnamed)'}{link}",
            file=out,
        )
    if guessed:
        print(
            "\n? = kind guessed from the data; confirm with: alpha edit ID --kind ...",
            file=out,
        )


# --- comparison ---------------------------------------------------------------------

_METRIC_LABELS: dict[str, tuple[str, str]] = {
    "distance_m": ("Distance", "km"),
    "distance_3d_m": ("Distance 3D", "km"),
    "ascent_m": ("Ascent", "m"),
    "descent_m": ("Descent", "m"),
    "min_elevation_m": ("Lowest point", "m"),
    "max_elevation_m": ("Highest point", "m"),
    "elapsed_time_s": ("Elapsed time", "h"),
    "moving_time_s": ("Moving time", "h"),
}


def _value(value: float | None, fmt: str) -> str:
    return {"km": km, "m": m, "h": hm}[fmt](value)


def _metric_row(d: MetricDelta) -> str:
    label, fmt = _METRIC_LABELS[d.metric]
    ratio = f"{d.ratio:.2f}" if d.ratio is not None else "-"
    flag = "  *" if d.material else ""
    return (
        f"  {label:<15}{_value(d.a, fmt):>11}{_value(d.b, fmt):>11}"
        f"{_signed(d.delta, fmt):>12}{ratio:>8}{flag}"
    )


def comparison(c: TrackComparison, out: TextIO) -> None:
    r = c.result
    print(f"A = {record_line(c.a)}", file=out)
    print(f"B = {record_line(c.b)}", file=out)
    print(f"algorithm {r.algorithm_version}, params {r.params_hash[:12]}", file=out)
    print(f"A {elevation_line(c.dem_a)}", file=out)
    print(f"B {elevation_line(c.dem_b)}", file=out)
    print(file=out)
    print(f"  {'Metric':<15}{'A':>11}{'B':>11}{'B - A':>12}{'B / A':>8}", file=out)
    for d in r.metrics:
        print(_metric_row(d), file=out)
    print("  * large difference (a display hint, not a verdict)", file=out)

    print(file=out)
    print(f"  {'Gradient band':<15}{'A':>11}{'B':>11}{'B - A':>12}", file=out)
    for band in r.bands:
        if band.band == UNKNOWN_BAND and band.a_m == 0 and band.b_m == 0:
            continue
        flag = "  *" if band.material else ""
        print(
            f"  {_band_name(band.band):<15}{km(band.a_m):>11}{km(band.b_m):>11}"
            f"{_signed(band.delta_m, 'km'):>12}{flag}",
            file=out,
        )

    print(file=out)
    for title, a_climb, b_climb in (
        ("Biggest climb", r.biggest_climb_a, r.biggest_climb_b),
        ("Steepest climb", r.steepest_climb_a, r.steepest_climb_b),
    ):
        print(f"  {title}", file=out)
        print(f"    A  {_climb_text(a_climb) if a_climb else 'none'}", file=out)
        print(f"    B  {_climb_text(b_climb) if b_climb else 'none'}", file=out)

    print(file=out)
    print("  Notes", file=out)
    for note in r.notes:
        print(f"    - {note}", file=out)
    attribution([c.dem_a, c.dem_b], out)


# --- scenarios ----------------------------------------------------------------------


def scenarios(
    v: ScenarioView,
    out: TextIO,
    start_s: float | None = None,
    day_light: DaylightClock | None = None,
) -> None:
    r = v.result
    a = r.assumptions
    spec = SCENARIO_METHODS[r.method]
    print(record_line(v.record), file=out)
    print(
        f"method {r.method} v{r.method_version} ({spec.description}); "
        f"analysis {r.algorithm_version}, params {r.params_hash[:12]}",
        file=out,
    )
    print(elevation_line(v.dem), file=out)
    print("All durations below are ESTIMATES from the stated assumptions.", file=out)

    source = f"{a.source}: {a.label}" if a.label else str(a.source)
    print(file=out)
    print(f"  Assumptions ({source})", file=out)
    print(
        f"    horizontal {a.horizontal_speed_m_h / 1000:.3g} km/h, "
        f"ascent {a.ascent_rate_m_h:.0f} m/h, descent {a.descent_rate_m_h:.0f} m/h, "
        f"breaks {hm(a.break_s)}, delay {hm(a.delay_s)}",
        file=out,
    )
    if v.personal is not None:
        q = v.personal
        print(
            f"    fitted with model '{q.model}' on {q.n_activities} activities, "
            f"{q.n_routes} routes (effort '{q.effort}'); leave-one-route-out "
            f"error median {q.median_abs_error:.0%}",
            file=out,
        )
    print("  Inputs (calculated from the track)", file=out)
    print(
        f"    distance {km(r.inputs.distance_m)}, ascent {m(r.inputs.ascent_m)}, "
        f"descent {m(r.inputs.descent_m)}",
        file=out,
    )

    print(file=out)
    print(
        f"  {'Scenario':<10}{'speed':>7}{'horizontal':>12}{'vertical':>10}"
        f"{'moving':>10}{'breaks+delay':>14}{'total':>10}",
        file=out,
    )
    for s in r.scenarios:
        b = s.breakdown
        print(
            f"  {s.label:<10}{'x' + format(s.speed_multiplier, '.3g'):>7}"
            f"{hm(b.horizontal_s):>12}{hm(b.vertical_s):>10}{hm(b.moving_s):>10}"
            f"{hm(b.break_s + b.delay_s):>14}{hm(s.estimated_duration_s):>10}",
            file=out,
        )

    if v.observed:
        print(file=out)
        print("  Observed (recorded activity times, not estimates)", file=out)
        for o in v.observed:
            print(
                f'    #{o.track_id} "{o.name or "(unnamed)"}" ({o.relation}): '
                f"moving {hm(o.moving_time_s)}, elapsed {hm(o.elapsed_time_s)}",
                file=out,
            )
            if o.implied_speed_multiplier is not None:
                print(
                    f"      on its own distance and ascent, the method matches this "
                    f"moving time at x{o.implied_speed_multiplier:.2f} speed "
                    "(one activity: a reference point, not a personal model)",
                    file=out,
                )

    if r.timeline:
        print(file=out)
        labels = [s.label for s in r.scenarios]
        base = labels.index("baseline") if "baseline" in labels else 0
        print(
            "  Timeline (moving time from the start, estimated): " + " / ".join(labels),
            file=out,
        )
        clocks = None if start_s is None else clock_times(r, start_s)
        for i, p in enumerate(r.timeline):
            ele = "" if p.elevation_m is None else f"{p.elevation_m:>6.0f} m"
            times = " / ".join(hm(m) for m in p.moving_s)
            if clocks is not None:
                times += "   " + " / ".join(format_clock(c) for c in clocks[i])
                if day_light is not None:
                    light = light_at(day_light, clocks[i][base])
                    times += "" if light == "day" else f"  ({_LIGHT[light]})"
            print(
                f"    km {p.distance_m / 1000:>5.1f} {ele}  {p.kind:<10} {times}",
                file=out,
            )
        if start_s is None:
            print(
                "    Breaks are not placed along the route; times are not a schedule.",
                file=out,
            )
        else:
            print(
                f"    Start {format_clock(start_s)}. {CLOCK_NOTE}",
                file=out,
            )
    if day_light is not None:
        daylight_lines(day_light, out)
    if r.heights is not None:
        height_lines(r.heights, out)

    print(file=out)
    print("  Notes", file=out)
    for note in r.uncertainty_notes:
        print(f"    - {note}", file=out)
    attribution([v.dem], out)


def height_lines(h: HeightProfile, out: TextIO) -> None:
    """Phase 15.11: height bands (highest first) and climbing stretches."""
    print(file=out)
    print(
        "  Elevation along the way (estimated moving time, baseline, no breaks):",
        file=out,
    )
    for b in h.bands:
        band = f"{b.from_m:.0f}-{b.to_m:.0f} m"
        print(
            f"    {band:>11}  {b.distance_m / 1000:>5.1f} km  {hm(b.moving_s)}",
            file=out,
        )
    drop = f"{h.params.stretch_drop_m:g}"
    if not h.stretches:
        print(f"    No climb of {h.params.stretch_min_gain_m:g} m or more.", file=out)
    for x in h.stretches:
        ele = (
            ""
            if x.from_elevation_m is None or x.to_elevation_m is None
            else f", {x.from_elevation_m:.0f} to {x.to_elevation_m:.0f} m"
        )
        dips = f" (dips {x.descent_m:.0f} m)" if round(x.descent_m) > 0 else ""
        print(
            f"    climbing km {x.start_distance_m / 1000:.1f}-"
            f"{x.end_distance_m / 1000:.1f}{ele}: +{x.ascent_m:.0f} m{dips}, "
            f"{hm(x.moving_s)}",
            file=out,
        )
    print(
        f"    Climbing stretches: no descent of more than {drop} m in between. "
        "Elevation only, not conditions.",
        file=out,
    )


# --- DEM elevation ------------------------------------------------------------------


def _diff(value: float | None) -> str:
    return UNKNOWN if value is None else f"{value:+.1f} m"


def elevation(v: ElevationView, out: TextIO) -> None:
    p, c = v.profile, v.comparison
    print(record_line(v.record), file=out)
    print(
        f"DEM: {p.dataset_name} ({p.resolution_m:g} m {p.surface} model, heights "
        f"{p.vertical_datum}), sampled every {p.sample_spacing_m:g} m along the track",
        file=out,
    )
    local = _is_local(p.dataset_id)
    if v.reused:
        source = "stored profile (nothing downloaded)"
    elif v.downloaded_tiles:
        source = f"downloaded tiles {', '.join(v.downloaded_tiles)}"
    elif local:
        source = "local tiles (nothing downloaded)"
    else:
        source = "cached tiles (nothing downloaded)"
    print(
        f"Tiles: {_tile_list(p.tiles)}; {source}; "
        f"{'files from' if local else 'retrieved'} "
        f"{p.retrieved_at_utc.date().isoformat()}",
        file=out,
    )
    print(_privacy_note(p.dataset_id), file=out)

    print(file=out)
    print(f"  {'':<22}{'recorded':>12}{'DEM':>12}", file=out)
    print(
        f"  {'Ascent':<22}{m(c.ascent_recorded_m):>12}{m(c.ascent_reference_m):>12}",
        file=out,
    )
    print(
        f"  {'Descent':<22}{m(c.descent_recorded_m):>12}{m(c.descent_reference_m):>12}",
        file=out,
    )
    print(file=out)
    print("  Recorded minus DEM (calculated)", file=out)
    rows = [
        ("median (offset)", _diff(c.median_difference_m)),
        ("mean", _diff(c.mean_difference_m)),
        ("spread (std)", m(c.std_difference_m)),
        ("95 % within", f"+/- {m(c.p95_abs_difference_m)}"),
        (
            "largest",
            f"{m(c.max_abs_difference_m)} at km "
            f"{(c.max_abs_difference_at_m or 0) / 1000:.2f}",
        ),
        (
            "compared points",
            f"{c.compared_points} ({c.reference_coverage:.0%} with DEM)",
        ),
    ]
    for label, value in rows:
        print(f"    {label:<20}{value}", file=out)
    if c.drift is not None:
        d = c.drift
        print(
            f"    {'drift (smoothed)':<20}{_diff(d.start_m)} at start, "
            f"{_diff(d.end_m)} at end, range {m(d.range_m)} "
            f"(min {_diff(d.min_m)} at km {d.min_at_m / 1000:.1f}, "
            f"max {_diff(d.max_m)} at km {d.max_at_m / 1000:.1f})",
            file=out,
        )
    if c.warnings:
        warnings(c.warnings, out, "  ")
        if p.surface == "surface":
            print(
                "    Against a surface model, forest can cause part of this; "
                "a terrain model (e.g. BY_DGM1) is a better reference.",
                file=out,
            )

    _terrain_slope(v, out)

    print(file=out)
    print("  Notes", file=out)
    notes = [
        "Both series are calculated or observed values with their own errors; "
        "neither is ground truth.",
        "Ascent uses the same hysteresis threshold for both series.",
    ]
    if p.surface == "surface":
        notes.append(
            "This DEM is a surface model: in forest or near buildings it can show "
            "treetops or roofs rather than the ground."
        )
    for note in notes:
        print(f"    - {note}", file=out)
    print(f"  Attribution: {p.attribution}", file=out)


def enrich_batch(b: EnrichBatch, out: TextIO) -> None:
    profiles = [v.profile for v in b.enriched]
    if b.enriched:
        print(
            f"  {'ID':>4}{'ASCENT REC.':>13}{'ASCENT DEM':>12}{'MEDIAN DIFF':>13}"
            f"{'DRIFT':>9}  TILES",
            file=out,
        )
    for v in b.enriched:
        c = v.comparison
        tiles = (
            f"downloaded {', '.join(v.downloaded_tiles)}"
            if v.downloaded_tiles
            else "cached"
        )
        drift = "-" if c.drift is None else m(c.drift.range_m)
        flag = " !" if c.warnings else ""
        print(
            f"  {v.record.id:>4}{m(c.ascent_recorded_m):>13}"
            f"{m(c.ascent_reference_m):>12}{_diff(c.median_difference_m):>13}"
            f"{drift + flag:>9}  {tiles}",
            file=out,
        )
    if any(v.comparison.warnings for v in b.enriched):
        print(
            "  ! recorded elevation drifts against the DEM; details: "
            "alpha enrich ID --offline",
            file=out,
        )
    for f in b.failed:
        print(f"  #{f.track_id}: error: {f.message}", file=out)
    print(
        f"Enriched {len(b.enriched)}, failed {len(b.failed)}, "
        f"already stored {len(b.skipped_track_ids)} (use --refresh to sample again).",
        file=out,
    )
    if b.stopped:
        print(
            "Stopped after a failed download; the remaining tracks were not tried.",
            file=out,
        )
    if b.enriched:
        for note in dict.fromkeys(_privacy_note(p.dataset_id) for p in profiles):
            print(note, file=out)
        print("Details: alpha enrich ID --offline", file=out)
        attribution(profiles, out)


def _is_local(dataset_id: str) -> bool:
    dataset = DATASETS.get(dataset_id)
    return dataset is not None and dataset.source == "local"


def _privacy_note(dataset_id: str) -> str:
    if _is_local(dataset_id):
        return "Read from GeoTIFF tiles on this computer; nothing is sent anywhere."
    return (
        "Only fixed 0.25 degree tiles are requested from OpenTopography; the "
        "track itself is never sent."
    )


def _tile_list(tiles: Sequence[str], limit: int = 6) -> str:
    """Local 1 km tiles can be many; show a few and the count."""
    if len(tiles) <= limit:
        return ", ".join(tiles)
    return f"{', '.join(tiles[:limit])}, ... ({len(tiles)} tiles)"


def tile_plan(p: TilePlan, out: TextIO) -> None:
    print(f"{p.dataset.name}: {p.listed} tile(s) in the metalink", file=out)
    if p.for_tracks:
        print(
            f"Selected {len(p.selected)} tile(s) under your stored tracks "
            "(incl. neighbours where a track runs along a tile edge).",
            file=out,
        )
        if p.outside_metalink:
            print(
                f"  {p.outside_metalink} needed 1 km square(s) are not in the "
                "metalink; those track parts will have no terrain data.",
                file=out,
            )
        privacy = "The server learns which 1 km squares your tracks cross."
    else:
        print("Selected all tiles (use --for-tracks for fewer).", file=out)
        privacy = "The server learns only the region you chose for the metalink."
    print(
        f"Already present: {p.already_present}; to download: {p.to_download} "
        f"(sizes are not listed in the metalink) into {p.directory}",
        file=out,
    )
    print(f"From: {', '.join(p.hosts)} (HTTPS). {privacy}", file=out)


def _terrain_slope(v: ElevationView, out: TextIO) -> None:
    print(file=out)
    s = v.slope
    if s is None:
        print(f"  Terrain slope: unknown ({v.slope_note or 'not stored'})", file=out)
        return
    print(
        f"  Terrain slope (calculated over +/- {s.baseline_m:g} m: steepness of "
        "the ground around the track; not the track gradient or a hazard rating)",
        file=out,
    )
    total = sum(b.distance_m for b in s.bands) + s.unknown_m
    for b in s.bands:
        share = b.distance_m / total if total > 0 else 0.0
        print(
            f"    {b.label + ' deg':<12}{km(b.distance_m):>10}{share:>6.0%}", file=out
        )
    if s.unknown_m > 0:
        print(f"    {'unknown':<12}{km(s.unknown_m):>10}", file=out)
    if s.median_deg is not None and s.max_at_m is not None:
        print(
            f"    median {s.median_deg:.0f} deg, 90 % below {s.p90_deg:.0f} deg, "
            f"steepest {s.max_deg:.0f} deg at km {s.max_at_m / 1000:.2f}",
            file=out,
        )


# --- personal baseline (Phase 7) -----------------------------------------------------


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:+.0f} %"


def baseline(v: BaselineView, out: TextIO) -> None:
    f, s = v.fit, v.split
    ref = f.reference
    print(
        f"Personal speeds on DIN 33466 (reference: {ref.label}, "
        f"{ref.horizontal_speed_m_h / 1000:g} km/h, {ref.ascent_rate_m_h:g} m/h up, "
        f"{ref.descent_rate_m_h:g} m/h down)",
        file=out,
    )
    print(f"Elevation: {v.params.elevation}", file=out)
    print(file=out)
    split_by_track = {r.sample.track_id: r for r in s.samples}
    if f.samples:
        print(
            f"  {'ID':>4}  {'DATE':<11}{'DIST':>9}{'ASCENT':>8}{'MOVING':>9}"
            f"{'DIN STD':>9}{'V/H':>6}{'x OBS.':>8}{'LOO 1':>8}{'LOO 2':>8}  NAME",
            file=out,
        )
    for r in f.samples:
        x = r.sample
        sp = split_by_track[x.track_id]
        date = x.started_at_utc.strftime("%Y-%m-%d") if x.started_at_utc else "-"
        print(
            f"  {x.track_id:>4}  {date:<11}{km(x.distance_m):>9}{m(x.ascent_m):>8}"
            f"{hm(x.moving_time_s):>9}{hm(r.reference_moving_s):>9}"
            f"{sp.reference_vertical_s / sp.reference_horizontal_s:>6.2f}"
            f"{r.implied_multiplier:>8.2f}{_pct(r.error_ratio):>8}"
            f"{_pct(sp.error_ratio):>8}  {x.name or '(unnamed)'}",
            file=out,
        )
    for e in v.excluded:
        print(f"  #{e.track_id} not used: {e.reason}", file=out)
    print(file=out)
    for t in v.trends:
        verdict = (
            "trends with it: DIN may not describe how you"
            + (" climb" if t.against == "steepness" else " pace long hikes")
            if t.flagged
            else "no clear trend"
        )
        print(
            f"  Your factor against route {t.against}: Spearman rho "
            f"{t.spearman_rho:+.2f} on {t.n_routes} routes (flagged above "
            f"{t.threshold:.2f}): {verdict}.",
            file=out,
        )
    if v.trends:
        print(file=out)
    print(
        "  V/H = vertical / horizontal time at the reference speeds; x OBS. = DIN "
        "standard moving time / your moving time (observed).",
        file=out,
    )
    print(
        "  LOO 1 / LOO 2 = error of the predicted moving time with that route left "
        "out: model 1 (one multiplier) / model 2 (flat and vertical).",
        file=out,
    )

    print(file=out)
    print("Model 1: one speed multiplier", file=out)
    if f.multiplier is None:
        print(
            f"  Not enough data: {f.n_groups} of {f.min_groups} distinct routes "
            f"({f.n_activities} activities). Nothing is fitted yet.",
            file=out,
        )
    else:
        assert f.average_interval and f.single_interval and f.validation
        assert f.assumptions
        lo, hi = f.average_interval
        slo, shi = f.single_interval
        print(
            f"  Fitted ({f.n_activities} activities, {f.n_groups} routes): "
            f"x{f.multiplier:.2f}; average x{lo:.2f}..x{hi:.2f}, one new hike "
            f"x{slo:.2f}..x{shi:.2f} (95 %)",
            file=out,
        )
        print(f"  = {_speeds(f.assumptions)} (source: fitted)", file=out)
        print(f"  {_validation(f.validation)}", file=out)

    print(file=out)
    print("Model 2: flat and vertical factors", file=out)
    if s.horizontal_factor is None:
        print(
            f"  {str(s.status).capitalize()}: {s.reason}. Nothing is fitted yet.",
            file=out,
        )
    else:
        assert s.horizontal_interval and s.vertical_interval and s.validation
        assert s.vertical_factor is not None and s.assumptions
        hlo, hhi = s.horizontal_interval
        vlo, vhi = s.vertical_interval
        print(
            f"  Fitted ({s.n_activities} activities, {s.n_groups} routes): "
            f"flat x{s.horizontal_factor:.2f} ({hlo:.2f}..{hhi:.2f}), "
            f"vertical x{s.vertical_factor:.2f} ({vlo:.2f}..{vhi:.2f}) (95 %)",
            file=out,
        )
        print(f"  = {_speeds(s.assumptions)} (source: fitted)", file=out)
        print(f"  {_validation(s.validation)}", file=out)
    if s.ratio_range is not None:
        print(
            f"  Route mix: V/H varies by x{s.ratio_range:.2f} across routes "
            f"(needs x{s.min_ratio_range:g} to separate flat from vertical).",
            file=out,
        )
    _effort(v, out)
    if f.validation and s.validation:
        better = (
            "model 2"
            if s.validation.median_abs_error < f.validation.median_abs_error
            else "model 1"
        )
        print(file=out)
        print(
            f"Comparison on the same activities: median error model 1 "
            f"{f.validation.median_abs_error:.0%}, model 2 "
            f"{s.validation.median_abs_error:.0%}; {better} predicts better.",
            file=out,
        )
    _context(v, out)


def _context(v: BaselineView, out: TextIO) -> None:
    """Context factors from the user's notes (ADR-030)."""
    c = v.context
    if c is None or not c.factors:
        return
    p = CONTEXT_PARAMS
    print(file=out)
    print(
        "Context factors (your notes; pace with / without, other notes equal)",
        file=out,
    )
    for x in c.factors:
        label = x.note.split(":", 1)[-1].replace("_", " ")
        counts = f"{_plural(x.n_with, 'activity', 'activities')} on " + _plural(
            x.n_with_routes, "route", "routes"
        )
        if x.factor is not None and x.interval is not None:
            lo, hi = x.interval
            print(
                f"  {label:<14}x{x.factor:.2f} ({lo:.2f}..{hi:.2f}, 95 %); {counts}",
                file=out,
            )
        elif x.overlaps_with:
            others = ", ".join(
                o.split(":", 1)[-1].replace("_", " ") for o in x.overlaps_with
            )
            print(
                f"  {label:<14}not identifiable: nearly always together with "
                f"{others}; {counts}",
                file=out,
            )
        else:
            print(
                f"  {label:<14}not enough data: {counts} (needs {p.min_with} "
                f"activities on {p.min_with_routes} routes, and "
                f"{p.min_without_routes} routes without it)",
                file=out,
            )
    if c.validation is not None:
        print(
            f"  Leave-one-route-out median error {c.validation.median_abs_error:.0%} "
            f"with the factors, {c.validation.median_abs_error_without:.0%} without.",
            file=out,
        )
    print(f"  {CONTEXT_NOTE}", file=out)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _speeds(a: DinAssumptions) -> str:
    return (
        f"{a.horizontal_speed_m_h / 1000:.1f} km/h, {a.ascent_rate_m_h:.0f} m/h up, "
        f"{a.descent_rate_m_h:.0f} m/h down"
    )


def _validation(v: Validation) -> str:
    return (
        f"Leave-one-route-out error of the moving time: median "
        f"{v.median_abs_error:.0%}, max {v.max_abs_error:.0%} ({v.folds} folds)"
    )


def _effort(v: BaselineView, out: TextIO) -> None:
    if not v.effort_groups:
        return
    print(file=out)
    print(
        f"Effort (your annotation; models fitted on '{v.baseline_params.effort}')",
        file=out,
    )
    for g in v.effort_groups:
        print(
            f"  {g.effort or 'not stated'!s:<12}{g.n_activities:>3} activities, "
            f"observed x{g.mean_implied_multiplier:.2f} vs DIN standard",
            file=out,
        )
    print(
        "  Observed averages only: the efforts may also differ in terrain.",
        file=out,
    )
    for p in v.outside_effort:
        x = p.sample
        parts = []
        if p.vs_multiplier is not None:
            parts.append(f"model 1 {_pct(p.vs_multiplier - 1)}")
        if p.vs_split is not None:
            parts.append(f"model 2 {_pct(p.vs_split - 1)}")
        compared = (
            "faster(+)/slower(-) than predicted: " + ", ".join(parts)
            if parts
            else "no fitted model to compare with yet"
        )
        print(
            f"  #{x.track_id} {x.name or '(unnamed)'} [{x.effort or 'not stated'}]: "
            f"{compared}",
            file=out,
        )


# --- explanations (Phase 8) ----------------------------------------------------------


def explanation(e: Explanation, notes: Sequence[str], out: TextIO) -> None:
    import textwrap

    for s in e.statements:
        print(textwrap.fill(s.text, width=88), file=out)
        print(file=out)
    if e.source == "model":
        print(
            f"(Worded by the local model {e.model}; every number was checked "
            "against ALPHA's report.)",
            file=out,
        )
    else:
        print("(Explained by ALPHA's templates.)", file=out)
    for reason in e.fallback_reasons:
        print(f"  The model's text was not used: {reason}", file=out)
    for note in notes:
        print(f"  Note: {note}", file=out)
    print(textwrap.fill(e.boundary, width=88), file=out)


def map_plan(p: OfflinePlan, out: TextIO) -> None:
    print("Offline map (OpenStreetMap data, Protomaps basemap; ODbL)", file=out)
    print(
        f"  {p.track_count} track(s) in all profiles, {p.margin_m / 1000:g} km "
        f"around each: {len(p.boxes)} area(s) after joining overlaps",
        file=out,
    )
    print(f"  zoom 0-{p.max_zoom}: at most {p.tile_count} tiles", file=out)
    print(
        "  What the server learns: which map tiles are read, i.e. areas of "
        "about 10 x 7 km around your tracks. Never the tracks themselves.",
        file=out,
    )


def map_download(p: BasemapResult, max_mb: float, out: TextIO) -> None:
    e = p.extract
    print(
        f"Build {p.build} (basemap {p.version}): {len(e.tiles)} tiles, "
        f"{e.tile_bytes / 1e6:.1f} MB in {e.requests} request(s) "
        f"(index read: {e.directory_bytes / 1e6:.1f} MB; limit {max_mb:g} MB)",
        file=out,
    )


def osm_plan(p: OfflineOsmPlan, out: TextIO) -> None:
    print("OpenStreetMap path data (Geofabrik regional files; ODbL)", file=out)
    print(
        f"  {p.track_count} track(s) in all profiles: {len(p.boxes)} area(s) "
        "after joining overlaps",
        file=out,
    )
    print(
        "  With --yes: reads Geofabrik's region list, picks the smallest regions "
        "covering the areas, and downloads them whole. Geofabrik learns which "
        "regions, never the tracks.",
        file=out,
    )


def osm_download(r: OsmResult, max_mb: float, out: TextIO) -> None:
    for region, size in zip(r.regions, r.sizes, strict=True):
        print(f"  {region.id:<24} {size / 1e6:8.1f} MB  ({region.name})", file=out)
    print(f"  total {sum(r.sizes) / 1e6:.1f} MB (limit {max_mb:g} MB)", file=out)


def _metres_line(label: str, d: dict[str, float], total: float) -> str:
    parts = (
        [f"{k} {v / 1000:.2f} km ({v / total:.0%})" for k, v in d.items()]
        if total
        else []
    )
    return f"  {label:<10}" + (", ".join(parts) if parts else "-")


def paths(v: PathView, out: TextIO) -> None:
    t = v.total
    regions = ", ".join(r["id"] for r in v.source.get("regions", []))
    print(
        f"Path type and surface as mapped in OpenStreetMap ({regions}; "
        f"match within {v.params.max_distance_m:g} m)",
        file=out,
    )
    print(
        f"  matched {t.matched_m / 1000:.2f} km, "
        f"unmatched {t.unmatched_m / 1000:.2f} km, "
        f"not covered {t.not_covered_m / 1000:.2f} km of {t.total_m / 1000:.2f} km",
        file=out,
    )
    print(_metres_line("type", t.by_category_m, t.matched_m), file=out)
    print(_metres_line("surface", t.by_surface_group_m, t.matched_m), file=out)
    if v.sections:
        print("  Climb sections:", file=out)
    for c, s in v.sections:
        top = next(iter(s.by_category_m), "-")
        group = next(iter(s.by_surface_group_m), "-")
        print(
            f"    {c.direction:<4} km {c.start_distance_m / 1000:5.2f}-"
            f"{c.end_distance_m / 1000:5.2f}: mostly {top}, {group}; "
            f"unmatched {s.unmatched_m / 1000:.2f} km",
            file=out,
        )
    print(
        "  As mapped by OpenStreetMap contributors. Not a difficulty or safety rating.",
        file=out,
    )


def path_comparison(v: PathComparisonView, out: TextIO) -> None:
    a, b = v.comparison.a, v.comparison.b
    print(
        f"Path type and surface as mapped in OpenStreetMap: B #{v.b.record.id} "
        f"against A #{v.a.record.id} (match within {v.a.params.max_distance_m:g} m)",
        file=out,
    )

    def share(m: float, total: float) -> str:
        return f"{m / total:4.0%}" if total else "   -"

    for label, s in (("A", a), ("B", b)):
        print(
            f"  {label}: matched {s.matched_m / 1000:.2f} km, unmatched "
            f"{s.unmatched_m / 1000:.2f} km, not covered "
            f"{s.not_covered_m / 1000:.2f} km of {s.total_m / 1000:.2f} km",
            file=out,
        )
    for title, rows in (
        ("type", v.comparison.by_category),
        ("surface", v.comparison.by_surface_group),
    ):
        print(f"  {title:<10}{'A':>15}{'B':>15}{'B - A':>11}", file=out)
        for r in rows:
            print(
                f"    {r.key:<8}{r.a_m / 1000:7.2f} km {share(r.a_m, a.total_m)}"
                f"{r.b_m / 1000:7.2f} km {share(r.b_m, b.total_m)}"
                f"{r.delta_m / 1000:+8.2f} km",
                file=out,
            )
    print(
        "  Shares are of each track's length. As mapped by OpenStreetMap "
        "contributors. Not a difficulty or safety rating.",
        file=out,
    )


_BEST_LABELS = {
    "longest": "longest",
    "most_ascent": "most ascent",
    "highest": "highest point",
    "longest_moving": "longest moving time",
    "fastest_climb": "fastest climb",
}


def progress(v: ProgressView, out: TextIO) -> None:
    f = v.baseline.fit
    print(f"Progress: {len(v.points)} activities (observed values)", file=out)
    if f.multiplier is not None and f.single_interval is not None:
        lo, hi = f.single_interval
        print(
            f"  Fitted band ({v.baseline.baseline_params.effort} efforts, "
            f"{f.n_groups} routes): x{f.multiplier:.2f}, one hike x{lo:.2f}..x{hi:.2f}",
            file=out,
        )
    else:
        print(
            f"  No fitted band: {f.n_groups} of {f.min_groups} routes with effort "
            f"'{v.baseline.baseline_params.effort}'.",
            file=out,
        )
    print("  Speed factor vs DIN 33466 standard, by date:", file=out)
    for a in v.points:
        day = a.started_at_utc.strftime("%Y-%m-%d") if a.started_at_utc else "undated"
        factor = "-" if a.speed_factor is None else f"x{a.speed_factor:.2f}"
        effort = str(a.effort) if a.effort else "not stated"
        mark = "  (in fit)" if a.in_fit else ""
        print(f"    {day}  #{a.track_id:<4} {factor:>6}  {effort:<10}{mark}", file=out)
    if v.months:
        print("  Months (UTC):", file=out)
    for m in v.months:
        ascent = "-" if m.ascent_m is None else f"{m.ascent_m:.0f} m"
        moving = "-" if m.moving_time_s is None else hm(m.moving_time_s)
        print(
            f"    {m.period}  {m.activities} act.  {m.distance_m / 1000:7.2f} km  "
            f"{ascent:>8}  {moving:>8}",
            file=out,
        )
    if v.bests:
        print("  Personal bests:", file=out)
    for b in v.bests:
        value = {
            "m": f"{b.value / 1000:.2f} km"
            if b.key == "longest"
            else f"{b.value:.0f} m",
            "s": hm(b.value),
            "m/h": f"{b.value:.0f} m/h",
        }[b.unit]
        print(
            f"    {_BEST_LABELS[b.key]:<20} {value:>10}  #{b.point.track_id}", file=out
        )
    print(f"  Repeated routes: {len(v.repeated)}", file=out)
    for r in v.repeated:
        times = ", ".join(
            f"#{a.track_id} "
            + ("-" if a.moving_time_s is None else hm(a.moving_time_s))
            for a in r.activities
        )
        print(f"    route #{r.route}: {times}", file=out)
    print(
        f"  Same line, by shape: {len(v.same_line)} "
        f"(each follows the other by at least "
        f"{v.route_group_params.min_share:.0%})",
        file=out,
    )
    moving_s = {a.track_id: a.moving_time_s for a in v.points}
    way = {True: "", False: " (reversed)", None: " (direction unclear)"}
    for g in v.same_line:
        parts = []
        for member in g.members:
            t = moving_s[member.track_id]
            parts.append(
                f"#{member.track_id} {'-' if t is None else hm(t)}"
                f"{way[member.same_direction]}"
            )
        print(f"    {', '.join(parts)}", file=out)
    print(f"  Climbs walked more than once, by shape: {len(v.climbs)}", file=out)
    for rc in v.climbs:
        print(
            "    " + ", ".join(f"#{a.track_id} {_climb_times(a)}" for a in rc.attempts),
            file=out,
        )
    for x in v.left_out:
        print(f"  #{x.track_id} not included: {x.reason}", file=out)
    print(
        "  Points only: ALPHA does not claim a trend over time. "
        "Fastest climb includes stops on the climb.",
        file=out,
    )


def weather(view: WeatherView, *, asked: bool, out: TextIO) -> None:
    """Stored weather of an activity, or what a lookup would send."""
    q, s, w = view.request, view.summary, view.stored
    print(record_line(view.record), file=out)
    if w is None or s is None:
        days = (
            q.first_date.isoformat()
            if q.first_date == q.last_date
            else f"{q.first_date.isoformat()} to {q.last_date.isoformat()}"
        )
        print(
            f"No weather stored. A lookup sends a location snapped to a "
            f"{q.grid_deg:g} degree grid (about 11 km) and the UTC date(s) {days} "
            "to archive-api.open-meteo.com; never the track.",
            file=out,
        )
        if not asked:
            print("Nothing contacted yet. Repeat with --yes.", file=out)
        return

    def value(v: float | None, unit: str, digits: int = 1) -> str:
        return "unknown" if v is None else f"{v:.{digits}f} {unit}"

    print(
        f"Weather during the activity ({s.hours} hours, estimated, grid cell "
        f"about 11 km):",
        file=out,
    )
    print(
        f"  temperature   {value(s.temperature_min_c, 'C')} to "
        f"{value(s.temperature_max_c, 'C')} (mean {value(s.temperature_mean_c, 'C')})",
        file=out,
    )
    wet = "" if s.wet_hours is None else f" ({s.wet_hours} hours with >= 0.1 mm)"
    print(f"  precipitation {value(s.precipitation_mm, 'mm')}{wet}", file=out)
    print(f"  snowfall      {value(s.snowfall_cm, 'cm')}", file=out)
    print(
        f"  wind          up to {value(s.wind_max_m_s, 'm/s')}, gusts up to "
        f"{value(s.gusts_max_m_s, 'm/s')}",
        file=out,
    )
    if w.cell_elevation_m is not None:
        print(f"  grid cell elevation {w.cell_elevation_m:.0f} m", file=out)
    print(f"  {w.attribution}", file=out)
    for note in WEATHER_NOTES:
        print(f"  {note}", file=out)


# --- backups ------------------------------------------------------------------------


def _size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} kB"


def _contents(b: BackupInfo) -> str:
    c = b.contents
    if c is None:
        return "unreadable"
    tracks = "?" if c.tracks is None else str(c.tracks)
    return f"schema {c.schema_version}, {tracks} tracks"


def backup_created(o: BackupOutcome, out: TextIO) -> None:
    b = o.backup
    print(
        f"Backed up to backups/{b.name} ({_contents(b)}, {_size(b.size_bytes)})",
        file=out,
    )
    print(
        f"Original GPX and FIT files: {o.files_total}, {o.files_copied} new in "
        "backups/files/",
        file=out,
    )


def backup_list(backups: Sequence[BackupInfo], out: TextIO) -> None:
    if not backups:
        print("No backups yet. Make one with: alpha backup", file=out)
        return
    width = max(len(b.name) for b in backups) + 2
    print(
        f"  {'NAME':<{width}}{'CREATED (UTC)':<18}{'CONTENTS':<24}{'SIZE':>9}", file=out
    )
    for b in backups:
        print(
            f"  {b.name:<{width}}{b.created_utc:%Y-%m-%d %H:%M}  "
            f"{_contents(b):<24}{_size(b.size_bytes):>9}",
            file=out,
        )
    print("Restore with: alpha backup --restore NAME --yes", file=out)


def restore_plan(name: str, backups: Sequence[BackupInfo], out: TextIO) -> None:
    match = next((b for b in backups if b.name == name), None)
    if match is None:
        print(f"No backup {name}. See: alpha backup --list", file=out)
        return
    print(f"Would restore backups/{match.name} ({_contents(match)}).", file=out)
    print(
        "The current database is backed up first (before-restore); original GPX "
        "files it refers to are put back from backups/files/.",
        file=out,
    )
    print("Stop alpha serve first. Nothing changed yet. Repeat with --yes.", file=out)


def restored(o: RestoreOutcome, out: TextIO) -> None:
    print(f"Restored backups/{o.restored.name} ({_contents(o.restored)}).", file=out)
    print(f"The database before the restore: backups/{o.safety.backup.name}", file=out)
    if o.files_restored:
        print(f"Original GPX files put back: {o.files_restored}", file=out)
    for relative in o.files_missing:
        print(
            f"  warning: {relative} is in neither files/ nor backups/files/", file=out
        )
    print("Restart alpha serve if it is running.", file=out)


def import_summary(
    files: int,
    new: int,
    known: int,
    failed: int,
    duplicates: Sequence[LikelyDuplicate],
    out: TextIO,
) -> None:
    if files > 1:
        print(
            f"{files} files: {new} new, {known} already stored, {failed} failed",
            file=out,
        )
    for d in duplicates:
        print(
            f"  likely duplicate: #{d.track_id} starts "
            f"{d.start_difference_s / 60:.0f} min from #{d.of_track_id} and its "
            f"length differs by {d.length_difference:.1%}. Keep both, or remove "
            f"one with: alpha delete {d.track_id}",
            file=out,
        )


def archive_summary(name: str, o: ArchiveOutcome, out: TextIO) -> None:
    """One archive: new tracks listed, the rest counted."""
    for member, result in o.imported:
        if result.created:
            for record in result.tracks:
                print(f"  {member}: {record_line(record)}", file=out)
    print(
        f"{name}: {len(o.imported) + len(o.failed)} GPX and FIT files: {o.new} new, "
        f"{o.known} already stored, {len(o.failed)} failed",
        file=out,
    )
    for member, reason in o.failed:
        print(f"  failed: {member}: {reason}", file=out)
    duplicates = [d for _, r in o.imported for d in r.likely_duplicates]
    import_summary(0, 0, 0, 0, duplicates, out)
    if o.unsupported:
        kinds = ", ".join(f"{n} {k.upper()}" for k, n in sorted(o.unsupported.items()))
        print(
            f"  not read: {kinds} files (ALPHA reads GPX and FIT only; export these "
            "activities as GPX, e.g. from the activity's page)",
            file=out,
        )


def pacing(v: PacingView, out: TextIO) -> None:
    """Pace by gradient band and along the way (ADR-033)."""
    print(record_line(v.record), file=out)
    p = v.pacing
    if p is None:
        print(f"  Pacing unknown: {v.unknown_reason}.", file=out)
        return
    series = "recorded" if v.dem is None else f"DEM {v.dem.dataset_id}"
    print(
        f"  Pacing (calculated; elevation: {series}); moving {hm(p.moving_s)}",
        file=out,
    )
    print(
        "  By gradient (%):   distance    moving  not moving     speed  vertical",
        file=out,
    )
    for b in p.bands:
        if b.distance_m <= 0:
            continue
        speed = "-" if b.speed_m_s is None else f"{b.speed_m_s * 3.6:.1f} km/h"
        vertical = "-" if b.vertical_m_h is None else f"{b.vertical_m_h:.0f} m/h"
        print(
            f"    {b.band:<12} {b.distance_m / 1000:8.2f} km  {hm(b.moving_s):>8}"
            f"  {hm(b.not_moving_s):>10}  {speed:>8}  {vertical:>8}",
            file=out,
        )
    print(f"  Along the way ({len(p.parts)} parts of distance):", file=out)
    for x in p.parts:
        updown = (
            "-"
            if x.ascent_m is None or x.descent_m is None
            else f"+{x.ascent_m:.0f} m / -{x.descent_m:.0f} m"
        )
        factor = "-" if x.speed_factor is None else f"x{x.speed_factor:.2f}"
        print(
            f"    {x.index + 1}  {x.start_distance_m / 1000:5.1f}-"
            f"{x.end_distance_m / 1000:.1f} km  {updown:>17}  moving "
            f"{hm(x.moving_s)}, not moving {hm(x.not_moving_s)}, DIN standard "
            f"{hm(x.din_moving_s)}  {factor}",
            file=out,
        )
    ratio = p.last_to_first
    if ratio is not None:
        print(
            f"  Last part against the first, for its terrain: x{ratio:.2f} "
            "(descriptive: it does not say why).",
            file=out,
        )
        beyond = p.last_to_first_beyond_chance
        if beyond is not None:
            print(
                "  "
                + (
                    "Outside the range chance alone gives (0.82-1.07)."
                    if beyond
                    else "Within the range chance alone gives (0.82-1.07): "
                    "no difference ALPHA can tell apart from chance."
                ),
                file=out,
            )
    print(
        "  Speed factor: DIN 33466 standard moving time / recorded moving time; "
        "above 1 is faster than the standard hiker.",
        file=out,
    )


def _climb(metres: float, sign: str) -> str:
    """Whole metres with a sign, never "-0"."""
    m = round(metres)
    return f"{sign}{m}" if m else "0"


def same_line(v: SameLineView, out: TextIO) -> None:
    """An activity and the walks of its line, stretch by stretch (ADR-034)."""
    print(record_line(v.record), file=out)
    c, lp = v.comparison, v.params
    if c is None or len(c.walks) < 2:
        print(
            f"  No comparison: {v.unknown_reason} (checked "
            f"{v.activities_compared} other activities; both ways at least "
            f"{lp.min_share:.0%} within {lp.max_distance_m:g} m).",
            file=out,
        )
    if c is not None and len(c.walks) >= 2:
        series = "recorded" if v.dem is None else f"DEM {v.dem.dataset_id}"
        print(
            f"  Walks of this line (calculated; elevation: {series}), "
            f"{len(c.stretches)} stretches:",
            file=out,
        )
        for st in c.stretches:
            updown = (
                "-"
                if st.ascent_m is None or st.descent_m is None
                else f"{_climb(st.ascent_m, '+')} / {_climb(st.descent_m, '-')} m"
            )
            print(
                f"    {st.index + 1}  {st.start_distance_m / 1000:5.1f}-"
                f"{st.end_distance_m / 1000:.1f} km  {updown}",
                file=out,
            )
        ref_moving = {x.index: x.moving_s for x in c.walks[0].stretches}
        for w in c.walks:
            r = v.walks[w.track_id]
            date = (
                "undated"
                if r.started_at_utc is None
                else f"{r.started_at_utc:%Y-%m-%d}"
            )
            role = (
                "this activity"
                if w.track_id == v.record.id
                else f"{'other way round' if w.reversed else 'same way'}, "
                f"{w.score:.0%} shared"
            )
            print(
                f"  #{w.track_id} {r.name or '(no name)'} ({date}; {role}): "
                f"moving {hm(w.moving_s)}, outside the line {hm(w.outside_moving_s)}",
                file=out,
            )
            for x in w.stretches:
                factor = "-" if x.speed_factor is None else f"x{x.speed_factor:.2f}"
                vs = ""
                if x.vs_reference_s is not None:
                    # From the times as shown (hm), so the difference adds up.
                    ref = ref_moving[x.index]
                    minutes = round(x.moving_s / 60) - round(ref / 60)
                    vs = (
                        "  same time as this activity"
                        if minutes == 0
                        else f"  {abs(minutes)} min "
                        f"{'slower' if minutes > 0 else 'faster'} than this activity"
                    )
                    if x.beyond_chance:
                        vs += " (beyond chance)"
                print(
                    f"    {x.index + 1}  moving {hm(x.moving_s):>6}, not moving "
                    f"{hm(x.not_moving_s):>6}, covered {x.coverage:4.0%}  {factor}{vs}",
                    file=out,
                )
        print(
            "  Speed factor: DIN 33466 standard moving time for the stretch in the "
            "walk's direction / its moving time; unknown below "
            f"{lp.min_coverage:.0%} covered. It shows where, not why.",
            file=out,
        )
    for lo in v.left_out:
        print(f"  left out: #{lo.track_id} {lo.name or ''}: {lo.reason}", file=out)


def plan_suggestions(v: PlanSuggestions, out: TextIO) -> None:
    p = v.params
    if not v.suggestions:
        print(
            f"No stored plan follows activity #{v.track_id} (compared "
            f"{v.plans_compared} planned routes; both ways at least "
            f"{p.min_share:.0%} within {p.max_distance_m:g} m).",
            file=out,
        )
        return
    print(f"Activity #{v.track_id} seems to have followed:", file=out)
    for s in v.suggestions:
        note = "  (already linked)" if s.linked else ""
        print(
            f"  plan #{s.plan_id} {s.name or '(unnamed)'}: {s.activity_on_plan:.0%} "
            f"of the activity on it, {s.plan_walked:.0%} of the plan walked{note}",
            file=out,
        )
    best = v.suggestions[0]
    if not best.linked:
        print(
            f"Link it with: alpha edit {v.track_id} --planned-track {best.plan_id}",
            file=out,
        )


def activity_suggestions(v: ActivitySuggestions, out: TextIO) -> None:
    p = v.params
    if not v.suggestions:
        print(
            f"No stored activity follows plan #{v.plan_id} (compared "
            f"{v.activities_compared} activities; both ways at least "
            f"{p.min_share:.0%} within {p.max_distance_m:g} m).",
            file=out,
        )
        return
    print(f"Activities that seem to have followed plan #{v.plan_id}:", file=out)
    for s in v.suggestions:
        date = "undated" if s.started_at_utc is None else f"{s.started_at_utc:%Y-%m-%d}"
        if s.linked_plan_id == v.plan_id:
            note = "  (already linked)"
        elif s.linked_plan_id is not None:
            note = f"  (linked to plan #{s.linked_plan_id})"
        else:
            note = ""
        print(
            f"  #{s.track_id} {s.name or '(unnamed)'} ({date}): "
            f"{s.activity_on_plan:.0%} of the activity on the plan, "
            f"{s.plan_walked:.0%} of the plan walked{note}",
            file=out,
        )
    if any(s.linked_plan_id is None for s in v.suggestions):
        print(
            f"Link one with: alpha edit ID --planned-track {v.plan_id}",
            file=out,
        )


def data_check(c: DataCheck, out: TextIO) -> None:
    fix = [i for i in c.items if any(x.to_fix for x in i.issues)]
    if fix:
        print(
            f"To check ({_plural(len(fix), 'track', 'tracks')} of {c.tracks_checked}):",
            file=out,
        )
        for i in fix:
            print(f"  #{i.track_id} {i.name or '(unnamed)'} ({i.kind})", file=out)
            for x in i.issues:
                if x.to_fix:
                    print(f"    {x.code}: {x.message}", file=out)
    else:
        print(f"Nothing to fix in {c.tracks_checked} tracks.", file=out)
    notes = [i for i in c.items if any(not x.to_fix for x in i.issues)]
    if notes:
        print(
            "Recording notes (usual for GPS; the analysis handles them): "
            + "; ".join(
                f"#{i.track_id} " + ", ".join(x.code for x in i.issues if not x.to_fix)
                for i in notes
            ),
            file=out,
        )
    if c.unnoted_activity_ids:
        ids = " ".join(str(i) for i in c.unnoted_activity_ids)
        print(
            f"Not noted yet (no effort, or no condition or equipment): "
            f"{_plural(len(c.unnoted_activity_ids), 'activity', 'activities')}: "
            f"{ids}",
            file=out,
        )
        print(
            f"  e.g. alpha edit {ids} --effort normal --add-conditions dry",
            file=out,
        )


def model_status(s: OllamaStatus, out: TextIO) -> None:
    if not s.reachable:
        print(f"Local model: not available. {s.problem}", file=out)
        return
    print(f"Ollama {s.version or '(version unknown)'} is running.", file=out)
    if not s.model_installed:
        print(f"  {s.problem}", file=out)
        return
    where = (
        "loaded on the GPU"
        if s.on_gpu
        else "loaded on the CPU only (slower)"
        if s.model_loaded
        else "installed, loaded on the next request"
    )
    print(f"  model {s.model}: {where}", file=out)
    if s.model_loaded and not s.on_gpu:
        print(
            "  If the GPU should be used: restart Ollama (or the computer); a CUDA "
            "error after long uptime is the usual cause.",
            file=out,
        )


def plan_against_activity(p: PlanAgainstActivity | None, out: TextIO) -> None:
    if p is None:
        return
    print(file=out)
    print(
        f"Plan #{p.plan_id} against activity #{p.activity_id} (moving time, no breaks)",
        file=out,
    )
    print(
        f"  recorded on #{p.activity_id}: {hm(p.recorded_moving_s)} (observed)",
        file=out,
    )
    for e in p.estimates:
        lo, hi = e.range_s
        print(
            f"  estimated, {e.label}: {hm(e.moving_s)} ({hm(lo)}-{hm(hi)})",
            file=out,
        )
    print(
        "  The activity may have taken another line or met other conditions; the "
        "difference is what happened, not a judgement.",
        file=out,
    )
    if not p.points:
        return
    print(file=out)
    print(
        "  Per point (moving time from the start; recorded where the activity "
        "passed the point):",
        file=out,
    )
    names = "  ".join(
        f"{'DIN' if e.source == 'preset' else 'your speeds':>14}" for e in p.estimates
    )
    print(
        f"    {'km':>5}  {'point':<10}  {names}  {'recorded':>9}  {'elapsed':>9}",
        file=out,
    )
    for x in p.points:
        est = "  ".join(f"{hm(v):>14}" for v in x.estimated_s)
        if x.recorded_moving_s is None and x.offset_m is None:
            rec = f"{'not passed':>9}  {'':>9}"
        else:
            rec = f"{hm(x.recorded_moving_s):>9}  {hm(x.recorded_elapsed_s):>9}"
        print(f"    {x.distance_m / 1000:>5.1f}  {x.kind:<10}  {est}  {rec}", file=out)
    if not p.start_passed:
        print(
            "  The activity did not pass the plan's start: recorded times count "
            "from the activity's own start.",
            file=out,
        )


def alternatives(v: Alternatives, out: TextIO) -> None:
    """Columns side by side; nothing is ranked."""
    items = v.items
    width = 24

    def row(label: str, values: list[str]) -> None:
        print(f"  {label:<22}" + "".join(f"{x:>{width}}" for x in values), file=out)

    row("", [f"#{a.record.id}" for a in items])
    row("", [(a.record.name or "(unnamed)")[: width - 2] for a in items])
    row("kind", [str(a.record.kind) for a in items])
    row("distance", [km(a.distance_m) for a in items])
    row("ascent / descent", [f"{m(a.ascent_m)} / {m(a.descent_m)}" for a in items])
    row("highest point", [m(a.max_elevation_m) for a in items])
    row("steeper than 25 %", [km(a.steep_m) for a in items])
    row("climbs, largest", [f"{a.climbs}, {m(a.largest_climb_m)}" for a in items])
    for source, label in (
        ("preset", "est. DIN standard"),
        ("fitted", "est. your speeds"),
    ):
        if not any(x.source == source for a in items for x in a.estimates):
            continue
        values = []
        for a in items:
            found = next((x for x in a.estimates if x.source == source), None)
            if found is None:
                values.append("-")
                continue
            lo, hi = found.range_s
            values.append(f"{hm(found.moving_s)} ({hm(lo)}-{hm(hi)})")
        row(label, values)
    if v.osm_available:
        for key in ("path", "track", "road"):
            values = []
            for a in items:
                paths = a.paths
                share = (
                    paths.by_category_m.get(key, 0.0) / paths.total_m
                    if paths and paths.total_m
                    else None
                )
                values.append("-" if share is None else f"{share:.0%}")
            row(f"{key} (as mapped)", values)
    print(
        "  Not ranked. Estimates exclude breaks; which route suits the day is your "
        "decision.",
        file=out,
    )


def data_export(v: DataExport, path: Path, files: int, out: TextIO) -> None:
    """Counts only: no values, names, or coordinates are printed."""
    missing = [t for t in v.tracks if t.view is None]
    print(
        f"Wrote {path}: {len(v.tracks)} tracks in tracks.csv, {len(v.trips)} "
        f"trips in trips.csv, {files} files "
        f"(elevation: {v.params.elevation}). No coordinates or places.",
        file=out,
    )
    if missing and len(missing) == len(v.tracks):
        print(f"  No track has values: {missing[0].note}", file=out)
        return
    for t in missing:
        print(f"  #{t.record.id} without values: {t.note}", file=out)


def plan_export(v: PlanExport, path: Path, out: TextIO) -> None:
    """Names and descriptions only: the file's coordinates are never printed."""
    name = v.record.name or "(unnamed)"
    print(
        f"Wrote {path}: plan #{v.record.id} {name} with {len(v.waypoints)} "
        f"waypoints, estimated with {v.assumptions}.",
        file=out,
    )
    for w in v.waypoints:
        print(f"  {w.name}", file=out)
        print(f"    {w.description}", file=out)
    print(
        "The file contains the route's coordinates: share it as you would the "
        "original GPX.",
        file=out,
    )


def route(r: RouteInfo | None, track_id: int, out: TextIO) -> None:
    """A planned route's way back (Phase 15): distances only."""
    if r is None:
        return
    if r.return_way is None:
        if r.end_to_start_m is not None and r.end_to_start_m > 500:
            print(
                f"  One way: the end is {km(r.end_to_start_m)} from the start "
                f"(straight line). For a way back: alpha edit {track_id} --return same",
                file=out,
            )
        return
    way = (
        "the same way back"
        if r.return_way == "same"
        else f"back by planned route #{r.return_track_id}"
        + (" (reversed)" if r.back_reversed else "")
    )
    print(f"  There and back: {way}; values above cover both legs", file=out)
    for name, leg in zip(("out", "back"), r.legs, strict=False):
        s = leg.summary
        print(
            f"    {name:<5} {km(s.distance_m)}, ascent {m(s.ascent_m)}, "
            f"descent {m(s.descent_m)}",
            file=out,
        )
    if r.gap_m:
        print(f"    gap between the legs {m(r.gap_m)} (not counted)", file=out)


_LIGHT = {"dawn": "before sunrise", "dusk": "after sunset", "dark": "dark"}


def daylight_lines(d: DaylightClock, out: TextIO) -> None:
    """Sunrise and sunset at the start (Phase 15.9): times only."""
    sign = "-" if d.utc_offset_s < 0 else "+"
    zone = f"UTC{sign}{format_clock(abs(d.utc_offset_s))}"
    if d.polar == "day":
        events = "the sun does not set"
    elif d.polar == "night":
        events = "the sun does not rise"
    else:
        names = (
            ("civil dawn", d.civil_dawn_s),
            ("sunrise", d.sunrise_s),
            ("sunset", d.sunset_s),
            ("civil dusk", d.civil_dusk_s),
        )
        events = ", ".join(
            f"{name} {format_clock(s)}" for name, s in names if s is not None
        )
    print(file=out)
    print(f"  Daylight on {d.day.isoformat()} ({zone}): {events}", file=out)
    print(f"    {DAYLIGHT_NOTE}", file=out)


def _climb_times(a: ClimbAttempt) -> str:
    """Moving time and rate on a climb: "0:42 h, 430 m/h"."""
    if a.moving_s is None:
        return "no times"
    rate = "" if a.rate_m_h is None else f", {a.rate_m_h:.0f} m/h"
    return f"{hm(a.moving_s)}{rate}"


def climbs(v: ClimbsView, out: TextIO) -> None:
    """Each uphill climb of a track and every walk up the same climb."""
    print(record_line(v.record), file=out)
    p = v.params
    if not v.climbs:
        print("  No uphill climb section.", file=out)
    series = "recorded" if v.dem is None else f"DEM {v.dem.dataset_id}"
    low, high = CLIMB_CHANCE
    for w in v.climbs:
        c = w.climb
        others = len(w.attempts) - 1
        print(
            f"  Climb at {c.start_distance_m / 1000:.1f}-"
            f"{c.end_distance_m / 1000:.1f} km, +{c.elevation_change_m:.0f} m, "
            f"{c.mean_gradient_percent:.0f} % (elevation: {series}): "
            f"walked up on {others} other "
            f"{'occasion' if others == 1 else 'occasions'}",
            file=out,
        )
        first = w.attempts[0]
        for a in w.attempts:
            r = v.records[a.track_id]
            date = (
                "undated"
                if r.started_at_utc is None
                else f"{r.started_at_utc:%Y-%m-%d}"
            )
            role = "this track" if a is first else f"{a.score:.0%} shared"
            factor = "" if a.speed_factor is None else f", x{a.speed_factor:.2f}"
            elapsed = "" if a.elapsed_s is None else f", elapsed {hm(a.elapsed_s)}"
            effort = "" if r.effort is None else f", effort {r.effort}"
            vs = ""
            if a is not first and a.moving_s is not None and first.moving_s:
                minutes = round(a.moving_s / 60) - round(first.moving_s / 60)
                vs = (
                    "; same time"
                    if minutes == 0
                    else f"; {abs(minutes)} min {'slower' if minutes > 0 else 'faster'}"
                )
                if not low <= a.moving_s / first.moving_s <= high:
                    vs += " (beyond chance)"
            print(
                f"    #{a.track_id} {r.name or '(no name)'} ({date}; {role}): "
                f"{_climb_times(a)}{elapsed}{factor}{effort}{vs}",
                file=out,
            )
    print(
        f"  The same climb: an uphill climb section within {p.max_distance_m:g} m "
        f"for at least {p.min_share:.0%} of both (checked "
        f"{v.activities_compared} other activities). Moving time leaves out "
        "stops; x = DIN 33466 standard time / moving time. Between walks by the "
        f"same hiker, {low:.2f} to {high:.2f} times is day-to-day pace.",
        file=out,
    )
    for lo in v.left_out:
        print(f"  left out: #{lo.track_id} {lo.name or ''}: {lo.reason}", file=out)


# --- trips (Phase 17.3, ADR-042) ----------------------------------------------------


def trip_list(trips: Sequence[TripRecord], out: TextIO) -> None:
    if not trips:
        print("No trips yet. Create one: alpha trip create NAME", file=out)
        return
    for t in trips:
        first = "" if t.first_date is None else f", from {t.first_date.isoformat()}"
        print(f"#{t.id} {t.name} ({len(t.days)} days{first})", file=out)
        for d in t.days:
            parts = []
            if d.planned_track_id is not None:
                parts.append(f"plan #{d.planned_track_id}")
            if d.activity_track_id is not None:
                parts.append(f"activity #{d.activity_track_id}")
            if d.start_s is not None:
                parts.append(f"start {format_clock(d.start_s)}")
            print(f"  day {d.position}: {', '.join(parts) or 'empty'}", file=out)


def _range(values: dict[str, float]) -> str:
    """'about 5:10 h (4:30 h to 6:00 h)' from scenario labels."""
    base = values.get("baseline")
    low, high = values.get("faster"), values.get("slower")
    text = f"about {hm(base)}"
    if low is not None and high is not None:
        text += f" ({hm(low)} to {hm(high)})"
    return text


def _total(t: Total, unit: str) -> str:
    value = km(t.value) if unit == "km" else hm(t.value) if unit == "h" else m(t.value)
    return value


def _trip_day(d: TripDayView, out: TextIO) -> None:
    head = [f"Day {d.position}"]
    if d.date is not None:
        head.append(d.date.isoformat())
    if d.start_s is not None:
        head.append(f"start {format_clock(d.start_s)}")
    print(", ".join(head), file=out)
    if d.plan is not None:
        name = d.plan.name or "(unnamed)"
        if d.estimate is None:
            print(
                f"  plan #{d.plan.id} {name}: no estimate ({d.estimate_problem})",
                file=out,
            )
        else:
            r = d.estimate.result
            i = r.inputs
            moving = {s.label: s.breakdown.moving_s for s in r.scenarios}
            print(
                f"  plan #{d.plan.id} {name}: {km(i.distance_m)}, +{m(i.ascent_m)} / "
                f"-{m(i.descent_m)}, moving {_range(moving)}",
                file=out,
            )
            if d.start_s is not None:
                end = {s.label: d.start_s + s.estimated_duration_s for s in r.scenarios}
                base = end.get("baseline")
                if base is not None:
                    print(f"    end about {format_clock(base)}", file=out)
        light = d.daylight
        if light is not None:
            times = [
                (label, value)
                for label, value in (
                    ("sunrise", light.sunrise_s),
                    ("sunset", light.sunset_s),
                    ("civil dusk", light.civil_dusk_s),
                )
                if value is not None
            ]
            text = ", ".join(f"{label} {format_clock(v)}" for label, v in times)
            print(f"    daylight: {text or light.polar}", file=out)
    if d.activity is not None:
        name = d.activity.name or "(unnamed)"
        s = d.recorded
        if s is None:
            print(f"  activity #{d.activity.id} {name}: {d.recorded_problem}", file=out)
        else:
            line = (
                f"  activity #{d.activity.id} {name}: {km(s.distance_m)}, "
                f"+{m(s.ascent_m)}, moving {hm(s.moving_time_s)}"
            )
            if d.recorded_minus_estimate_s is not None:
                diff = _signed(d.recorded_minus_estimate_s, "h")
                line += f" ({diff} against the estimate)"
            if d.plan is not None and not d.follows_plan:
                line += "; not linked to this plan"
            print(line, file=out)


def trip(v: TripView, out: TextIO) -> None:
    t = v.trip
    first = "" if t.first_date is None else f" from {t.first_date.isoformat()}"
    if v.personal is not None:
        speeds = f"your speeds ({v.personal.model}, {v.personal.n_routes} routes)"
    else:
        speeds = "the DIN 33466 standard speeds"
    print(f"#{t.id} {t.name}: {len(t.days)} days{first}, times with {speeds}", file=out)
    if v.params.elevation != "recorded":
        print(f"  elevation: {v.params.elevation}", file=out)
    for d in v.days:
        _trip_day(d, out)
    c = v.totals
    if c.estimated_days:
        print(
            f"Planned, {c.estimated_days} of {len(v.days)} days: "
            f"{_total(c.distance_m, 'km')}, +{_total(c.ascent_m, 'm')} / "
            f"-{_total(c.descent_m, 'm')}, moving {_range(c.moving_s)}",
            file=out,
        )
    if c.recorded_days:
        print(
            f"Recorded, {c.recorded_days} of {len(v.days)} days: "
            f"{_total(c.recorded_distance_m, 'km')}, "
            f"+{_total(c.recorded_ascent_m, 'm')}, "
            f"moving {_total(c.recorded_moving_s, 'h')}",
            file=out,
        )
    for note in TRIP_NOTES:
        print(f"  {note}", file=out)
    if any(d.daylight is not None for d in v.days):
        print(f"  {DAYLIGHT_NOTE}", file=out)
