"""Command-line entry point. Parses arguments, calls use cases, renders output."""

import argparse
import io
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TextIO

from alpha.application.alternatives import compare_alternatives
from alpha.application.archive import ArchiveError, import_archive
from alpha.application.backup import create_backup, list_backups, restore_backup
from alpha.application.baseline import BaselineNotFittedError, personal_baseline
from alpha.application.basemap import BasemapResult, fetch_basemap, offline_plan
from alpha.application.check import check_data
from alpha.application.climbs import climbs_of
from alpha.application.data_export import export_data
from alpha.application.daylight import daylight_at_start
from alpha.application.elevation import (
    elevation_check,
    enrich_all,
    enrich_track,
    get_tiles,
    plan_tiles,
)
from alpha.application.export import export_plan
from alpha.application.pacing import pacing_of
from alpha.application.paths import (
    OsmDataMissingError,
    OsmResult,
    fetch_osm,
    offline_osm_plan,
    path_comparison,
    path_view,
)
from alpha.application.plans import suggest_activities, suggest_plans
from alpha.application.profiles import (
    DEFAULT_PROFILE,
    ProfileError,
    create_profile,
    list_profiles,
    open_profile,
)
from alpha.application.progress import progress
from alpha.application.same_line import same_line_of
from alpha.application.scenarios import (
    estimate_duration,
    estimate_personal,
    plan_against_activity,
)
from alpha.application.tracks import (
    DemProfileMissingError,
    InvalidEditError,
    LikelyDuplicate,
    TrackNotFoundError,
    Workspace,
    compare_tracks,
    delete_source_of_track,
    edit_track,
    edit_tracks,
    import_file,
    list_tracks,
    read_source,
    show_track,
    track_records,
)
from alpha.application.trips import (
    TripDayNotFoundError,
    TripNotFoundError,
    add_day,
    create_trip,
    delete_trip,
    edit_day,
    edit_trip,
    list_trips,
    move_day,
    remove_day,
    trip_view,
)
from alpha.application.weather import (
    WeatherNotPossibleError,
    fetch_weather,
    weather_request,
)
from alpha.basemap import ExtractError, latest_build
from alpha.basemap import ranges as build_ranges
from alpha.cli import render
from alpha.cli.config import opentopography_api_key
from alpha.dem import (
    DATASETS,
    DEFAULT_DATASET,
    DemDownloadError,
    DemUnavailableError,
    MetalinkError,
    open_dem,
)
from alpha.domain.analysis import AnalysisParams, analyse
from alpha.domain.line_comparison import LineComparisonParams
from alpha.domain.pacing import PacingParams
from alpha.domain.paths import PathParams
from alpha.domain.progress import ProgressParams
from alpha.domain.scenarios import (
    DEFAULT_SPEED_MULTIPLIERS,
    DIN_33466_STANDARD,
    DinAssumptions,
    ScenarioInputError,
    din_assumptions,
    parse_start_time,
)
from alpha.domain.track import (
    Condition,
    Effort,
    ElevationSource,
    Equipment,
    ReturnWay,
    TrackKind,
)
from alpha.explain import LANGUAGES, TOPICS, explain
from alpha.gpx.reader import GpxDocument, GpxReadError
from alpha.llm import DEFAULT_MODEL, OllamaRewriter, ollama_status
from alpha.modelling import EFFORT_SELECTIONS, BaselineParams
from alpha.osm import OsmDownloadError
from alpha.osm import download as osm_download
from alpha.osm import fetch_index as osm_index
from alpha.osm import file_size as osm_file_size
from alpha.persistence import BackupError, SchemaMismatchError
from alpha.report import (
    activity_suggestions_report,
    alternatives_report,
    baseline_report,
    climbs_report,
    comparison_explanation_input,
    comparison_report,
    data_check_report,
    data_export_files,
    data_export_zip,
    elevation_check_report,
    explanation_report,
    file_report,
    pacing_report,
    path_comparison_report,
    path_report,
    plan_suggestions_report,
    progress_report,
    same_line_report,
    scenario_report,
    stored_track_ref,
    stored_track_report,
    to_json,
    track_explanation_input,
    trip_report,
    trips_report,
    weather_report,
)
from alpha.weather import WeatherDownloadError, fetch_hourly

EXIT_OK = 0
EXIT_READ_ERROR = 2
EXIT_BAD_PARAMS = 3
EXIT_NOT_FOUND = 4
EXIT_INVALID = 5
EXIT_UNAVAILABLE = 6

DATA_DIR_ENV = "ALPHA_DATA_DIR"
DEFAULT_DATA_DIR = Path("data") / "local"
PROFILE_ENV = "ALPHA_PROFILE"

# (option, AnalysisParams field, unit) exposed on analysing commands.
PARAM_OPTIONS = (
    ("--profile-bin-m", "profile_bin_m", "m"),
    ("--ascent-threshold-m", "ascent_threshold_m", "m"),
    ("--distance-min-step-m", "distance_min_step_m", "m"),
    ("--moving-min-speed-m-s", "moving_min_speed_m_s", "m/s"),
    ("--moving-window-s", "moving_window_s", "s"),
    ("--climb-min-gradient-percent", "climb_min_gradient_percent", "%"),
)


