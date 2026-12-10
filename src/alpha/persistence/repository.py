"""SQLite access: the only place that runs SQL (ARCHITECTURE.md §5, ADR-002).

``Database.transaction()`` yields a :class:`Repository` bound to one session;
everything done through it is committed together or rolled back together.
"""

import json
import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import Select, create_engine, delete, event, insert, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from alpha.domain.analysis import Analysis, AnalysisParams, TrackSummary
from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.profile import ProfileBin
from alpha.domain.quality import QualityParams, QualityWarning, WarningCode
from alpha.domain.track import (
    Condition,
    Effort,
    ElevationSource,
    Equipment,
    Inference,
    ReturnWay,
    Season,
    Track,
    TrackKind,
    season_of,
)
from alpha.domain.weather import HourlyWeather
from alpha.persistence.backup import copy_database
from alpha.persistence.schema import (
    ADDITIVE_UPGRADES,
    SCHEMA_VERSION,
    AnalysisRow,
    Base,
    ClimbSectionRow,
    DemProfileRow,
    MetaRow,
    PlanReturnRow,
    ProfileBinRow,
    SourceFileRow,
    TerrainSlopeRow,
    TrackAnnotationRow,
    TrackPointRow,
    TrackRow,
    TrackTagRow,
    TrackWeatherRow,
    TripDayRow,
    TripRow,
)


class SchemaMismatchError(Exception):
    """The database was created by an incompatible version of ALPHA."""


@dataclass(frozen=True)
class NewSourceFile:
    sha256: str
    original_filename: str
    stored_path: str
    size_bytes: int
    creator: str | None
    gpx_version: str | None
    waypoint_count: int
    parser_name: str
    parser_version: str
    warnings: tuple[QualityWarning, ...]


@dataclass(frozen=True)
class NewTrack:
    gpx_element: str
    index_in_element: int
    track: Track
    read_warnings: tuple[QualityWarning, ...]


@dataclass(frozen=True)
class SourceFileRecord:
    id: int
    sha256: str
    original_filename: str
    stored_path: str
    size_bytes: int
    creator: str | None
    imported_at_utc: datetime
    track_ids: tuple[int, ...]


@dataclass(frozen=True)
class TrackRecord:
    """Stored metadata of a track (no points)."""

    id: int
    source_file_id: int
    source_filename: str
    gpx_element: str
    index_in_element: int
    name: str | None
    activity_type: str | None
    kind: TrackKind
    kind_inferred_by: Inference
    elevation_source: ElevationSource
    elevation_source_inferred_by: Inference
    planned_track_id: int | None
    point_count: int
    has_elevation: bool
    has_timestamps: bool
    started_at_utc: datetime | None
    imported_at_utc: datetime
    read_warnings: tuple[QualityWarning, ...]
    effort: Effort | None = None  # user annotation (ADR-018)
    # User annotations (Phase 12), in the order of their lists.
    conditions: tuple[Condition, ...] = ()
    equipment: tuple[Equipment, ...] = ()
    # Meteorological season of the start (Phase 12): from the start time and
    # the hemisphere of the first point, which is not kept on the record.
    season: Season | None = None
    # How a planned route comes back to its start (Phase 15, ADR-035).
    return_way: ReturnWay | None = None
    return_track_id: int | None = None  # with ReturnWay.PLAN


@dataclass(frozen=True)
class WeatherRecord:
    """Stored hourly weather of an activity (ADR-029)."""

    track_id: int
    source: str
    model: str
    grid_deg: float
    cell_elevation_m: float | None
    attribution: str
    hourly: HourlyWeather
    retrieved_at_utc: datetime


@dataclass(frozen=True)
class DemProfileRecord:
    """Stored reference elevation from a DEM, with provenance (ADR-012)."""

    track_id: int
    dataset_id: str
    dataset_name: str
    resolution_m: float
    surface: str
    vertical_datum: str
    attribution: str
    sample_spacing_m: float
    tiles: tuple[str, ...]
    retrieved_at_utc: datetime
    created_at_utc: datetime
    elevation_m: np.ndarray[tuple[int], np.dtype[np.float64]]


@dataclass(frozen=True)
class TerrainSlopeRecord:
    """Stored terrain slope per point, from one DEM dataset (ADR-015)."""

    track_id: int
    dataset_id: str
    baseline_m: float  # central differences over +/- baseline_m
    sample_spacing_m: float
    created_at_utc: datetime
    slope_deg: np.ndarray[tuple[int], np.dtype[np.float64]]


def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


