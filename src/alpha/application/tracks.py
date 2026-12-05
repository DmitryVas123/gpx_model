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
from alpha.domain.profile import profile_preview
from alpha.domain.reference_elevation import with_elevation
from alpha.domain.track import (
    Condition,
    Effort,
    ElevationSource,
    Equipment,
    Track,
    TrackKind,
)
from alpha.gpx.reader import PARSER_NAME, PARSER_VERSION, read_gpx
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


def import_file(
    ws: Workspace, file_name: str, data: bytes, params: AnalysisParams | None = None
) -> ImportOutcome:
    """Import GPX bytes. Idempotent: the same bytes are stored only once.

    Raises ``GpxReadError`` before anything is written if the file is unreadable.
    The original is copied to the file store first; if the database transaction
    then fails, a newly written copy is removed again.
    """
    sha = hashlib.sha256(data).hexdigest()
    with ws.db.transaction() as repo:
        existing = repo.find_source_file(sha)
        if existing is not None:
            return ImportOutcome(existing, False, _records(repo, existing.track_ids))

    doc = read_gpx(data)
    stored_path, written = ws.files.put(sha, data)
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
                    parser_name=PARSER_NAME,
                    parser_version=PARSER_VERSION,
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


def track_for_analysis(
    repo: Repository, track_id: int, params: AnalysisParams
) -> Track:
    """The stored track with the elevation series ``params.elevation`` selects.
    The stored recorded elevation itself is never modified."""
    track = repo.load_track(track_id)
    profile = dem_profile_for(repo, track_id, params)
    return track if profile is None else with_elevation(track, profile.elevation_m)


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
class TrackView:
    record: TrackRecord
    track: Track
    analysis: Analysis
    dem: DemProfileRecord | None  # provenance when DEM elevation was used


def show_track(
    ws: Workspace, track_id: int, params: AnalysisParams | None = None
) -> TrackView:
    with ws.db.transaction() as repo:
        record = require_track(repo, track_id)
        p = params or AnalysisParams()
        track, analysis = analysis_for(repo, track_id, p)
        dem = dem_profile_for(repo, track_id, p)
    return TrackView(record, track, analysis, dem)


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
        track = repo.load_track(track_id)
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
) -> TrackRecord:
    """Record user corrections and annotations (effort, ADR-018; conditions
    and equipment, Phase 12: a sequence replaces them, an empty one clears
    them, None keeps them). Values set here are marked ``inferred_by=user``.

    Linking requires this track to be an activity and the target a planned
    route (after applying ``kind``). Cached analyses are dropped when kind or
    elevation source change, because their warnings mention the old values.
    """
    if planned_track_id is not None and clear_planned_track:
        raise InvalidEditError("cannot set and clear the planned track at once")
    if effort is not None and clear_effort:
        raise InvalidEditError("cannot set and clear the effort at once")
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
        )
        if kind is not None or elevation_source is not None:
            repo.delete_analyses(track_id)
        return require_track(repo, track_id)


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