def main(argv: Sequence[str] | None = None, out: TextIO | None = None) -> int:
    stream = out or _utf8_stdout()
    args = _parser().parse_args(argv)
    handler: Callable[[argparse.Namespace, TextIO], int] = args.handler
    # --data-dir is the base folder; the profile picks the folder inside it
    # (ADR-021). Terrain tiles stay shared in <base>/dem.
    args.base_dir = args.data_dir
    if args.command != "profile":
        try:
            profile = open_profile(args.base_dir, args.profile)
        except ProfileError as exc:
            print(f"error: {exc}", file=stream)
            return EXIT_NOT_FOUND
        args.profile_info = profile
        args.data_dir = profile.data_dir
        args.dem_dir = profile.dem_dir
    try:
        return handler(args, stream)
    except SchemaMismatchError as exc:
        print(f"error: {exc}", file=stream)
        return EXIT_INVALID


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alpha", description="ALPHA GPX analysis")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get(DATA_DIR_ENV, DEFAULT_DATA_DIR)),
        help=f"database and stored GPX files (default: ${DATA_DIR_ENV} or "
        f"{DEFAULT_DATA_DIR.as_posix()})",
    )
    parser.add_argument(
        "--profile",
        default=os.environ.get(PROFILE_ENV, DEFAULT_PROFILE),
        help=f"local profile: a separate database inside the data directory "
        f"(default: ${PROFILE_ENV} or '{DEFAULT_PROFILE}'; see 'alpha profile')",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def command(
        name: str, help_text: str, handler: Callable[[argparse.Namespace, TextIO], int]
    ) -> argparse.ArgumentParser:
        # No abbreviations: 'alpha show 1 --profile dev' must not be read as
        # --profile-bin-m.
        sub = commands.add_parser(
            name, help=help_text, description=help_text, allow_abbrev=False
        )
        sub.set_defaults(handler=handler)
        return sub

    sub = command(
        "inspect",
        "read a GPX or FIT file and report tracks and data quality",
        _inspect,
    )
    sub.add_argument("file", type=Path)

    sub = command(
        "analyse", "analyse a GPX or FIT file without storing it", _analyse_file
    )
    sub.add_argument("file", type=Path)
    _add_analysis_options(sub, elevation=False)

    sub = command(
        "import",
        "store GPX and FIT files and analyse them (folders: every *.gpx and "
        "*.fit inside; .zip: a Strava or Garmin data export)",
        _import,
    )
    sub.add_argument("files", type=Path, nargs="+", metavar="FILE_OR_FOLDER")

    command("list", "list stored tracks", _list)

    sub = command("show", "analysis of a stored track", _show)
    sub.add_argument("track_id", type=int)
    _add_analysis_options(sub)

    sub = command("compare", "compare stored track B against track A", _compare)
    sub.add_argument("track_a", type=int)
    sub.add_argument("track_b", type=int)
    _add_analysis_options(sub)

    sub = command(
        "edit",
        "correct kind or elevation source, link to a plan, or note the effort; "
        "several IDs: the same change for each",
        _edit,
    )
    sub.add_argument("track_ids", type=int, nargs="+", metavar="ID")
    sub.add_argument("--kind", choices=[k.value for k in TrackKind])
    sub.add_argument("--elevation-source", choices=[e.value for e in ElevationSource])
    link = sub.add_mutually_exclusive_group()
    link.add_argument(
        "--planned-track", type=int, metavar="ID", help="link to the planned route ID"
    )
    link.add_argument("--no-planned-track", action="store_true", help="remove the link")
    sub.add_argument(
        "--effort",
        choices=[*(e.value for e in Effort), "none"],
        help="how hard the activity was, in your judgement (none clears it)",
    )
    sub.add_argument(
        "--conditions",
        metavar="LIST",
        help="conditions you noted, comma-separated, from: "
        + ", ".join(c.value for c in Condition)
        + " (none clears them)",
    )
    sub.add_argument(
        "--equipment",
        metavar="LIST",
        help="equipment you used, comma-separated, from: "
        + ", ".join(e.value for e in Equipment)
        + " (none clears it)",
    )
    sub.add_argument(
        "--add-conditions",
        metavar="LIST",
        help="add these conditions and keep the others (for several activities)",
    )
    sub.add_argument(
        "--add-equipment",
        metavar="LIST",
        help="add this equipment and keep the rest (for several activities)",
    )
    sub.add_argument(
        "--return",
        dest="return_way",
        metavar="WAY",
        help="planned routes: the way back to the start: 'same' (the route "
        "reversed), the ID of another planned route, or 'none'",
    )

    sub = command(
        "scenarios",
        "estimated duration range (DIN 33466) next to observed times",
        _scenarios,
    )
    sub.add_argument("track_id", type=int)
    preset = DIN_33466_STANDARD
    sub.add_argument(
        "--horizontal-speed-km-h",
        type=float,
        help=f"default {preset.horizontal_speed_m_h / 1000:g} (DIN 33466 standard)",
    )
    sub.add_argument(
        "--ascent-rate-m-h",
        type=float,
        help=f"default {preset.ascent_rate_m_h:g} (DIN 33466 standard)",
    )
    sub.add_argument(
        "--descent-rate-m-h",
        type=float,
        help=f"default {preset.descent_rate_m_h:g} (DIN 33466 standard)",
    )
    sub.add_argument("--break-min", type=float, default=0.0, help="default 0")
    sub.add_argument("--delay-min", type=float, default=0.0, help="default 0")
    sub.add_argument(
        "--start",
        metavar="HH:MM",
        type=_start_time,
        help="start time: adds estimated clock times, breaks spread along",
    )
    sub.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        type=date.fromisoformat,
        help="date for sunrise and sunset at the start (default today with --start)",
    )
    sub.add_argument(
        "--speed-multipliers",
        help="comma-separated, applied to all speeds (default "
        + ",".join(f"{k:g}" for k in DEFAULT_SPEED_MULTIPLIERS)
        + "; with --personal: your own 95 % range)",
    )
    sub.add_argument(
        "--personal",
        action="store_true",
        help="use speeds fitted from your activities (see 'alpha baseline'); "
        "fails if none is fitted yet",
    )
    sub.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="with --personal: which efforts the speeds are fitted on "
        "(default %(default)s)",
    )
    _add_analysis_options(sub)

    sub = command(
        "baseline",
        "personal speed multiplier on DIN 33466 from your activities (fitted)",
        _baseline,
    )
    sub.add_argument(
        "--min-routes",
        type=int,
        default=BaselineParams().min_groups,
        help="distinct routes needed before fitting model 1 (default %(default)s)",
    )
    sub.add_argument(
        "--min-routes-split",
        type=int,
        default=BaselineParams().split_min_groups,
        help="distinct routes needed before fitting model 2 (default %(default)s)",
    )
    sub.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="which efforts to fit (default %(default)s: normal and not stated)",
    )
    _add_analysis_options(sub)

    sub = command(
        "progress",
        "your activities over time: speed factor, months, repeated routes, bests",
        _progress,
    )
    sub.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="which efforts the fitted band uses (default %(default)s)",
    )
    sub.add_argument(
        "--min-climb-gain-m",
        type=float,
        default=ProgressParams().min_climb_gain_m,
        help="ascent a climb needs for 'fastest climb' (default %(default)s m)",
    )
    _add_analysis_options(sub)

    sub = command(
        "enrich",
        "add DEM elevation (OpenTopography) and compare it with the recorded one",
        _enrich,
    )
    target = sub.add_mutually_exclusive_group(required=True)
    target.add_argument("track_id", type=int, nargs="?")
    target.add_argument(
        "--all",
        action="store_true",
        help="every track without a profile for the dataset (all with --refresh)",
    )
    sub.add_argument(
        "--dataset",
        default=DEFAULT_DATASET,
        choices=sorted(DATASETS),
        help="DEM dataset",
    )
    sub.add_argument(
        "--refresh", action="store_true", help="sample again even if already stored"
    )
    sub.add_argument(
        "--offline",
        action="store_true",
        help="never download; only use stored profiles and cached tiles",
    )
    _add_analysis_options(sub, elevation=False)

    sub = command(
        "get-tiles",
        "download local DEM tiles listed in a metalink file (asks first)",
        _get_tiles,
    )
    sub.add_argument("metalink", type=Path, help="e.g. dgm1.meta4 from the provider")
    sub.add_argument(
        "--dataset",
        default="BY_DGM1",
        choices=sorted(k for k, d in DATASETS.items() if d.download_hosts),
        help="default %(default)s",
    )
    sub.add_argument(
        "--for-tracks",
        action="store_true",
        help="only tiles under stored tracks (smaller; tells the server which "
        "1 km squares your tracks cross)",
    )
    sub.add_argument("--yes", action="store_true", help="really download")

    sub = command(
        "get-map",
        "download an offline map around the stored tracks (asks first)",
        _get_map,
    )
    sub.add_argument(
        "--margin-km",
        type=float,
        default=3.0,
        help="map around each track (default %(default)s km)",
    )
    sub.add_argument(
        "--max-zoom", type=int, default=15, help="most detailed zoom (default 15)"
    )
    sub.add_argument(
        "--max-mb",
        type=float,
        default=500.0,
        help="refuse larger downloads (default %(default)s MB)",
    )
    sub.add_argument("--yes", action="store_true", help="really download")

    sub = command(
        "get-osm",
        "download OpenStreetMap path data around the stored tracks (asks first)",
        _get_osm,
    )
    sub.add_argument(
        "--regions",
        default="",
        help="Geofabrik region ids, comma-separated (default: the smallest "
        "regions covering the tracks), as listed by Geofabrik",
    )
    sub.add_argument(
        "--max-mb",
        type=float,
        default=1000.0,
        help="refuse larger downloads (default %(default)s MB)",
    )
    sub.add_argument("--yes", action="store_true", help="really download")

    sub = command(
        "paths",
        "path type and surface along a stored track (OpenStreetMap, as mapped); "
        "with two IDs, B against A",
        _paths,
    )
    sub.add_argument(
        "track_ids",
        type=int,
        nargs="+",
        metavar="ID",
        help="one track, or A B (e.g. plan and activity)",
    )
    sub.add_argument(
        "--max-distance-m",
        type=float,
        default=PathParams().max_distance_m,
        help="match a way only this close (default %(default)s m)",
    )
    _add_analysis_options(sub)

    sub = command(
        "explain",
        "explain a result in plain language (templates; --llm: local model)",
        _explain,
    )
    sub.add_argument("topic", choices=sorted(TOPICS))
    sub.add_argument(
        "track_ids",
        type=int,
        nargs="*",
        metavar="ID",
        help="track, scenarios, elevation, paths: one track; comparison: A B",
    )
    sub.add_argument(
        "--llm",
        action="store_true",
        help="let the local Ollama model reword it (checked against the report)",
    )
    sub.add_argument("--model", default=DEFAULT_MODEL, help="default %(default)s")
    sub.add_argument(
        "--language",
        default="English",
        choices=LANGUAGES,
        help="with --llm (only languages the checks cover)",
    )
    sub.add_argument("--personal", action="store_true", help="scenarios: fitted speeds")
    sub.add_argument("--break-min", type=float, default=0.0, help="scenarios")
    sub.add_argument(
        "--dataset",
        default=DEFAULT_DATASET,
        choices=sorted(DATASETS),
        help="elevation (default %(default)s, as for enrich)",
    )
    sub.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="baseline and --personal",
    )
    _add_analysis_options(sub)

    sub = command(
        "trip",
        "trips of several days: one planned route and/or activity per day (ADR-042)",
        _trip,
    )
    trip_actions = sub.add_subparsers(dest="trip_action", required=True)
    tp = trip_actions.add_parser("list", help="every trip")
    tp.add_argument("--json", action="store_true", help="print a JSON report")
    tp = trip_actions.add_parser("create", help="a new trip without days")
    tp.add_argument("name")
    tp.add_argument(
        "--first-date",
        metavar="YYYY-MM-DD",
        type=date.fromisoformat,
        help="date of day 1 (dates and daylight of every day)",
    )
    tp = trip_actions.add_parser(
        "show", help="every day and the totals, estimated with the same speeds"
    )
    tp.add_argument("trip_id", type=int)
    tp.add_argument(
        "--personal",
        action="store_true",
        help="your fitted speeds for every day (default: DIN 33466 standard)",
    )
    tp.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="with --personal: which efforts the speeds are fitted on",
    )
    _add_analysis_options(tp)
    tp = trip_actions.add_parser("edit", help="rename, or set the first date")
    tp.add_argument("trip_id", type=int)
    tp.add_argument("--name")
    dates = tp.add_mutually_exclusive_group()
    dates.add_argument("--first-date", metavar="YYYY-MM-DD", type=date.fromisoformat)
    dates.add_argument("--clear-first-date", action="store_true")
    tp = trip_actions.add_parser(
        "delete", help="delete a trip (its tracks stay; needs --yes)"
    )
    tp.add_argument("trip_id", type=int)
    tp.add_argument("--yes", action="store_true", help="really delete")
    tp = trip_actions.add_parser(
        "add", help="add a day: a planned route, an activity, or both"
    )
    tp.add_argument("trip_id", type=int)
    tp.add_argument("--plan", type=int, metavar="ID", help="planned route")
    tp.add_argument("--activity", type=int, metavar="ID", help="activity")
    tp.add_argument("--start", metavar="HH:MM", type=_start_time)
    tp.add_argument(
        "--at", type=int, metavar="N", help="insert as day N (default: at the end)"
    )
    tp = trip_actions.add_parser("day", help="change one day")
    tp.add_argument("trip_id", type=int)
    tp.add_argument("position", type=int, metavar="DAY")
    plans = tp.add_mutually_exclusive_group()
    plans.add_argument("--plan", type=int, metavar="ID")
    plans.add_argument("--no-plan", action="store_true")
    activities = tp.add_mutually_exclusive_group()
    activities.add_argument("--activity", type=int, metavar="ID")
    activities.add_argument("--no-activity", action="store_true")
    starts = tp.add_mutually_exclusive_group()
    starts.add_argument("--start", metavar="HH:MM", type=_start_time)
    starts.add_argument("--no-start", action="store_true")
    tp = trip_actions.add_parser("move", help="move a day to another position")
    tp.add_argument("trip_id", type=int)
    tp.add_argument("position", type=int, metavar="DAY")
    tp.add_argument("--to", type=int, required=True, metavar="N")
    tp = trip_actions.add_parser("remove", help="remove a day (its tracks stay)")
    tp.add_argument("trip_id", type=int)
    tp.add_argument("position", type=int, metavar="DAY")

    sub = command("profile", "list or create local profiles (ADR-021)", _profile)
    actions = sub.add_subparsers(dest="profile_action", required=True)
    actions.add_parser("list", help="list profiles")
    create = actions.add_parser("create", help="create an empty profile")
    create.add_argument("name")
    create.add_argument(
        "--synthetic",
        action="store_true",
        help="for generated test hikes: its personal fits use them and are "
        "labelled synthetic",
    )

    sub = command("serve", "run the HTTP API and the local web page", _serve)
    sub.add_argument(
        "--host",
        default="127.0.0.1",
        help="default 127.0.0.1 (this computer only; the data is personal)",
    )
    sub.add_argument("--port", type=int, default=8000, help="default 8000")
    sub.add_argument(
        "--llm-model",
        default=DEFAULT_MODEL,
        help="local Ollama model for 'reword' on the page (default %(default)s)",
    )

    sub = command(
        "delete", "delete a stored GPX file and all its tracks (needs --yes)", _delete
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument("--yes", action="store_true", help="really delete")

    sub = command(
        "alternatives",
        "two to four tracks side by side: size, steepness, estimated time, "
        "path types (not ranked)",
        _alternatives,
    )
    sub.add_argument("track_ids", type=int, nargs="+", metavar="ID")
    _add_analysis_options(sub)

    sub = command(
        "export-data",
        "write every track's values and the trip days (CSV) and reports (JSON) "
        "to a folder or a .zip; no coordinates",
        _export_data,
    )
    sub.add_argument(
        "--out",
        type=Path,
        required=True,
        help="a new folder, or a file ending in .zip",
    )
    sub.add_argument(
        "--force",
        action="store_true",
        help="replace an earlier export in that folder, or overwrite the .zip",
    )
    _add_analysis_options(sub)

    sub = command(
        "export-plan",
        "write a planned route as GPX with estimated moving times as waypoints "
        "(the file contains the route's coordinates)",
        _export_plan,
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument("--out", type=Path, required=True, help="the GPX file to write")
    sub.add_argument(
        "--force", action="store_true", help="overwrite --out if it exists"
    )
    sub.add_argument(
        "--personal",
        action="store_true",
        help="times with speeds fitted from your activities (default: DIN 33466 "
        "standard); fails if none is fitted yet",
    )
    sub.add_argument(
        "--effort",
        choices=sorted(EFFORT_SELECTIONS),
        default=BaselineParams().effort,
        help="with --personal: which efforts the speeds are fitted on "
        "(default %(default)s)",
    )
    sub.add_argument(
        "--start",
        metavar="HH:MM",
        type=_start_time,
        help="start time: adds estimated clock times, breaks spread along",
    )
    sub.add_argument(
        "--break-min",
        type=float,
        default=0.0,
        help="with --start: minutes of breaks, spread along (default 0)",
    )
    _add_analysis_options(sub)

    sub = command(
        "model-status",
        "is the local Ollama server running with the explanation model?",
        _model_status,
    )
    sub.add_argument("--model", default=DEFAULT_MODEL)

    sub = command(
        "check",
        "what to check in the stored tracks: warnings, guessed kinds, likely "
        "duplicates, activities not noted yet",
        _check,
    )
    sub.add_argument("--json", action="store_true", help="print a JSON report")

    sub = command(
        "pacing",
        "where an activity's time went: pace by gradient band, and the first "
        "part against the last for its terrain",
        _pacing,
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument(
        "--parts", type=int, default=3, help="equal stretches of distance (2-10)"
    )
    _add_analysis_options(sub)

    sub = command(
        "climbs",
        "each uphill climb of a track and every time the same climb was "
        "walked up, on any activity",
        _climbs,
    )
    sub.add_argument("track_id", type=int)
    _add_analysis_options(sub)

    sub = command(
        "same-line",
        "an activity and the walks of its line, stretch by stretch: where one "
        "took longer than another",
        _same_line,
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument(
        "--stretches",
        type=int,
        default=5,
        help="equal stretches of the line's distance (2-20)",
    )
    _add_analysis_options(sub)

    sub = command(
        "suggest-plan",
        "which stored planned route an activity seems to have followed "
        "(nothing is linked)",
        _suggest_plan,
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument("--json", action="store_true", help="print a JSON report")

    sub = command(
        "suggest-activities",
        "which stored activities seem to have followed a planned route "
        "(nothing is linked)",
        _suggest_activities,
    )
    sub.add_argument("plan_id", type=int)
    sub.add_argument("--json", action="store_true", help="print a JSON report")

    sub = command(
        "backup",
        "copy the database and original GPX files of this profile into its "
        "backups/ folder; --list, --restore NAME --yes",
        _backup,
    )
    action = sub.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="list the backups")
    action.add_argument("--restore", metavar="NAME", help="restore this backup")
    sub.add_argument("--all", action="store_true", help="every profile")
    sub.add_argument("--yes", action="store_true", help="really restore")

    sub = command(
        "weather",
        "weather of a past activity from the Open-Meteo archive (asks first)",
        _weather,
    )
    sub.add_argument("track_id", type=int)
    sub.add_argument(
        "--yes",
        action="store_true",
        help="really look it up (sends a location on a 0.1 degree grid and the dates)",
    )
    sub.add_argument(
        "--refresh", action="store_true", help="look it up again although stored"
    )
    sub.add_argument("--json", action="store_true", help="print a JSON report")
    return parser


def _add_analysis_options(
    sub: argparse.ArgumentParser, *, elevation: bool = True
) -> None:
    sub.add_argument("--json", action="store_true", help="print a JSON report")
    defaults = AnalysisParams()
    if elevation:
        sub.add_argument(
            "--elevation",
            default=defaults.elevation,
            help="'recorded' (default) or 'dem:<dataset>' after 'alpha enrich', "
            "e.g. dem:COP30",
        )
    for option, attr, unit in PARAM_OPTIONS:
        sub.add_argument(
            option,
            dest=attr,
            type=float,
            default=getattr(defaults, attr),
            # argparse formats help with %: a "%" unit must be doubled.
            help=f"default {getattr(defaults, attr):g} {unit}".replace("%", "%%"),
        )


def _params(args: argparse.Namespace) -> AnalysisParams:
    values = {attr: getattr(args, attr) for _, attr, _ in PARAM_OPTIONS}
    return AnalysisParams(
        **values, elevation=getattr(args, "elevation", AnalysisParams().elevation)
    )


def _utf8_stdout() -> TextIO:
    # Windows pipes default to the ANSI code page, which cannot print e.g.
    # Cyrillic track names.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return sys.stdout


def _read(path: Path, out: TextIO) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError as exc:
        print(f"error: cannot read {path}: {exc.strerror}", file=out)
        return None


def _load(path: Path, out: TextIO) -> tuple[bytes, GpxDocument] | None:
    data = _read(path, out)
    if data is None:
        return None
    try:
        return data, read_source(data, path.name).document
    except GpxReadError as exc:
        print(f"error: {path.name}: {exc.code}: {exc.message}", file=out)
        return None


# --- file commands (nothing stored) -----------------------------------------------


def _inspect(args: argparse.Namespace, out: TextIO) -> int:
    loaded = _load(args.file, out)
    if loaded is None:
        return EXIT_READ_ERROR
    data, doc = loaded
    render.file_header(args.file.name, data, doc, out)
    for source in doc.tracks:
        render.inspected_track(source, out)
    return EXIT_OK


def _analyse_file(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    loaded = _load(args.file, out)
    if loaded is None:
        return EXIT_READ_ERROR
    data, doc = loaded
    results = [(source, analyse(source.track, params)) for source in doc.tracks]
    if args.json:
        out.write(to_json(file_report(args.file.name, data, doc, results)))
        return EXIT_OK
    render.file_header(args.file.name, data, doc, out)
    for source, a in results:
        render.track_title(
            f"Track {source.element}[{source.index_in_element}]", source.track, out
        )
        render.analysis(a, source.read_warnings, out)
    return EXIT_OK


# --- stored-track commands -------------------------------------------------------


def _with_workspace(
    args: argparse.Namespace, out: TextIO, action: Callable[[Workspace], int]
) -> int:
    ws = Workspace(args.data_dir, synthetic=args.profile_info.synthetic)
    try:
        return action(ws)
    except TrackNotFoundError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_NOT_FOUND
    except InvalidEditError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_INVALID
    except DemProfileMissingError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_UNAVAILABLE
    finally:
        ws.close()


def _alternatives(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        result = compare_alternatives(ws, args.base_dir, args.track_ids, params)
        if args.json:
            out.write(to_json(alternatives_report(result)))
        else:
            render.alternatives(result, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _start_time(text: str) -> float:
    """``--start HH:MM`` -> seconds after midnight (Phase 15.8)."""
    try:
        return parse_start_time(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _export_data(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    target: Path = args.out
    as_zip = target.suffix.lower() == ".zip"
    if target.is_file() and not as_zip:
        print(f"error: {target} is a file; give a folder or a .zip file", file=out)
        return EXIT_BAD_PARAMS
    occupied = target.exists() and (as_zip or any(target.iterdir()))
    if occupied and not args.force:
        print(f"error: {target} exists; add --force to write it anyway", file=out)
        return EXIT_BAD_PARAMS
    if occupied and not as_zip and not (target / "manifest.json").is_file():
        # --force replaces an earlier export, never a folder of other files.
        print(f"error: {target} has other files; give an empty folder", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        export = export_data(ws, params)
        files = data_export_files(export, datetime.now(UTC))
        try:
            if as_zip:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data_export_zip(files, target.stem))
            else:
                # Reports of tracks that now have no values must not stay
                # behind from the earlier export.
                for old in (target / "reports").glob("track_*.json"):
                    old.unlink()
                for name, data in files.items():
                    path = target / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
        except OSError as exc:
            print(f"error: cannot write {target}: {exc.strerror}", file=out)
            return EXIT_INVALID
        render.data_export(export, target, len(files), out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _export_plan(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    target: Path = args.out
    if target.exists() and not args.force:
        print(f"error: {target} exists; add --force to overwrite it", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        try:
            result = export_plan(
                ws,
                args.track_id,
                params,
                personal=args.personal,
                baseline_params=BaselineParams(effort=args.effort),
                start_s=args.start,
                break_s=max(0.0, args.break_min) * 60,
            )
        except (ScenarioInputError, BaselineNotFittedError) as exc:
            print(f"error: track {args.track_id}: {exc}", file=out)
            return EXIT_INVALID
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(result.gpx)
        except OSError as exc:
            print(f"error: cannot write {target}: {exc.strerror}", file=out)
            return EXIT_INVALID
        render.plan_export(result, target, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _model_status(args: argparse.Namespace, out: TextIO) -> int:
    status = ollama_status(args.model)
    render.model_status(status, out)
    return EXIT_OK if status.reachable and status.model_installed else EXIT_UNAVAILABLE


def _check(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        result = check_data(ws)
        if args.json:
            out.write(to_json(data_check_report(result)))
        else:
            render.data_check(result, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _pacing(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
        pacing_params = PacingParams(parts=args.parts)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = pacing_of(ws, args.track_id, params, pacing_params)
        if args.json:
            out.write(to_json(pacing_report(view)))
        else:
            render.pacing(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _climbs(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = climbs_of(ws, args.track_id, params)
        if args.json:
            out.write(to_json(climbs_report(view)))
        else:
            render.climbs(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _same_line(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
        line_params = LineComparisonParams(stretches=args.stretches)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = same_line_of(ws, args.track_id, params, line_params)
        if args.json:
            out.write(to_json(same_line_report(view)))
        else:
            render.same_line(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _suggest_plan(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        view = suggest_plans(ws, args.track_id)
        if args.json:
            out.write(to_json(plan_suggestions_report(view)))
        else:
            render.plan_suggestions(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _suggest_activities(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        view = suggest_activities(ws, args.plan_id)
        if args.json:
            out.write(to_json(activity_suggestions_report(view)))
        else:
            render.activity_suggestions(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _backup(args: argparse.Namespace, out: TextIO) -> int:
    """Works on the files directly: opening the database would upgrade it."""
    if args.all and args.restore:
        print("error: restore one profile at a time (--profile NAME)", file=out)
        return EXIT_BAD_PARAMS
    profiles = (
        [p for p in list_profiles(args.base_dir) if p.exists]
        if args.all
        else [args.profile_info]
    )
    try:
        for profile in profiles:
            if args.all:
                print(f"== profile {profile.name}", file=out)
            if args.list:
                render.backup_list(list_backups(profile.data_dir), out)
            elif args.restore:
                if not args.yes:
                    render.restore_plan(
                        args.restore, list_backups(profile.data_dir), out
                    )
                    continue
                render.restored(restore_backup(profile.data_dir, args.restore), out)
            else:
                render.backup_created(create_backup(profile.data_dir), out)
    except BackupError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_INVALID
    return EXIT_OK


def _weather(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        try:
            view = weather_request(ws, args.track_id)
            if args.yes and (view.stored is None or args.refresh):
                view = fetch_weather(
                    ws, args.track_id, fetch_hourly, refresh=args.refresh
                )
        except WeatherNotPossibleError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_INVALID
        except WeatherDownloadError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        if args.json:
            out.write(to_json(weather_report(view)))
        else:
            render.weather(view, asked=args.yes, out=out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _gpx_files(paths: list[Path]) -> list[Path]:
    """Files as given; folders: every *.gpx and *.fit inside (recursively,
    sorted)."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found += sorted(
                p
                for p in path.rglob("*")
                if p.is_file() and p.suffix.lower() in (".gpx", ".fit")
            )
        else:
            found.append(path)
    return found


def _import(args: argparse.Namespace, out: TextIO) -> int:
    archives = [p for p in args.files if p.is_file() and p.suffix.lower() == ".zip"]
    files = _gpx_files([p for p in args.files if p not in archives])
    if not files and not archives:
        print("No GPX or FIT files found.", file=out)
        return EXIT_READ_ERROR

    def action(ws: Workspace) -> int:
        status = EXIT_OK
        new = known = failed = 0
        duplicates: list[LikelyDuplicate] = []
        for path in files:
            data = _read(path, out)
            if data is None:
                status = EXIT_READ_ERROR
                failed += 1
                continue
            try:
                outcome = import_file(ws, path.name, data)
            except GpxReadError as exc:
                print(f"error: {path.name}: {exc.code}: {exc.message}", file=out)
                status = EXIT_READ_ERROR
                failed += 1
                continue
            verb = "imported" if outcome.created else "already imported"
            new, known = new + outcome.created, known + (not outcome.created)
            print(f"{path.name}: {verb}", file=out)
            for record in outcome.tracks:
                print(f"  {render.record_line(record)}", file=out)
            duplicates += outcome.likely_duplicates
        if files:
            render.import_summary(len(files), new, known, failed, duplicates, out)
        for path in archives:
            try:
                result = import_archive(ws, path)
            except ArchiveError as exc:
                print(f"error: {exc}", file=out)
                status = EXIT_READ_ERROR
                continue
            render.archive_summary(path.name, result, out)
            if result.failed:
                status = EXIT_READ_ERROR
        print(f"data directory: {args.data_dir}", file=out)
        return status

    return _with_workspace(args, out, action)


def _list(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        render.track_list(list_tracks(ws), out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _show(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = show_track(ws, args.track_id, params)
        r = view.record
        if args.json:
            out.write(to_json(stored_track_report(view)))
            return EXIT_OK
        render.track_title(f"#{r.id}", view.track, out)
        print(f"  from {r.source_filename}", end="", file=out)
        if r.planned_track_id:
            print(f", follows plan #{r.planned_track_id}", end="", file=out)
        print(file=out)
        render.analysis(view.analysis, r.read_warnings, out, view.dem)
        render.route(view.route, r.id, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _comparison_json(
    ws: Workspace, a: int, b: int, params: AnalysisParams
) -> dict[str, Any]:
    c = compare_tracks(ws, a, b, params)
    return comparison_report(
        stored_track_ref(c.a.id, c.a.source_filename, c.a.planned_track_id),
        stored_track_ref(c.b.id, c.b.source_filename, c.b.planned_track_id),
        c.result,
        c.dem_a,
        c.dem_b,
        plan_against_activity(ws, a, b, params),
    )


def _compare(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        if args.json:
            out.write(to_json(_comparison_json(ws, args.track_a, args.track_b, params)))
            return EXIT_OK
        c = compare_tracks(ws, args.track_a, args.track_b, params)
        render.comparison(c, out)
        render.plan_against_activity(
            plan_against_activity(ws, args.track_a, args.track_b, params), out
        )
        return EXIT_OK

    return _with_workspace(args, out, action)


def _tag_list[T: (Condition, Equipment)](
    value: str | None, kind: type[T]
) -> list[T] | None:
    """'wet,mud' -> [wet, mud]; 'none' -> [] (clear); None -> None (keep)."""
    if value is None:
        return None
    if value.strip().lower() == "none":
        return []
    allowed = {k.value: k for k in kind}
    out = []
    for part in (p.strip().lower() for p in value.split(",")):
        if part not in allowed:
            raise ValueError(f"'{part}' is not one of: {', '.join(allowed)}")
        out.append(allowed[part])
    return out


def _edit(args: argparse.Namespace, out: TextIO) -> int:
    if not (
        args.kind
        or args.elevation_source
        or args.planned_track
        or args.no_planned_track
        or args.effort
        or args.conditions
        or args.equipment
        or args.add_conditions
        or args.add_equipment
        or args.return_way
    ):
        print("error: nothing to change; see alpha edit --help", file=out)
        return EXIT_BAD_PARAMS
    way = (args.return_way or "").strip().lower()
    return_track = int(way) if way.isdigit() else None
    if way and way not in ("same", "none") and return_track is None:
        print(
            f"error: --return takes 'same', 'none', or a track ID, not {way!r}",
            file=out,
        )
        return EXIT_BAD_PARAMS
    try:
        conditions = _tag_list(args.conditions, Condition)
        equipment = _tag_list(args.equipment, Equipment)
        add_conditions = _tag_list(args.add_conditions, Condition) or []
        add_equipment = _tag_list(args.add_equipment, Equipment) or []
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    single_only = (
        args.elevation_source
        or args.planned_track
        or args.no_planned_track
        or args.return_way
    )
    if len(args.track_ids) > 1 and single_only:
        print(
            "error: elevation source, plan links, and the way back are set one "
            "track at a time",
            file=out,
        )
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        if len(args.track_ids) > 1 or add_conditions or add_equipment:
            for edited in edit_tracks(
                ws,
                args.track_ids,
                kind=TrackKind(args.kind) if args.kind else None,
                effort=Effort(args.effort)
                if args.effort not in (None, "none")
                else None,
                clear_effort=args.effort == "none",
                conditions=conditions,
                equipment=equipment,
                add_conditions=add_conditions,
                add_equipment=add_equipment,
            ):
                print(render.record_line(edited), file=out)
            return EXIT_OK
        record = edit_track(
            ws,
            args.track_ids[0],
            kind=TrackKind(args.kind) if args.kind else None,
            elevation_source=(
                ElevationSource(args.elevation_source)
                if args.elevation_source
                else None
            ),
            planned_track_id=args.planned_track,
            clear_planned_track=args.no_planned_track,
            effort=Effort(args.effort) if args.effort not in (None, "none") else None,
            clear_effort=args.effort == "none",
            conditions=conditions,
            equipment=equipment,
            return_way=(
                ReturnWay.PLAN
                if return_track is not None
                else ReturnWay.SAME
                if way == "same"
                else None
            ),
            return_track_id=return_track,
            clear_return=way == "none",
        )
        link = (
            f", follows plan #{record.planned_track_id}"
            if record.planned_track_id
            else ""
        )
        print(
            f"{render.record_line(record)}\n  elevation source "
            f"{record.elevation_source} ({record.elevation_source_inferred_by}){link}",
            file=out,
        )
        if record.return_way is ReturnWay.SAME:
            print("  there and back: the same way back to the start", file=out)
        elif record.return_way is ReturnWay.PLAN:
            print(f"  way back: planned route #{record.return_track_id}", file=out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _assumptions(args: argparse.Namespace) -> DinAssumptions:
    return din_assumptions(
        horizontal_speed_m_h=(
            None
            if args.horizontal_speed_km_h is None
            else args.horizontal_speed_km_h * 1000
        ),
        ascent_rate_m_h=args.ascent_rate_m_h,
        descent_rate_m_h=args.descent_rate_m_h,
        break_s=args.break_min * 60,
        delay_s=args.delay_min * 60,
    )


def _multipliers(text: str) -> tuple[float, ...]:
    try:
        values = tuple(float(part) for part in text.split(",") if part.strip())
    except ValueError as exc:
        raise ValueError(f"invalid --speed-multipliers {text!r}") from exc
    if not values or any(v <= 0 for v in values):
        raise ValueError("--speed-multipliers must be positive numbers")
    return values


def _scenarios(args: argparse.Namespace, out: TextIO) -> int:
    speeds_given = any(
        v is not None
        for v in (
            args.horizontal_speed_km_h,
            args.ascent_rate_m_h,
            args.descent_rate_m_h,
        )
    )
    if args.personal and speeds_given:
        print("error: --personal uses fitted speeds; omit the speed options", file=out)
        return EXIT_BAD_PARAMS
    try:
        params = _params(args)
        assumptions = _assumptions(args)
        multipliers = (
            _multipliers(args.speed_multipliers)
            if args.speed_multipliers is not None
            else None
        )
        baseline_params = BaselineParams(effort=args.effort)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        try:
            if args.personal:
                view = estimate_personal(
                    ws,
                    args.track_id,
                    params,
                    baseline_params,
                    break_s=assumptions.break_s,
                    delay_s=assumptions.delay_s,
                    speed_multipliers=multipliers,
                )
            else:
                view = estimate_duration(
                    ws,
                    args.track_id,
                    assumptions,
                    multipliers or DEFAULT_SPEED_MULTIPLIERS,
                    params,
                )
        except ScenarioInputError as exc:
            print(f"error: track {args.track_id}: {exc}", file=out)
            return EXIT_INVALID
        except BaselineNotFittedError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_INVALID
        day_light = (
            None
            if args.start is None and args.date is None
            else daylight_at_start(ws, args.track_id, args.date)
        )
        if args.json:
            r = view.record
            ref = stored_track_ref(r.id, r.source_filename, r.planned_track_id)
            out.write(
                to_json(
                    scenario_report(
                        ref,
                        view.result,
                        view.observed,
                        view.dem,
                        view.personal,
                        args.start,
                        day_light,
                    )
                )
            )
            return EXIT_OK
        render.scenarios(view, out, args.start, day_light)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _enrich(args: argparse.Namespace, out: TextIO) -> int:
    if args.all and args.json:
        print("error: --json reports one track; use it without --all", file=out)
        return EXIT_BAD_PARAMS
    try:
        params = _params(args)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    key = None if args.offline else opentopography_api_key()
    provider = open_dem(args.dem_dir, args.dataset, key)

    def action(ws: Workspace) -> int:
        if args.all:
            batch = enrich_all(ws, provider, refresh=args.refresh, params=params)
            render.enrich_batch(batch, out)
            return EXIT_UNAVAILABLE if batch.failed else EXIT_OK
        try:
            view = enrich_track(
                ws, args.track_id, provider, refresh=args.refresh, params=params
            )
        except (DemUnavailableError, DemDownloadError) as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        if args.json:
            r = view.record
            ref = stored_track_ref(r.id, r.source_filename, r.planned_track_id)
            out.write(to_json(elevation_check_report(ref, view)))
            return EXIT_OK
        render.elevation(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _baseline(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
        baseline_params = BaselineParams(
            min_groups=args.min_routes,
            split_min_groups=args.min_routes_split,
            effort=args.effort,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = personal_baseline(ws, params, baseline_params)
        if args.json:
            out.write(to_json(baseline_report(view)))
        else:
            render.baseline(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _progress(args: argparse.Namespace, out: TextIO) -> int:
    try:
        params = _params(args)
        baseline_params = BaselineParams(effort=args.effort)
        progress_params = ProgressParams(min_climb_gain_m=args.min_climb_gain_m)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        view = progress(ws, params, baseline_params, progress_params)
        if args.json:
            out.write(to_json(progress_report(view)))
        else:
            render.progress(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _get_tiles(args: argparse.Namespace, out: TextIO) -> int:
    data = _read(args.metalink, out)
    if data is None:
        return EXIT_READ_ERROR

    def action(ws: Workspace) -> int:
        try:
            plan = plan_tiles(
                ws,
                args.dem_dir,
                data,
                args.dataset,
                for_tracks=args.for_tracks,
            )
        except MetalinkError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_INVALID
        render.tile_plan(plan, out)
        if plan.to_download == 0:
            return EXIT_OK
        if not args.yes:
            print("Nothing downloaded yet. Repeat with --yes to download.", file=out)
            return EXIT_OK

        def progress(i: int, n: int, name: str) -> None:
            print(f"  [{i}/{n}] {name}", file=out, flush=True)

        try:
            result = get_tiles(plan, progress=progress)
        except (DemDownloadError, MetalinkError) as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        print(
            f"Downloaded {len(result.downloaded)} tile(s) to {plan.directory}. "
            f"Next: alpha enrich --all --dataset {plan.dataset.id}",
            file=out,
        )
        return EXIT_OK

    return _with_workspace(args, out, action)


def _get_osm(args: argparse.Namespace, out: TextIO) -> int:
    plan = offline_osm_plan(args.base_dir)
    render.osm_plan(plan, out)
    if not plan.boxes:
        print("No stored tracks: import some first.", file=out)
        return EXIT_OK
    if not args.yes:
        print("Nothing contacted or downloaded yet. Repeat with --yes.", file=out)
        return EXIT_OK

    def on_plan(result: OsmResult) -> None:
        render.osm_download(result, args.max_mb, out)

    def download(url: str, directory: Path) -> tuple[Path, str]:
        name = url.rsplit("/", 1)[-1]
        print(f"  downloading {name} ...", file=out, flush=True)
        return osm_download(url, directory)

    try:
        result = fetch_osm(
            args.base_dir,
            plan,
            osm_index,
            osm_file_size,
            download,
            int(args.max_mb * 1e6),
            tuple(r for r in args.regions.split(",") if r),
            on_plan,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    except OsmDownloadError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_UNAVAILABLE
    if not result.downloaded:
        print(
            f"Not downloaded: larger than --max-mb {args.max_mb:g}. Name smaller "
            "regions with --regions, or raise --max-mb.",
            file=out,
        )
        return EXIT_INVALID
    print(
        f"Kept {result.ways} mapped ways ({result.segments} segments) near your "
        "tracks. Next: alpha paths ID",
        file=out,
    )
    return EXIT_OK


def _paths(args: argparse.Namespace, out: TextIO) -> int:
    if len(args.track_ids) > 2:
        print("error: 'paths' takes one track ID, or two (A B)", file=out)
        return EXIT_BAD_PARAMS
    try:
        params = _params(args)
        path_params = PathParams(max_distance_m=args.max_distance_m)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    if len(args.track_ids) == 2:
        return _paths_comparison(args, params, path_params, out)

    def action(ws: Workspace) -> int:
        try:
            view = path_view(ws, args.base_dir, args.track_ids[0], params, path_params)
        except OsmDataMissingError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        if args.json:
            r = view.record
            out.write(
                to_json(
                    path_report(
                        stored_track_ref(r.id, r.source_filename, r.planned_track_id),
                        view,
                    )
                )
            )
        else:
            render.paths(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _paths_comparison(
    args: argparse.Namespace,
    params: AnalysisParams,
    path_params: PathParams,
    out: TextIO,
) -> int:
    a, b = args.track_ids

    def action(ws: Workspace) -> int:
        try:
            view = path_comparison(ws, args.base_dir, a, b, params, path_params)
        except OsmDataMissingError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        if args.json:
            ra, rb = view.a.record, view.b.record
            out.write(
                to_json(
                    path_comparison_report(
                        stored_track_ref(
                            ra.id, ra.source_filename, ra.planned_track_id
                        ),
                        stored_track_ref(
                            rb.id, rb.source_filename, rb.planned_track_id
                        ),
                        view,
                    )
                )
            )
        else:
            render.path_comparison(view, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _get_map(args: argparse.Namespace, out: TextIO) -> int:
    try:
        offline = offline_plan(args.base_dir, args.margin_km * 1000, args.max_zoom)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS
    render.map_plan(offline, out)
    if not offline.boxes:
        print("No stored tracks: import some first.", file=out)
        return EXIT_OK
    if not args.yes:
        print("Nothing contacted or downloaded yet. Repeat with --yes.", file=out)
        return EXIT_OK

    def on_plan(p: BasemapResult) -> None:
        render.map_download(p, args.max_mb, out)

    def progress(done: int, total: int) -> None:
        print(f"  {done / 1e6:6.1f} / {total / 1e6:.1f} MB", file=out, flush=True)

    try:
        result = fetch_basemap(
            args.base_dir,
            offline,
            date.today(),
            latest_build,
            build_ranges,
            int(args.max_mb * 1e6),
            on_plan,
            progress,
        )
    except ExtractError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_UNAVAILABLE
    if result.path is None:
        print(
            f"Not downloaded: larger than --max-mb {args.max_mb:g}. Use a smaller "
            "--margin-km or --max-zoom, or a higher --max-mb.",
            file=out,
        )
        return EXIT_INVALID
    print(f"Wrote {result.path}. Reload the page to see the map.", file=out)
    return EXIT_OK


def _explain(args: argparse.Namespace, out: TextIO) -> int:
    needed = {
        "track": 1,
        "scenarios": 1,
        "elevation": 1,
        "paths": 1,
        "comparison": 2,
        "baseline": 0,
    }
    if len(args.track_ids) != needed[args.topic]:
        what = {0: "no track ID", 1: "one track ID", 2: "two track IDs (A B)"}
        print(
            f"error: 'explain {args.topic}' needs {what[needed[args.topic]]}",
            file=out,
        )
        return EXIT_BAD_PARAMS
    args.track_id = args.track_ids[0] if args.track_ids else None
    try:
        params = _params(args)
        baseline_params = BaselineParams(effort=args.effort)
    except ValueError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_BAD_PARAMS

    def action(ws: Workspace) -> int:
        try:
            report = _report_for(args, ws, params, baseline_params)
        except (ScenarioInputError, BaselineNotFittedError) as exc:
            print(f"error: {exc}", file=out)
            return EXIT_INVALID
        except OsmDataMissingError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_UNAVAILABLE
        rewriter = OllamaRewriter(args.model) if args.llm else None
        explanation = explain(
            args.topic, report, rewriter, model=args.model, language=args.language
        )
        notes = rewriter.notes if rewriter is not None else []
        if args.json:
            out.write(to_json(explanation_report(explanation, notes)))
        else:
            render.explanation(explanation, notes, out)
        return EXIT_OK

    return _with_workspace(args, out, action)


def _report_for(
    args: argparse.Namespace,
    ws: Workspace,
    params: AnalysisParams,
    baseline_params: BaselineParams,
) -> dict[str, Any]:
    """The same JSON report the matching command prints with --json."""
    if args.topic == "baseline":
        return baseline_report(personal_baseline(ws, params, baseline_params))
    if args.topic == "comparison":
        a, b = args.track_ids
        try:
            compared = path_comparison(ws, args.base_dir, a, b, params)
            ra, rb = compared.a.record, compared.b.record
            paths: dict[str, Any] | None = path_comparison_report(
                stored_track_ref(ra.id, ra.source_filename, ra.planned_track_id),
                stored_track_ref(rb.id, rb.source_filename, rb.planned_track_id),
                compared,
            )
        except OsmDataMissingError:
            paths = None  # explained without path type and surface
        return comparison_explanation_input(
            _comparison_json(ws, a, b, params), paths, track_records(ws, a, b)
        )
    if args.topic == "track":
        return track_explanation_input(show_track(ws, args.track_id, params))
    if args.topic == "paths":
        paths_view = path_view(ws, args.base_dir, args.track_id, params)
        pr = paths_view.record
        return path_report(
            stored_track_ref(pr.id, pr.source_filename, pr.planned_track_id),
            paths_view,
        )
    if args.topic == "elevation":
        view = elevation_check(ws, args.track_id, args.dataset, params)
        r = view.record
        return elevation_check_report(
            stored_track_ref(r.id, r.source_filename, r.planned_track_id), view
        )
    if args.personal:
        sv = estimate_personal(
            ws, args.track_id, params, baseline_params, break_s=args.break_min * 60
        )
    else:
        sv = estimate_duration(
            ws,
            args.track_id,
            din_assumptions(break_s=args.break_min * 60),
            DEFAULT_SPEED_MULTIPLIERS,
            params,
        )
    r = sv.record
    return scenario_report(
        stored_track_ref(r.id, r.source_filename, r.planned_track_id),
        sv.result,
        sv.observed,
        sv.dem,
        sv.personal,
    )


def _trip(args: argparse.Namespace, out: TextIO) -> int:
    a = args.trip_action
    params = None
    if a == "show":
        try:
            params = _params(args)
        except ValueError as exc:
            print(f"error: {exc}", file=out)
            return EXIT_BAD_PARAMS
    if a == "delete" and not args.yes:
        print(
            f"Would delete trip #{args.trip_id} and its days; the tracks stay. "
            "Add --yes to delete it.",
            file=out,
        )
        return EXIT_OK

    def action(ws: Workspace) -> int:
        if a == "list":
            trips = list_trips(ws)
            if args.json:
                out.write(to_json(trips_report(trips)))
            else:
                render.trip_list(trips, out)
            return EXIT_OK
        if a == "show":
            try:
                view = trip_view(
                    ws,
                    args.trip_id,
                    params,
                    personal=args.personal,
                    baseline_params=BaselineParams(effort=args.effort),
                )
            except BaselineNotFittedError as exc:
                print(f"error: {exc}", file=out)
                return EXIT_INVALID
            if args.json:
                out.write(to_json(trip_report(view)))
            else:
                render.trip(view, out)
            return EXIT_OK
        if a == "create":
            trip = create_trip(ws, args.name, args.first_date)
        elif a == "edit":
            trip = edit_trip(
                ws,
                args.trip_id,
                name=args.name,
                first_date=args.first_date,
                clear_first_date=args.clear_first_date,
            )
        elif a == "delete":
            delete_trip(ws, args.trip_id)
            print(f"Deleted trip #{args.trip_id}; its tracks stay.", file=out)
            return EXIT_OK
        elif a == "add":
            trip = add_day(
                ws,
                args.trip_id,
                planned_track_id=args.plan,
                activity_track_id=args.activity,
                start_s=args.start,
                position=args.at,
            )
        elif a == "day":
            trip = edit_day(
                ws,
                args.trip_id,
                args.position,
                planned_track_id=args.plan,
                clear_plan=args.no_plan,
                activity_track_id=args.activity,
                clear_activity=args.no_activity,
                start_s=args.start,
                clear_start=args.no_start,
            )
        elif a == "move":
            trip = move_day(ws, args.trip_id, args.position, args.to)
        else:
            trip = remove_day(ws, args.trip_id, args.position)
        render.trip_list([trip], out)
        return EXIT_OK

    try:
        return _with_workspace(args, out, action)
    except (TripNotFoundError, TripDayNotFoundError) as exc:
        print(f"error: {exc}", file=out)
        return EXIT_NOT_FOUND


def _profile(args: argparse.Namespace, out: TextIO) -> int:
    try:
        if args.profile_action == "create":
            created = create_profile(args.base_dir, args.name, synthetic=args.synthetic)
            kind = "synthetic" if created.synthetic else "personal"
            print(
                f"created {kind} profile {created.name}: {created.data_dir}", file=out
            )
            print(f"use it with: alpha --profile {created.name} ...", file=out)
            return EXIT_OK
        for profile in list_profiles(args.base_dir):
            kind = "synthetic" if profile.synthetic else "personal"
            print(f"{profile.name:<16}{kind:<11}{profile.data_dir}", file=out)
        return EXIT_OK
    except ProfileError as exc:
        print(f"error: {exc}", file=out)
        return EXIT_INVALID


def _serve(args: argparse.Namespace, out: TextIO) -> int:
    from alpha.api.server import run  # imported lazily: FastAPI is only needed here

    profile = args.profile_info
    print(
        f"ALPHA on http://{args.host}:{args.port}  (profile: {profile.name}"
        f"{', synthetic data' if profile.synthetic else ''}; data: {args.data_dir})",
        file=out,
    )
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print(
            "warning: listening beyond this computer; the API has no authentication",
            file=out,
        )
    key = opentopography_api_key()
    print(
        "DEM downloads: "
        + (
            "enabled (OpenTopography key found; only on explicit request)"
            if key
            else "disabled (no OPENTOPOGRAPHY_API_KEY; cached tiles only)"
        ),
        file=out,
    )
    run(args.base_dir, args.host, args.port, key, args.llm_model, profile.name)
    return EXIT_OK


def _delete(args: argparse.Namespace, out: TextIO) -> int:
    def action(ws: Workspace) -> int:
        plan = delete_source_of_track(ws, args.track_id, confirm=args.yes)
        verb = "Deleted" if plan.deleted else "Would delete"
        print(
            f"{verb} {plan.source_filename} with {len(plan.tracks)} track(s):", file=out
        )
        for record in plan.tracks:
            print(f"  {render.record_line(record)}", file=out)
        if not plan.deleted:
            print("Nothing deleted. Repeat with --yes to delete.", file=out)
        return EXIT_OK

    return _with_workspace(args, out, action)