@dataclass(frozen=True)
class TripDayRecord:
    """One day of a trip (Phase 17.3, ADR-042); None: that slot is empty."""

    position: int  # 1, 2, ... without gaps
    planned_track_id: int | None
    activity_track_id: int | None
    start_s: float | None  # seconds after local midnight


@dataclass(frozen=True)
class TripRecord:
    id: int
    name: str
    first_date: date | None
    created_at_utc: datetime
    days: tuple[TripDayRecord, ...]  # by position


class Database:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.engine: Engine = create_engine(f"sqlite:///{path.as_posix()}")
        event.listen(self.engine, "connect", _enable_foreign_keys)
        self._check_or_create_schema()

    def _check_or_create_schema(self) -> None:
        if inspect(self.engine).has_table("meta"):
            with Session(self.engine) as session:
                row = session.get(MetaRow, "schema_version")
                found = row.value if row else None
            if found is not None and found.isdigit() and int(found) < SCHEMA_VERSION:
                self._upgrade(int(found))
                return
            if found != str(SCHEMA_VERSION):
                raise SchemaMismatchError(
                    f"{self.path} has schema version {found}; this ALPHA needs "
                    f"{SCHEMA_VERSION}. Move the database aside and re-import the "
                    "GPX files (originals are kept in the files/ directory)."
                )
            return
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as session, session.begin():
            session.add(MetaRow(key="schema_version", value=str(SCHEMA_VERSION)))

    def _upgrade(self, found: int) -> None:
        """Apply additive upgrades (new tables only) from ``found`` onwards,
        after a copy of the database in ``backups/`` beside it."""
        for version in range(found, SCHEMA_VERSION):
            if version not in ADDITIVE_UPGRADES:
                raise SchemaMismatchError(
                    f"{self.path} has schema version {found}; no automatic upgrade "
                    f"to {SCHEMA_VERSION}. Move the database aside and re-import."
                )
        self.engine.dispose()  # no open connection while copying
        copy_database(
            self.path,
            backup_path(self.path.parent, f"before-schema-{SCHEMA_VERSION}"),
        )
        tables = [
            Base.metadata.tables[name]
            for version in range(found, SCHEMA_VERSION)
            for name in ADDITIVE_UPGRADES[version]
        ]
        Base.metadata.create_all(self.engine, tables=tables)
        with Session(self.engine) as session, session.begin():
            row = session.get(MetaRow, "schema_version")
            if row is None:
                raise SchemaMismatchError(f"{self.path} has no schema version")
            row.value = str(SCHEMA_VERSION)

    @contextmanager
    def transaction(self) -> Iterator["Repository"]:
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            yield Repository(session)

    def close(self) -> None:
        self.engine.dispose()


BACKUP_DIRNAME = "backups"


