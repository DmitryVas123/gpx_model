"""Use cases for stored tracks (ARCHITECTURE.md §6).

Each use case owns its transaction. Analyses are cached per
(track, algorithm version, params hash) and computed on demand when missing.
"""

import hashlib
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from alpha.domain.analysis import (
    ALGORITHM_VERSION,
    Analysis,
    AnalysisParams,
    TrackSummary,
    analyse,
    dem_dataset_of,
    params_hash,
)
from alpha.domain.comparison import ComparisonResult, compare
from alpha.domain.geometry import TrackGeometry, track_geometry
from alpha.domain.profile import cumulative_distance_m, profile_preview
from alpha.domain.reference_elevation import with_elevation
from alpha.domain.route import (
    JoinedRoute,
    end_to_start_m,
    reversed_track,
    there_and_back,
    with_way_back,
)
from alpha.domain.track import (
    Condition,
    Effort,
    ElevationSource,
    Equipment,
    ReturnWay,
    Track,
    TrackKind,
)
from alpha.fit import reader as fit_reader
from alpha.gpx.reader import (
    PARSER_NAME,
    PARSER_VERSION,
    GpxDocument,
    GpxReadError,
    ReadErrorCode,
    read_gpx,
)
from alpha.persistence import (
    Database,
    DemProfileRecord,
    FileStore,
    NewSourceFile,
    NewTrack,
    Repository,
    SourceFileRecord,
    TrackRecord,
)

DATABASE_FILENAME = "alpha.db"
# Way back (Phase 15, ADR-035). A second plan must start or end within this
# straight-line distance of the route's end: the gap is not walked in the
# estimate, so a larger one would hide part of the hike.
MAX_RETURN_GAP_M = 1000.0
# A joined route that ends this close to its start ends "back at the start".
BACK_AT_START_M = 200.0


class TrackNotFoundError(Exception):
    def __init__(self, track_id: int) -> None:
        super().__init__(f"no track with id {track_id}")
        self.track_id = track_id


class InvalidEditError(Exception):
    pass


class DemProfileMissingError(Exception):
    """An analysis asked for DEM elevation the track does not have yet."""

    def __init__(self, track_id: int, dataset_id: str) -> None:
        super().__init__(
            f"track {track_id} has no {dataset_id} elevation yet; run "
            f"'alpha enrich {track_id} --dataset {dataset_id}' first"
        )
        self.track_id = track_id
        self.dataset_id = dataset_id


class Workspace:
    """A data directory: ``alpha.db`` plus ``files/`` with the original GPX files.

    ``synthetic``: the directory belongs to a synthetic profile (ADR-021), so
    personal fits may use generated activities and label their outputs.
    """

    def __init__(self, root: Path, *, synthetic: bool = False) -> None:
        self.root = root
        self.synthetic = synthetic
        self.db = Database(root / DATABASE_FILENAME)
        self.files = FileStore(root)

    def close(self) -> None:
        self.db.close()


# --- import ---------------------------------------------------------------------


@dataclass(frozen=True)
class LikelyDuplicate:
    """A new track that looks like one already stored: the same hike,
    exported twice (e.g. from the watch and from an app). Only flagged."""

    track_id: int
    of_track_id: int
    start_difference_s: float
    length_difference: float  # relative, |a - b| / max(a, b)


# A likely duplicate starts within this many seconds of a stored track and
# its length differs by at most this share (Phase 13.1). Import heuristics,
# not analysis parameters: they change no calculated value.
DUPLICATE_MAX_START_S = 120.0
DUPLICATE_MAX_LENGTH_DIFFERENCE = 0.03


@dataclass(frozen=True)
class ImportOutcome:
    source: SourceFileRecord
    created: bool  # False: identical bytes were already imported
    tracks: tuple[TrackRecord, ...]
    likely_duplicates: tuple[LikelyDuplicate, ...] = ()


