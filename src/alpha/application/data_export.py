"""Every stored track's values, to take out of ALPHA (Phase 17.2).

One row per track: the user's notes from the record and the analysis
summary with the chosen elevation series. The JSON report of each track
goes along (``report.data_export_files``). Never coordinates, start or end
places, or GPX text: the stored-track report carries none, and the
original files stay in ``alpha backup``.
"""

from dataclasses import dataclass

from alpha.application.tracks import (
    DemProfileMissingError,
    TrackView,
    Workspace,
    show_track,
)
from alpha.domain.analysis import AnalysisParams
from alpha.domain.scenarios import (
    DIN_33466_STANDARD,
    implied_speed_multiplier,
    scenario_inputs,
)
from alpha.persistence import TrackRecord, TripRecord


@dataclass(frozen=True)
class ExportedTrack:
    record: TrackRecord
    view: TrackView | None  # None: no analysis with the chosen elevation
    speed_factor: float | None  # DIN 33466 moving time / recorded moving time
    note: str | None  # why the values are missing


@dataclass(frozen=True)
class DataExport:
    tracks: tuple[ExportedTrack, ...]  # by id
    params: AnalysisParams
    trips: tuple[TripRecord, ...] = ()  # by id; days name track ids only


def export_data(ws: Workspace, params: AnalysisParams | None = None) -> DataExport:
    p = params or AnalysisParams()
    with ws.db.transaction() as repo:
        records = sorted(repo.list_tracks(), key=lambda r: r.id)
        trips = tuple(repo.list_trips())
    tracks: list[ExportedTrack] = []
    for record in records:
        try:
            view = show_track(ws, record.id, p)
        except DemProfileMissingError as exc:
            note = f"no {exc.dataset_id} elevation stored (alpha enrich)"
            tracks.append(ExportedTrack(record, None, None, note))
            continue
        s = view.analysis.summary
        factor = None
        if (
            s.moving_time_s is not None
            and s.moving_time_s > 0
            and s.ascent_m is not None
            and s.descent_m is not None
        ):
            factor = implied_speed_multiplier(
                scenario_inputs(s), DIN_33466_STANDARD, s.moving_time_s
            )
        tracks.append(ExportedTrack(record, view, factor, None))
    return DataExport(tuple(tracks), p, trips)