def backup_path(root: Path, reason: str, when: datetime | None = None) -> Path:
    """``<root>/backups/alpha-YYYYMMDD-HHMMSS-<reason>.db`` (UTC), unused."""
    stamp = (when or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    folder = root / BACKUP_DIRNAME
    path = folder / f"alpha-{stamp}-{reason}.db"
    n = 2
    while path.exists():
        path = folder / f"alpha-{stamp}-{reason}-{n}.db"
        n += 1
    return path


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # stored as naive UTC


def _as_utc(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)


def _optional(value: float) -> float | None:
    return None if math.isnan(value) else value


# --- warnings (de)serialisation -------------------------------------------------


def warnings_to_json(warnings: Sequence[QualityWarning]) -> str:
    return json.dumps(
        [
            {
                "code": str(w.code),
                "message": w.message,
                "point_indices": list(w.point_indices),
                "count": w.count,
                "bin_indices": list(w.bin_indices),
            }
            for w in warnings
        ],
        ensure_ascii=False,
    )


def warnings_from_json(text: str) -> tuple[QualityWarning, ...]:
    return tuple(
        QualityWarning(
            code=WarningCode(item["code"]),
            message=item["message"],
            point_indices=tuple(item["point_indices"]),
            count=item["count"],
            bin_indices=tuple(item["bin_indices"]),
        )
        for item in json.loads(text)
    )


def params_from_json(text: str) -> AnalysisParams:
    data = json.loads(text)
    quality = QualityParams(**data.pop("quality"))
    return AnalysisParams(quality=quality, **data)


class Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # --- source files and tracks --------------------------------------------------

    def find_source_file(self, sha256: str) -> SourceFileRecord | None:
        row = self.session.scalars(
            select(SourceFileRow).where(SourceFileRow.sha256 == sha256)
        ).one_or_none()
        return None if row is None else self._source_record(row)

    def get_source_file(self, source_file_id: int) -> SourceFileRecord:
        row = self.session.get(SourceFileRow, source_file_id)
        if row is None:
            raise KeyError(source_file_id)
        return self._source_record(row)

    def add_source_file(
        self, source: NewSourceFile, tracks: Sequence[NewTrack]
    ) -> SourceFileRecord:
        row = SourceFileRow(
            sha256=source.sha256,
            original_filename=source.original_filename,
            stored_path=source.stored_path,
            size_bytes=source.size_bytes,
            creator=source.creator,
            gpx_version=source.gpx_version,
            waypoint_count=source.waypoint_count,
            parser_name=source.parser_name,
            parser_version=source.parser_version,
            warnings_json=warnings_to_json(source.warnings),
            imported_at_utc=_now(),
        )
        self.session.add(row)
        self.session.flush()
        for new in tracks:
            self._add_track(row.id, new)
        return self._source_record(row)

    def _add_track(self, source_file_id: int, new: NewTrack) -> int:
        t = new.track
        started = None
        if t.has_timestamps:
            started = datetime.fromtimestamp(float(t.time_utc_s[0]), UTC).replace(
                tzinfo=None
            )
        row = TrackRow(
            source_file_id=source_file_id,
            gpx_element=new.gpx_element,
            index_in_element=new.index_in_element,
            name=t.name,
            activity_type=t.activity_type,
            kind=str(t.kind),
            kind_inferred_by=str(t.kind_inferred_by),
            elevation_source=str(t.elevation_source),
            elevation_source_inferred_by=str(t.elevation_source_inferred_by),
            planned_track_id=None,
            point_count=t.point_count,
            source_segment_count=t.source_segment_count,
            has_elevation=t.has_elevation,
            has_timestamps=t.has_timestamps,
            started_at_utc=started,
            read_warnings_json=warnings_to_json(new.read_warnings),
        )
        self.session.add(row)
        self.session.flush()
        if t.point_count:
            points = [
                {
                    "track_id": row.id,
                    "idx": i,
                    "source_segment": seg,
                    "lat_deg": lat,
                    "lon_deg": lon,
                    "ele_raw_m": _optional(ele),
                    "time_utc_s": _optional(time),
                }
                for i, (seg, lat, lon, ele, time) in enumerate(
                    zip(
                        t.source_segment.tolist(),
                        t.lat_deg.tolist(),
                        t.lon_deg.tolist(),
                        t.ele_raw_m.tolist(),
                        t.time_utc_s.tolist(),
                        strict=True,
                    )
                )
            ]
            self.session.execute(insert(TrackPointRow), points)
        return row.id

    def _track_query(
        self,
    ) -> Select[TrackRow, SourceFileRow, TrackAnnotationRow]:
        return (
            select(TrackRow, SourceFileRow, TrackAnnotationRow)
            .join(SourceFileRow, TrackRow.source_file_id == SourceFileRow.id)
            .outerjoin(TrackAnnotationRow, TrackAnnotationRow.track_id == TrackRow.id)
        )

    def list_tracks(self) -> list[TrackRecord]:
        rows = self.session.execute(self._track_query().order_by(TrackRow.id)).all()
        tags = self._tags()
        returns = self._returns()
        southern = self._southern_starts([t.id for t, _, _ in rows])
        return [
            self._track_record(
                t, s, a, tags.get(t.id, {}), t.id in southern, returns.get(t.id)
            )
            for t, s, a in rows
        ]

    def get_track(self, track_id: int) -> TrackRecord | None:
        row = self.session.execute(
            self._track_query().where(TrackRow.id == track_id)
        ).one_or_none()
        if row is None:
            return None
        return self._track_record(
            row[0],
            row[1],
            row[2],
            self._tags(track_id).get(track_id, {}),
            track_id in self._southern_starts([track_id]),
            self._returns(track_id).get(track_id),
        )

    def _returns(
        self, track_id: int | None = None
    ) -> dict[int, tuple[ReturnWay, int | None]]:
        """track id -> (way back, return track id)."""
        query = select(PlanReturnRow)
        if track_id is not None:
            query = query.where(PlanReturnRow.track_id == track_id)
        return {
            r.track_id: (ReturnWay(r.way), r.return_track_id)
            for r in self.session.scalars(query)
        }

    def plans_returning_via(self, track_ids: Sequence[int]) -> list[int]:
        """Planned routes whose way back is one of these tracks."""
        if not track_ids:
            return []
        return list(
            self.session.scalars(
                select(PlanReturnRow.track_id).where(
                    PlanReturnRow.return_track_id.in_(list(track_ids))
                )
            )
        )

    def _southern_starts(self, track_ids: Sequence[int]) -> set[int]:
        """Tracks whose first point lies south of the equator (for the season
        only; the latitude itself does not leave this method)."""
        out: set[int] = set()
        for start in range(0, len(track_ids), 500):
            chunk = list(track_ids[start : start + 500])
            rows = self.session.execute(
                select(TrackPointRow.track_id).where(
                    TrackPointRow.track_id.in_(chunk),
                    TrackPointRow.idx == 0,
                    TrackPointRow.lat_deg < 0,
                )
            )
            out.update(tid for (tid,) in rows)
        return out

    def _tags(self, track_id: int | None = None) -> dict[int, dict[str, set[str]]]:
        """track id -> category -> tags."""
        query = select(TrackTagRow.track_id, TrackTagRow.category, TrackTagRow.tag)
        if track_id is not None:
            query = query.where(TrackTagRow.track_id == track_id)
        out: dict[int, dict[str, set[str]]] = {}
        for tid, category, tag in self.session.execute(query):
            out.setdefault(tid, {}).setdefault(category, set()).add(tag)
        return out

    def _set_tags(self, track_id: int, category: str, tags: Sequence[str]) -> None:
        """Replace the track's tags of one category."""
        self.session.execute(
            delete(TrackTagRow).where(
                TrackTagRow.track_id == track_id, TrackTagRow.category == category
            )
        )
        now = _now()
        for tag in dict.fromkeys(tags):
            self.session.add(
                TrackTagRow(
                    track_id=track_id, category=category, tag=tag, updated_at_utc=now
                )
            )

    def load_track(self, track_id: int) -> Track:
        row = self.session.get(TrackRow, track_id)
        if row is None:
            raise KeyError(track_id)
        points = self.session.execute(
            select(
                TrackPointRow.source_segment,
                TrackPointRow.lat_deg,
                TrackPointRow.lon_deg,
                TrackPointRow.ele_raw_m,
                TrackPointRow.time_utc_s,
            )
            .where(TrackPointRow.track_id == track_id)
            .order_by(TrackPointRow.idx)
        ).all()
        columns = list(zip(*points, strict=True)) if points else [()] * 5
        return Track(
            name=row.name,
            kind=TrackKind(row.kind),
            kind_inferred_by=Inference(row.kind_inferred_by),
            elevation_source=ElevationSource(row.elevation_source),
            elevation_source_inferred_by=Inference(row.elevation_source_inferred_by),
            activity_type=row.activity_type,
            # None -> NaN for the float columns.
            source_segment=np.array(columns[0], dtype=np.int32),
            lat_deg=np.array(columns[1], dtype=np.float64),
            lon_deg=np.array(columns[2], dtype=np.float64),
            ele_raw_m=np.array(columns[3], dtype=np.float64),
            time_utc_s=np.array(columns[4], dtype=np.float64),
        )

    def update_track(
        self,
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
    ) -> None:
        """``conditions`` / ``equipment``: None keeps them, a sequence (also an
        empty one) replaces them. ``return_way`` sets the way back (with
        ``return_track_id`` for ``ReturnWay.PLAN``); ``clear_return`` removes
        it."""
        row = self.session.get(TrackRow, track_id)
        if row is None:
            raise KeyError(track_id)
        if conditions is not None:
            self._set_tags(track_id, "condition", [str(c) for c in conditions])
        if equipment is not None:
            self._set_tags(track_id, "equipment", [str(e) for e in equipment])
        if effort is not None or clear_effort:
            note = self.session.get(TrackAnnotationRow, track_id)
            if note is None:
                note = TrackAnnotationRow(track_id=track_id)
                self.session.add(note)
            note.effort = None if clear_effort else str(effort)
            note.updated_at_utc = _now()
        if clear_return:
            self.session.execute(
                delete(PlanReturnRow).where(PlanReturnRow.track_id == track_id)
            )
        elif return_way is not None:
            way = self.session.get(PlanReturnRow, track_id)
            if way is None:
                way = PlanReturnRow(track_id=track_id)
                self.session.add(way)
            way.way = str(return_way)
            way.return_track_id = (
                return_track_id if return_way is ReturnWay.PLAN else None
            )
            way.updated_at_utc = _now()
        if kind is not None:
            row.kind = str(kind)
            row.kind_inferred_by = str(Inference.USER)
        if elevation_source is not None:
            row.elevation_source = str(elevation_source)
            row.elevation_source_inferred_by = str(Inference.USER)
        if clear_planned_track:
            row.planned_track_id = None
        elif planned_track_id is not None:
            row.planned_track_id = planned_track_id

    def delete_source_file(self, source_file_id: int) -> None:
        """Delete a source file; tracks, points, and analyses cascade. A plan
        that came back by one of its tracks loses that way back (cascade) and
        its cached analyses, which included the deleted points."""
        ids = list(
            self.session.scalars(
                select(TrackRow.id).where(TrackRow.source_file_id == source_file_id)
            )
        )
        for plan in self.plans_returning_via(ids):
            self.session.execute(
                delete(AnalysisRow).where(AnalysisRow.track_id == plan)
            )
        self.session.execute(
            delete(SourceFileRow).where(SourceFileRow.id == source_file_id)
        )

    # --- analyses ---------------------------------------------------------------

    def get_analysis(
        self, track_id: int, algorithm_version: str, params_hash: str
    ) -> Analysis | None:
        row = self.session.scalars(
            select(AnalysisRow).where(
                AnalysisRow.track_id == track_id,
                AnalysisRow.algorithm_version == algorithm_version,
                AnalysisRow.params_hash == params_hash,
            )
        ).one_or_none()
        return None if row is None else self._analysis(row)

    def summaries(
        self, algorithm_version: str, params_hash: str
    ) -> dict[int, TrackSummary]:
        rows = self.session.scalars(
            select(AnalysisRow).where(
                AnalysisRow.algorithm_version == algorithm_version,
                AnalysisRow.params_hash == params_hash,
            )
        ).all()
        return {row.track_id: self._summary(row) for row in rows}

    def save_analysis(self, track_id: int, analysis: Analysis) -> None:
        """Store an analysis unless one with the same version and params exists."""
        if self.get_analysis(
            track_id, analysis.algorithm_version, analysis.params_hash
        ):
            return
        s = analysis.summary
        row = AnalysisRow(
            track_id=track_id,
            algorithm_version=analysis.algorithm_version,
            params_hash=analysis.params_hash,
            params_json=json.dumps(asdict(analysis.params), sort_keys=True),
            gradient_distribution_json=json.dumps(analysis.gradient_distribution),
            warnings_json=warnings_to_json(analysis.warnings),
            created_at_utc=_now(),
            **{f.name: getattr(s, f.name) for f in fields(TrackSummary)},
        )
        self.session.add(row)
        self.session.flush()
        if analysis.profile:
            self.session.execute(
                insert(ProfileBinRow),
                [
                    {
                        "analysis_id": row.id,
                        "bin_index": b.index,
                        "start_distance_m": b.start_distance_m,
                        "end_distance_m": b.end_distance_m,
                        "ele_start_m": b.ele_start_m,
                        "ele_end_m": b.ele_end_m,
                        "ele_change_m": b.ele_change_m,
                        "gradient_percent": b.gradient_percent,
                        "elapsed_s": b.elapsed_s,
                    }
                    for b in analysis.profile
                ],
            )
        if analysis.climbs:
            self.session.execute(
                insert(ClimbSectionRow),
                [
                    {
                        "analysis_id": row.id,
                        "section_index": i,
                        "direction": str(c.direction),
                        "start_distance_m": c.start_distance_m,
                        "end_distance_m": c.end_distance_m,
                        "elevation_change_m": c.elevation_change_m,
                        "mean_gradient_percent": c.mean_gradient_percent,
                        "max_bin_gradient_percent": c.max_bin_gradient_percent,
                        "start_bin": c.start_bin,
                        "end_bin": c.end_bin,
                    }
                    for i, c in enumerate(analysis.climbs)
                ],
            )

    def delete_analyses(self, track_id: int) -> None:
        """Cached analyses of the track and of every plan that comes back by
        it (Phase 15): theirs include its points."""
        ids = [track_id, *self.plans_returning_via([track_id])]
        self.session.execute(delete(AnalysisRow).where(AnalysisRow.track_id.in_(ids)))

    # --- DEM profiles ---------------------------------------------------------------

    def get_dem_profile(
        self, track_id: int, dataset_id: str
    ) -> DemProfileRecord | None:
        row = self.session.scalars(
            select(DemProfileRow).where(
                DemProfileRow.track_id == track_id,
                DemProfileRow.dataset_id == dataset_id,
            )
        ).one_or_none()
        if row is None:
            return None
        values = np.frombuffer(row.elevation_blob, dtype="<f8").astype(np.float64)
        return DemProfileRecord(
            track_id=row.track_id,
            dataset_id=row.dataset_id,
            dataset_name=row.dataset_name,
            resolution_m=row.resolution_m,
            surface=row.surface,
            vertical_datum=row.vertical_datum,
            attribution=row.attribution,
            sample_spacing_m=row.sample_spacing_m,
            tiles=tuple(json.loads(row.tiles_json)),
            retrieved_at_utc=row.retrieved_at_utc.replace(tzinfo=UTC),
            created_at_utc=row.created_at_utc.replace(tzinfo=UTC),
            elevation_m=values,
        )

    def dem_datasets_by_track(self) -> dict[int, tuple[str, ...]]:
        """Dataset IDs with a stored profile, per track (no elevation blobs)."""
        rows = self.session.execute(
            select(DemProfileRow.track_id, DemProfileRow.dataset_id).order_by(
                DemProfileRow.track_id, DemProfileRow.dataset_id
            )
        ).all()
        result: dict[int, tuple[str, ...]] = {}
        for track_id, dataset_id in rows:
            result[track_id] = (*result.get(track_id, ()), dataset_id)
        return result

    def get_terrain_slope(
        self, track_id: int, dataset_id: str
    ) -> TerrainSlopeRecord | None:
        row = self.session.scalars(
            select(TerrainSlopeRow).where(
                TerrainSlopeRow.track_id == track_id,
                TerrainSlopeRow.dataset_id == dataset_id,
            )
        ).one_or_none()
        if row is None:
            return None
        return TerrainSlopeRecord(
            track_id=row.track_id,
            dataset_id=row.dataset_id,
            baseline_m=row.baseline_m,
            sample_spacing_m=row.sample_spacing_m,
            created_at_utc=row.created_at_utc.replace(tzinfo=UTC),
            slope_deg=np.frombuffer(row.slope_blob, dtype="<f8").astype(np.float64),
        )

    def save_terrain_slope(self, slope: TerrainSlopeRecord) -> None:
        """Insert or replace the slope for (track, dataset)."""
        self.delete_terrain_slope(slope.track_id, slope.dataset_id)
        values = np.asarray(slope.slope_deg, dtype="<f8")
        self.session.add(
            TerrainSlopeRow(
                track_id=slope.track_id,
                dataset_id=slope.dataset_id,
                baseline_m=slope.baseline_m,
                sample_spacing_m=slope.sample_spacing_m,
                created_at_utc=slope.created_at_utc.astimezone(UTC).replace(
                    tzinfo=None
                ),
                point_count=len(values),
                slope_blob=values.tobytes(),
            )
        )

    def delete_terrain_slope(self, track_id: int, dataset_id: str) -> None:
        self.session.execute(
            delete(TerrainSlopeRow).where(
                TerrainSlopeRow.track_id == track_id,
                TerrainSlopeRow.dataset_id == dataset_id,
            )
        )

    def save_weather(self, record: WeatherRecord) -> None:
        """Insert or replace the track's weather."""
        self.session.execute(
            delete(TrackWeatherRow).where(TrackWeatherRow.track_id == record.track_id)
        )
        h = record.hourly
        self.session.add(
            TrackWeatherRow(
                track_id=record.track_id,
                source=record.source,
                model=record.model,
                grid_deg=record.grid_deg,
                cell_elevation_m=record.cell_elevation_m,
                attribution=record.attribution,
                hourly_json=json.dumps(
                    {f.name: list(getattr(h, f.name)) for f in fields(h)}
                ),
                retrieved_at_utc=record.retrieved_at_utc.astimezone(UTC).replace(
                    tzinfo=None
                ),
            )
        )

    def get_weather(self, track_id: int) -> WeatherRecord | None:
        row = self.session.get(TrackWeatherRow, track_id)
        if row is None:
            return None
        data = json.loads(row.hourly_json)
        hourly = HourlyWeather(**{k: tuple(v) for k, v in data.items()})
        return WeatherRecord(
            track_id=row.track_id,
            source=row.source,
            model=row.model,
            grid_deg=row.grid_deg,
            cell_elevation_m=row.cell_elevation_m,
            attribution=row.attribution,
            hourly=hourly,
            retrieved_at_utc=row.retrieved_at_utc.replace(tzinfo=UTC),
        )

    def save_dem_profile(self, profile: DemProfileRecord) -> None:
        """Insert or replace the profile for (track, dataset)."""
        self.session.execute(
            delete(DemProfileRow).where(
                DemProfileRow.track_id == profile.track_id,
                DemProfileRow.dataset_id == profile.dataset_id,
            )
        )
        values = np.asarray(profile.elevation_m, dtype="<f8")
        self.session.add(
            DemProfileRow(
                track_id=profile.track_id,
                dataset_id=profile.dataset_id,
                dataset_name=profile.dataset_name,
                resolution_m=profile.resolution_m,
                surface=profile.surface,
                vertical_datum=profile.vertical_datum,
                attribution=profile.attribution,
                sample_spacing_m=profile.sample_spacing_m,
                tiles_json=json.dumps(list(profile.tiles)),
                retrieved_at_utc=profile.retrieved_at_utc.astimezone(UTC).replace(
                    tzinfo=None
                ),
                created_at_utc=profile.created_at_utc.astimezone(UTC).replace(
                    tzinfo=None
                ),
                point_count=len(values),
                elevation_blob=values.tobytes(),
            )
        )

    # --- row -> record conversion -------------------------------------------------

    def _source_record(self, row: SourceFileRow) -> SourceFileRecord:
        track_ids = self.session.scalars(
            select(TrackRow.id)
            .where(TrackRow.source_file_id == row.id)
            .order_by(TrackRow.id)
        ).all()
        return SourceFileRecord(
            id=row.id,
            sha256=row.sha256,
            original_filename=row.original_filename,
            stored_path=row.stored_path,
            size_bytes=row.size_bytes,
            creator=row.creator,
            imported_at_utc=row.imported_at_utc.replace(tzinfo=UTC),
            track_ids=tuple(track_ids),
        )

    @staticmethod
    def _track_record(
        row: TrackRow,
        source: SourceFileRow,
        note: TrackAnnotationRow | None,
        tags: dict[str, set[str]],
        southern: bool,
        way: tuple[ReturnWay, int | None] | None = None,
    ) -> TrackRecord:
        started = _as_utc(row.started_at_utc)
        return TrackRecord(
            id=row.id,
            source_file_id=row.source_file_id,
            source_filename=source.original_filename,
            gpx_element=row.gpx_element,
            index_in_element=row.index_in_element,
            name=row.name,
            activity_type=row.activity_type,
            kind=TrackKind(row.kind),
            kind_inferred_by=Inference(row.kind_inferred_by),
            elevation_source=ElevationSource(row.elevation_source),
            elevation_source_inferred_by=Inference(row.elevation_source_inferred_by),
            planned_track_id=row.planned_track_id,
            point_count=row.point_count,
            has_elevation=row.has_elevation,
            has_timestamps=row.has_timestamps,
            started_at_utc=started,
            imported_at_utc=source.imported_at_utc.replace(tzinfo=UTC),
            read_warnings=warnings_from_json(row.read_warnings_json),
            effort=Effort(note.effort) if note is not None and note.effort else None,
            conditions=tuple(
                c for c in Condition if c.value in tags.get("condition", ())
            ),
            equipment=tuple(
                e for e in Equipment if e.value in tags.get("equipment", ())
            ),
            season=None if started is None else season_of(started, southern),
            return_way=None if way is None else way[0],
            return_track_id=None if way is None else way[1],
        )

    @staticmethod
    def _summary(row: AnalysisRow) -> TrackSummary:
        return TrackSummary(
            **{f.name: getattr(row, f.name) for f in fields(TrackSummary)}
        )

    def _analysis(self, row: AnalysisRow) -> Analysis:
        bins = self.session.scalars(
            select(ProfileBinRow)
            .where(ProfileBinRow.analysis_id == row.id)
            .order_by(ProfileBinRow.bin_index)
        ).all()
        climbs = self.session.scalars(
            select(ClimbSectionRow)
            .where(ClimbSectionRow.analysis_id == row.id)
            .order_by(ClimbSectionRow.section_index)
        ).all()
        return Analysis(
            algorithm_version=row.algorithm_version,
            params=params_from_json(row.params_json),
            params_hash=row.params_hash,
            summary=self._summary(row),
            profile=tuple(
                ProfileBin(
                    index=b.bin_index,
                    start_distance_m=b.start_distance_m,
                    end_distance_m=b.end_distance_m,
                    ele_start_m=b.ele_start_m,
                    ele_end_m=b.ele_end_m,
                    ele_change_m=b.ele_change_m,
                    gradient_percent=b.gradient_percent,
                    elapsed_s=b.elapsed_s,
                )
                for b in bins
            ),
            climbs=tuple(
                ClimbSection(
                    direction=Direction(c.direction),
                    start_distance_m=c.start_distance_m,
                    end_distance_m=c.end_distance_m,
                    elevation_change_m=c.elevation_change_m,
                    mean_gradient_percent=c.mean_gradient_percent,
                    max_bin_gradient_percent=c.max_bin_gradient_percent,
                    start_bin=c.start_bin,
                    end_bin=c.end_bin,
                )
                for c in climbs
            ),
            gradient_distribution=json.loads(row.gradient_distribution_json),
            warnings=warnings_from_json(row.warnings_json),
        )

    # --- trips (Phase 17.3, ADR-042) ------------------------------------------------

    def _trip_days(self, trip_id: int) -> list[TripDayRow]:
        return list(
            self.session.scalars(
                select(TripDayRow)
                .where(TripDayRow.trip_id == trip_id)
                .order_by(TripDayRow.position)
            )
        )

    def _trip_record(self, row: TripRow) -> TripRecord:
        return TripRecord(
            id=row.id,
            name=row.name,
            first_date=row.first_date,
            created_at_utc=row.created_at_utc.replace(tzinfo=UTC),
            days=tuple(
                TripDayRecord(
                    d.position, d.planned_track_id, d.activity_track_id, d.start_s
                )
                for d in self._trip_days(row.id)
            ),
        )

    def create_trip(self, name: str, first_date: date | None = None) -> int:
        row = TripRow(name=name, first_date=first_date, created_at_utc=_now())
        self.session.add(row)
        self.session.flush()
        return row.id

    def list_trips(self) -> list[TripRecord]:
        rows = self.session.scalars(select(TripRow).order_by(TripRow.id))
        return [self._trip_record(r) for r in rows]

    def get_trip(self, trip_id: int) -> TripRecord | None:
        row = self.session.get(TripRow, trip_id)
        return None if row is None else self._trip_record(row)

    def update_trip(
        self,
        trip_id: int,
        *,
        name: str | None = None,
        first_date: date | None = None,
        clear_first_date: bool = False,
    ) -> None:
        row = self.session.get(TripRow, trip_id)
        if row is None:
            raise KeyError(trip_id)
        if name is not None:
            row.name = name
        if clear_first_date:
            row.first_date = None
        elif first_date is not None:
            row.first_date = first_date

    def delete_trip(self, trip_id: int) -> None:
        self.session.execute(delete(TripDayRow).where(TripDayRow.trip_id == trip_id))
        self.session.execute(delete(TripRow).where(TripRow.id == trip_id))

    def _renumber(self, trip_id: int, days: list[TripDayRow]) -> None:
        """Positions 1..n in the given order (through negatives, so the unique
        (trip, position) never clashes on the way)."""
        for i, d in enumerate(days):
            d.position = -(i + 1)
        self.session.flush()
        for i, d in enumerate(days):
            d.position = i + 1
        self.session.flush()

    def add_trip_day(
        self,
        trip_id: int,
        planned_track_id: int | None,
        activity_track_id: int | None,
        start_s: float | None = None,
        position: int | None = None,
    ) -> int:
        """Insert a day at ``position`` (default: after the last); returns
        its position."""
        days = self._trip_days(trip_id)
        at = len(days) + 1 if position is None else max(1, min(position, len(days) + 1))
        row = TripDayRow(
            trip_id=trip_id,
            position=len(days) + 1,
            planned_track_id=planned_track_id,
            activity_track_id=activity_track_id,
            start_s=start_s,
        )
        self.session.add(row)
        self.session.flush()
        days.insert(at - 1, row)
        self._renumber(trip_id, days)
        return at

    def _trip_day(self, trip_id: int, position: int) -> TripDayRow:
        for d in self._trip_days(trip_id):
            if d.position == position:
                return d
        raise KeyError(position)

    def update_trip_day(
        self,
        trip_id: int,
        position: int,
        *,
        planned_track_id: int | None = None,
        clear_plan: bool = False,
        activity_track_id: int | None = None,
        clear_activity: bool = False,
        start_s: float | None = None,
        clear_start: bool = False,
    ) -> None:
        day = self._trip_day(trip_id, position)
        if clear_plan:
            day.planned_track_id = None
        elif planned_track_id is not None:
            day.planned_track_id = planned_track_id
        if clear_activity:
            day.activity_track_id = None
        elif activity_track_id is not None:
            day.activity_track_id = activity_track_id
        if clear_start:
            day.start_s = None
        elif start_s is not None:
            day.start_s = start_s

    def move_trip_day(self, trip_id: int, position: int, to: int) -> None:
        days = self._trip_days(trip_id)
        day = self._trip_day(trip_id, position)
        days.remove(day)
        days.insert(max(1, min(to, len(days) + 1)) - 1, day)
        self._renumber(trip_id, days)

    def remove_trip_day(self, trip_id: int, position: int) -> None:
        day = self._trip_day(trip_id, position)
        days = [d for d in self._trip_days(trip_id) if d.id != day.id]
        self.session.delete(day)
        self.session.flush()
        self._renumber(trip_id, days)