def likely_duplicates(
    repo: Repository, track_ids: Sequence[int], params: AnalysisParams
) -> tuple[LikelyDuplicate, ...]:
    """Stored tracks that start at about the same time and have about the
    same length as the given ones (never compared with each other twice)."""
    summaries = repo.summaries(ALGORITHM_VERSION, params_hash(params))
    records = {r.id: r for r in repo.list_tracks()}
    # An edited kind drops the cached analysis: compute what is missing.
    for r in records.values():
        if r.started_at_utc is not None and r.id not in summaries:
            with suppress(DemProfileMissingError):
                summaries[r.id] = analysis_for(repo, r.id, params)[1].summary
    found: list[LikelyDuplicate] = []
    for track_id in track_ids:
        new = records.get(track_id)
        new_summary = summaries.get(track_id)
        if new is None or new.started_at_utc is None or new_summary is None:
            continue
        for other in records.values():
            other_summary = summaries.get(other.id)
            if (
                (other.id in track_ids and other.id >= track_id)
                or other.started_at_utc is None
                or other_summary is None
            ):
                continue
            start = abs((new.started_at_utc - other.started_at_utc).total_seconds())
            a, b = new_summary.distance_m, other_summary.distance_m
            length = abs(a - b) / max(a, b) if max(a, b) > 0 else 0.0
            if (
                start <= DUPLICATE_MAX_START_S
                and length <= DUPLICATE_MAX_LENGTH_DIFFERENCE
            ):
                found.append(LikelyDuplicate(track_id, other.id, start, length))
    return tuple(found)


@dataclass(frozen=True)
class SourceRead:
    document: GpxDocument
    parser_name: str
    parser_version: str
    suffix: str  # of the stored original: ".gpx" or ".fit"


def read_source(data: bytes, file_name: str = "") -> SourceRead:
    """GPX or FIT bytes, told apart by the FIT header. The name only makes the
    error clearer: a ".fit" file without a FIT header is not read as GPX.
    Raises ``GpxReadError`` if the file cannot be read."""
    if file_name.lower().endswith(".fit") and data and not fit_reader.is_fit(data):
        raise GpxReadError(
            ReadErrorCode.INVALID_FIT, "The file has no FIT header: not a FIT file."
        )
    if fit_reader.is_fit(data):
        return SourceRead(
            fit_reader.read_fit(data),
            fit_reader.PARSER_NAME,
            fit_reader.PARSER_VERSION,
            ".fit",
        )
    return SourceRead(read_gpx(data), PARSER_NAME, PARSER_VERSION, ".gpx")


def import_file(
    ws: Workspace, file_name: str, data: bytes, params: AnalysisParams | None = None
) -> ImportOutcome:
    """Import GPX or FIT bytes. Idempotent: the same bytes are stored only once.

    Raises ``GpxReadError`` before anything is written if the file is unreadable.
    The original is copied to the file store first; if the database transaction
    then fails, a newly written copy is removed again.
    """
    sha = hashlib.sha256(data).hexdigest()
    with ws.db.transaction() as repo:
        existing = repo.find_source_file(sha)
        if existing is not None:
            return ImportOutcome(existing, False, _records(repo, existing.track_ids))

    read = read_source(data, file_name)
    doc = read.document
    stored_path, written = ws.files.put(sha, data, read.suffix)
    try:
        with ws.db.transaction() as repo:
            source = repo.add_source_file(
                NewSourceFile(
                    sha256=sha,
                    original_filename=file_name,
                    stored_path=stored_path,
                    size_bytes=len(data),
                    creator=doc.creator,
                    gpx_version=doc.gpx_version,
                    waypoint_count=doc.waypoint_count,
                    parser_name=read.parser_name,
                    parser_version=read.parser_version,
                    warnings=doc.warnings,
                ),
                [
                    NewTrack(
                        str(t.element), t.index_in_element, t.track, t.read_warnings
                    )
                    for t in doc.tracks
                ],
            )
            for track_id, source_track in zip(
                source.track_ids, doc.tracks, strict=True
            ):
                repo.save_analysis(track_id, analyse(source_track.track, params))
            tracks = _records(repo, source.track_ids)
            duplicates = likely_duplicates(
                repo, source.track_ids, params or AnalysisParams()
            )
    except BaseException:
        if written:
            ws.files.delete(stored_path)
        raise
    return ImportOutcome(source, True, tracks, duplicates)


def _records(repo: Repository, track_ids: tuple[int, ...]) -> tuple[TrackRecord, ...]:
    return tuple(require_track(repo, track_id) for track_id in track_ids)


def track_records(ws: Workspace, *track_ids: int) -> tuple[TrackRecord, ...]:
    """Stored metadata of the given tracks, in that order."""
    with ws.db.transaction() as repo:
        return _records(repo, track_ids)


def require_track(repo: Repository, track_id: int) -> TrackRecord:
    record = repo.get_track(track_id)
    if record is None:
        raise TrackNotFoundError(track_id)
    return record


# --- reading ----------------------------------------------------------------------


def dem_profile_for(
    repo: Repository, track_id: int, params: AnalysisParams
) -> DemProfileRecord | None:
    """The stored DEM profile ``params.elevation`` asks for, or ``None`` for
    recorded elevation. Raises ``DemProfileMissingError`` if it is not stored."""
    dataset_id = dem_dataset_of(params.elevation)
    if dataset_id is None:
        return None
    profile = repo.get_dem_profile(track_id, dataset_id)
    if profile is None:
        raise DemProfileMissingError(track_id, dataset_id)
    return profile


def stored_series(repo: Repository, track_id: int, params: AnalysisParams) -> Track:
    """The stored track alone, with the elevation series ``params.elevation``
    selects. The stored recorded elevation itself is never modified."""
    track = repo.load_track(track_id)
    profile = dem_profile_for(repo, track_id, params)
    return track if profile is None else with_elevation(track, profile.elevation_m)


def joined_route(
    repo: Repository, record: TrackRecord, params: AnalysisParams | None
) -> JoinedRoute | None:
    """A planned route followed by its way back (Phase 15, ADR-035), or None
    without one. ``params`` selects the elevation series of both legs (no
    fallback: a DEM series needs a DEM profile of both); None reads the
    recorded points (for the map and the GPX export)."""
    if record.kind is not TrackKind.PLANNED or record.return_way is None:
        return None

    def load(track_id: int) -> Track:
        if params is None:
            return repo.load_track(track_id)
        return stored_series(repo, track_id, params)

    route = load(record.id)
    if record.return_way is ReturnWay.SAME:
        return there_and_back(route)
    if record.return_track_id is None:
        return None
    return with_way_back(route, load(record.return_track_id))


def track_for_analysis(
    repo: Repository, track_id: int, params: AnalysisParams
) -> Track:
    """What is analysed: the stored track with the selected elevation series,
    followed by its way back when the user set one (Phase 15)."""
    joined = joined_route(repo, require_track(repo, track_id), params)
    return joined.track if joined else stored_series(repo, track_id, params)


def route_track(repo: Repository, track_id: int) -> Track:
    """The recorded points as walked: with the way back, for the map and the
    GPX export (their distances match the analysis's profile)."""
    joined = joined_route(repo, require_track(repo, track_id), None)
    return joined.track if joined else repo.load_track(track_id)


def timeline_marks(
    repo: Repository, record: TrackRecord, params: AnalysisParams
) -> tuple[tuple[float, str], ...]:
    """Extra timeline points of a route with a way back: the turnaround and,
    when the end lies near the start, "back" (distances on the profile)."""
    joined = joined_route(repo, record, params)
    if joined is None:
        return ()
    d = cumulative_distance_m(joined.track, params.distance_min_step_m)
    marks = [(float(d[joined.turnaround_index]), "turnaround")]
    if joined.end_to_start_m <= BACK_AT_START_M:
        marks.append((float(d[-1]), "back"))
    return tuple(marks)


def analysis_for(
    repo: Repository, track_id: int, params: AnalysisParams
) -> tuple[Track, Analysis]:
    track = track_for_analysis(repo, track_id, params)
    cached = repo.get_analysis(track_id, ALGORITHM_VERSION, params_hash(params))
    if cached is not None:
        return track, cached
    analysis = analyse(track, params)
    repo.save_analysis(track_id, analysis)
    return track, analysis


@dataclass(frozen=True)
class TrackListItem:
    record: TrackRecord
    summary: TrackSummary
    dem_datasets: tuple[str, ...] = ()  # stored DEM profiles (ADR-012)


def list_tracks(
    ws: Workspace, params: AnalysisParams | None = None
) -> list[TrackListItem]:
    """All tracks with their summary; missing analyses are computed and cached."""
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        summaries = repo.summaries(ALGORITHM_VERSION, params_hash(p))
        dems = repo.dem_datasets_by_track()
        items = []
        for record in repo.list_tracks():
            summary = summaries.get(record.id)
            if summary is None:
                summary = analysis_for(repo, record.id, p)[1].summary
            items.append(TrackListItem(record, summary, dems.get(record.id, ())))
    return items


@dataclass(frozen=True)
class RouteLeg:
    """One leg of a route with a way back, analysed alone in the direction
    walked (Phase 15)."""

    track_id: int
    reversed: bool
    summary: TrackSummary


@dataclass(frozen=True)
class RouteInfo:
    """A planned route's way back (Phase 15, ADR-035). Distances only, never
    coordinates."""

    return_way: ReturnWay | None
    return_track_id: int | None
    end_to_start_m: float | None  # straight line, of the route as analysed
    turnaround_distance_m: float | None = None  # along the profile
    back_reversed: bool = False  # the way back runs against its own direction
    gap_m: float | None = None  # between the legs, not counted
    legs: tuple[RouteLeg, ...] = ()  # empty without a way back


def route_info(
    repo: Repository, record: TrackRecord, params: AnalysisParams, track: Track
) -> RouteInfo | None:
    """For a planned route: its way back and each leg's own values. ``track``
    is the analysed track (from ``analysis_for``)."""
    if record.kind is not TrackKind.PLANNED:
        return None
    joined = joined_route(repo, record, params)
    if joined is None:
        return RouteInfo(None, None, end_to_start_m(track))
    d = cumulative_distance_m(joined.track, params.distance_min_step_m)
    out = stored_series(repo, record.id, params)
    if record.return_way is ReturnWay.SAME:
        back_id, back = record.id, out
    else:
        back_id = record.return_track_id or record.id
        back = stored_series(repo, back_id, params)
    if joined.back_reversed:
        back = reversed_track(back)
    legs = (
        RouteLeg(record.id, False, analyse(out, params).summary),
        RouteLeg(back_id, joined.back_reversed, analyse(back, params).summary),
    )
    return RouteInfo(
        record.return_way,
        record.return_track_id,
        joined.end_to_start_m,
        float(d[joined.turnaround_index]),
        joined.back_reversed,
        joined.gap_m,
        legs,
    )


@dataclass(frozen=True)
class TrackView:
    record: TrackRecord
    track: Track
    analysis: Analysis
    dem: DemProfileRecord | None  # provenance when DEM elevation was used
    route: RouteInfo | None = None  # planned routes (Phase 15)


def show_track(
    ws: Workspace, track_id: int, params: AnalysisParams | None = None
) -> TrackView:
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        p = params or AnalysisParams()
        track, analysis = analysis_for(repo, track_id, p)
        dem = dem_profile_for(repo, track_id, p)
        route = route_info(repo, record, p, track)
    return TrackView(record, track, analysis, dem, route)


@dataclass(frozen=True)
class GeometryView:
    record: TrackRecord
    geometry: TrackGeometry


def geometry_of(
    ws: Workspace, track_id: int, params: AnalysisParams, tolerance_m: float
) -> GeometryView:
    """Simplified coordinates for the map (ADR-022). Distances use the
    params' jitter filter, so they match the track's profile."""
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        track = route_track(repo, track_id)  # with the way back (Phase 15)
    return GeometryView(
        record, track_geometry(track, tolerance_m, params.distance_min_step_m)
    )


@dataclass(frozen=True)
class TrackComparison:
    a: TrackRecord
    b: TrackRecord
    result: ComparisonResult
    dem_a: DemProfileRecord | None
    dem_b: DemProfileRecord | None


def compare_tracks(
    ws: Workspace, track_a: int, track_b: int, params: AnalysisParams | None = None
) -> TrackComparison:
    """Compare B against A under one parameter set (both analysed alike)."""
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        record_a, record_b = require_track(repo, track_a), require_track(repo, track_b)
        t_a, a_a = analysis_for(repo, track_a, p)
        t_b, a_b = analysis_for(repo, track_b, p)
        dem_a, dem_b = (
            dem_profile_for(repo, track_a, p),
            dem_profile_for(repo, track_b, p),
        )
    return TrackComparison(
        record_a, record_b, compare(t_a, a_a, t_b, a_b), dem_a, dem_b
    )


# --- editing ------------------------------------------------------------------------


def edit_track(
    ws: Workspace,
    track_id: int,
    *,
    kind: TrackKind | None = None,
    elevation_source: ElevationSource | None = None,
    planned_track_id: int | None = None,
    clear_planned_track: bool = False,
    effort: Effort | None = None,
    clear_effort: bool = False,
    conditions: Sequence[Condition] | None = None,
    equipment: Sequence[Equipment] | None = None,
    return_way: ReturnWay | None = None,
    return_track_id: int | None = None,
    clear_return: bool = False,
) -> TrackRecord:
    """Record user corrections and annotations (effort, ADR-018; conditions
    and equipment, Phase 12: a sequence replaces them, an empty one clears
    them, None keeps them). Values set here are marked ``inferred_by=user``.

    Linking requires this track to be an activity and the target a planned
    route (after applying ``kind``). Cached analyses are dropped when kind or
    elevation source change, because their warnings mention the old values.

    The way back (Phase 15, ADR-035) applies to planned routes: the same way
    reversed, or another planned route (``return_track_id``) starting or
    ending within ``MAX_RETURN_GAP_M`` of this route's end. Changing it drops
    the cached analyses; a track that stops being a plan loses its way back,
    and so do the plans that came back by it.
    """
    if planned_track_id is not None and clear_planned_track:
        raise InvalidEditError("cannot set and clear the planned track at once")
    if effort is not None and clear_effort:
        raise InvalidEditError("cannot set and clear the effort at once")
    if return_way is not None and clear_return:
        raise InvalidEditError("cannot set and clear the way back at once")
    if (return_way is ReturnWay.PLAN) != (return_track_id is not None):
        raise InvalidEditError(
            "a way back by another plan needs its track id, and only it"
        )
    if elevation_source is ElevationSource.DEM_ENRICHED:
        raise InvalidEditError(
            "'dem_enriched' is set by ALPHA for sampled DEM series; use "
            "'alpha enrich' and --elevation dem:<dataset> instead"
        )
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        new_kind = kind or record.kind
        if planned_track_id is not None:
            if planned_track_id == track_id:
                raise InvalidEditError("a track cannot be linked to itself")
            target = require_track(repo, planned_track_id)
            if target.kind is not TrackKind.PLANNED:
                raise InvalidEditError(
                    f"track {planned_track_id} is '{target.kind}', not 'planned'; "
                    "set its kind first"
                )
            if new_kind is not TrackKind.ACTIVITY:
                raise InvalidEditError(
                    f"track {track_id} is '{new_kind}'; only activities can be "
                    "linked to a planned route"
                )
        if kind is TrackKind.PLANNED and record.planned_track_id is not None:
            clear_planned_track = True  # a plan does not follow another plan
        if effort is not None and new_kind is not TrackKind.ACTIVITY:
            raise InvalidEditError(
                f"track {track_id} is '{new_kind}'; effort applies to activities"
            )
        if (conditions or equipment) and new_kind is not TrackKind.ACTIVITY:
            raise InvalidEditError(
                f"track {track_id} is '{new_kind}'; conditions and equipment "
                "apply to activities"
            )
        if return_way is not None:
            _check_way_back(repo, track_id, new_kind, return_way, return_track_id)
        dropped: list[int] = []
        if new_kind is not TrackKind.PLANNED:
            clear_return = clear_return or record.return_way is not None
            dropped = repo.plans_returning_via([track_id])
        repo.update_track(
            track_id,
            kind=kind,
            elevation_source=elevation_source,
            planned_track_id=planned_track_id,
            clear_planned_track=clear_planned_track,
            effort=effort,
            clear_effort=clear_effort,
            conditions=conditions,
            equipment=equipment,
            return_way=return_way,
            return_track_id=return_track_id,
            clear_return=clear_return,
        )
        for plan in dropped:
            repo.update_track(plan, clear_return=True)
            repo.delete_analyses(plan)
        changed_way = return_way is not None or clear_return
        if kind is not None or elevation_source is not None or changed_way:
            repo.delete_analyses(track_id)
        return require_track(repo, track_id)


def _check_way_back(
    repo: Repository,
    track_id: int,
    kind: TrackKind,
    way: ReturnWay,
    return_track_id: int | None,
) -> None:
    if kind is not TrackKind.PLANNED:
        raise InvalidEditError(
            f"track {track_id} is '{kind}'; a way back applies to planned routes"
        )
    route = repo.load_track(track_id)
    if route.point_count < 2:
        raise InvalidEditError(f"track {track_id} has fewer than two points")
    if way is ReturnWay.SAME or return_track_id is None:
        return
    if return_track_id == track_id:
        raise InvalidEditError(
            "for the same way back use 'same', not the route's own id"
        )
    back = require_track(repo, return_track_id)
    if back.kind is not TrackKind.PLANNED:
        raise InvalidEditError(
            f"track {return_track_id} is '{back.kind}', not 'planned'; the way "
            "back must be a planned route"
        )
    back_track = repo.load_track(return_track_id)
    if back_track.point_count < 2:
        raise InvalidEditError(f"track {return_track_id} has fewer than two points")
    gap = with_way_back(route, back_track).gap_m
    if gap > MAX_RETURN_GAP_M:
        raise InvalidEditError(
            f"track {return_track_id} starts and ends more than "
            f"{MAX_RETURN_GAP_M:.0f} m from the end of track {track_id} "
            f"(nearest {gap:.0f} m); choose a plan that continues from there"
        )


def edit_tracks(
    ws: Workspace,
    track_ids: Sequence[int],
    *,
    kind: TrackKind | None = None,
    effort: Effort | None = None,
    clear_effort: bool = False,
    conditions: Sequence[Condition] | None = None,
    equipment: Sequence[Equipment] | None = None,
    add_conditions: Sequence[Condition] = (),
    add_equipment: Sequence[Equipment] = (),
) -> tuple[TrackRecord, ...]:
    """The same edit for several tracks (Phase 13.4). Every track is checked
    first, so an edit that does not fit one of them changes none.
    ``add_conditions`` / ``add_equipment`` keep the notes a track has and add
    these; ``conditions`` / ``equipment`` replace them, as in ``edit_track``."""
    ids = list(dict.fromkeys(track_ids))
    if not ids:
        raise InvalidEditError("no tracks to edit")
    with ws.db.transaction() as repo:
        records = [require_track(repo, i) for i in ids]
    notes = (
        effort is not None
        or bool(conditions)
        or bool(equipment)
        or bool(add_conditions)
        or bool(add_equipment)
    )
    if notes:
        wrong = [r.id for r in records if (kind or r.kind) is not TrackKind.ACTIVITY]
        if wrong:
            raise InvalidEditError(
                f"not activities: {', '.join(f'#{i}' for i in wrong)}; effort, "
                "conditions, and equipment apply to activities (nothing changed)"
            )
    edited = []
    for r in records:
        new_conditions = conditions
        if add_conditions:
            base = r.conditions if conditions is None else conditions
            new_conditions = [*base, *add_conditions]
        new_equipment = equipment
        if add_equipment:
            base_e = r.equipment if equipment is None else equipment
            new_equipment = [*base_e, *add_equipment]
        edited.append(
            edit_track(
                ws,
                r.id,
                kind=kind,
                effort=effort,
                clear_effort=clear_effort,
                conditions=new_conditions,
                equipment=new_equipment,
            )
        )
    return tuple(edited)


# --- deleting -----------------------------------------------------------------------


@dataclass(frozen=True)
class DeletionPlan:
    source_file_id: int
    source_filename: str
    stored_path: str
    tracks: tuple[TrackRecord, ...]
    deleted: bool


def delete_source_of_track(
    ws: Workspace, track_id: int, *, confirm: bool
) -> DeletionPlan:
    """Delete the whole source file that contains ``track_id``: every track from
    it, their points and analyses, and the stored GPX copy. Links from other
    activities to these tracks are cleared. Without ``confirm`` nothing is
    deleted and the plan is returned for display."""
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        source = repo.get_source_file(record.source_file_id)
        plan = DeletionPlan(
            source_file_id=source.id,
            source_filename=source.original_filename,
            stored_path=source.stored_path,
            tracks=_records(repo, source.track_ids),
            deleted=confirm,
        )
        if confirm:
            repo.delete_source_file(record.source_file_id)
    if confirm:
        ws.files.delete(plan.stored_path)
    return plan


@dataclass(frozen=True)
class ProfilePreview:
    track_id: int
    distance_m: float | None
    elevation_m: tuple[float | None, ...] | None  # None: no elevation or no DEM


def profile_previews(
    ws: Workspace, params: AnalysisParams | None = None, points: int = 40
) -> list[ProfilePreview]:
    """A small profile per track for the track list, from cached analyses
    (a track without one is analysed and cached). A DEM series the track does
    not have gives ``None``, not an error."""
    p = params or AnalysisParams()
    if not 2 <= points <= 200:
        raise ValueError("points must be between 2 and 200")
    out = []
    with ws.db.transaction() as repo:
        for record in repo.list_tracks():
            analysis = repo.get_analysis(record.id, ALGORITHM_VERSION, params_hash(p))
            if analysis is None:
                try:
                    analysis = analysis_for(repo, record.id, p)[1]
                except DemProfileMissingError:
                    out.append(ProfilePreview(record.id, None, None))
                    continue
            prof = analysis.profile
            out.append(
                ProfilePreview(
                    record.id,
                    prof[-1].end_distance_m if prof else None,
                    profile_preview(prof, points) if prof else None,
                )
            )
    return out
