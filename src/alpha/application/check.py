"""What to check in the stored data (Phase 13.5).

One pass over all tracks: ALPHA's own warnings (reading and analysis, e.g. a
GPS jump or a recording gap), guessed kinds, activities without times,
likely duplicates (the same hike stored twice, Phase 13.1), and activities
without an effort or any condition or equipment noted. Nothing is changed;
each item links to the track where it can be fixed.
"""

from contextlib import suppress
from dataclasses import dataclass

from alpha.application.tracks import (
    DemProfileMissingError,
    Workspace,
    analysis_for,
    likely_duplicates,
)
from alpha.domain.analysis import AnalysisParams
from alpha.domain.track import Inference, TrackKind

# Warnings that only restate a guess shown elsewhere on the track.
_RESTATED = {"KIND_INFERRED", "ELEVATION_SOURCE_INFERRED"}
# Notes about the recording that are usual for GPS and handled by the
# analysis (filtered steps, gaps not counted as moving): shown, not to fix.
RECORDING_NOTES = {
    "RECORDING_GAP",
    "GPS_JUMP_DETECTED",
    "ELEVATION_SPIKE_DETECTED",
    "DUPLICATE_POINTS",
    "SOURCE_SEGMENT_GAP",
    "GRADIENT_OUTLIER",
}


@dataclass(frozen=True)
class Issue:
    code: str  # a WarningCode, or KIND_GUESSED, NO_TIMES, LIKELY_DUPLICATE
    message: str
    related_track_id: int | None = None  # the track a duplicate looks like

    @property
    def to_fix(self) -> bool:
        """Something the user can correct (a guess, a duplicate, missing data);
        recording notes are usual for GPS and need nothing."""
        return self.code not in RECORDING_NOTES


@dataclass(frozen=True)
class TrackCheck:
    track_id: int
    name: str | None
    kind: TrackKind
    issues: tuple[Issue, ...]


@dataclass(frozen=True)
class DataCheck:
    tracks_checked: int
    items: tuple[TrackCheck, ...]  # tracks with at least one issue
    unnoted_activity_ids: tuple[int, ...]  # no effort, or no condition/equipment


def check_data(ws: Workspace, params: AnalysisParams | None = None) -> DataCheck:
    p = params or AnalysisParams()
    items: list[TrackCheck] = []
    unnoted: list[int] = []
    with ws.db.transaction() as repo:
        records = repo.list_tracks()
        # Analyses first: an edited kind drops the cached ones, and the
        # duplicate check compares their lengths.
        analysis_warnings = {}
        for r in records:
            with suppress(DemProfileMissingError):  # recorded elevation unless asked
                analysis_warnings[r.id] = analysis_for(repo, r.id, p)[1].warnings
        duplicates = {
            d.track_id: d for d in likely_duplicates(repo, [r.id for r in records], p)
        }
        for r in records:
            issues: list[Issue] = []
            if r.kind_inferred_by is Inference.HEURISTIC:
                issues.append(
                    Issue(
                        "KIND_GUESSED",
                        f"kind '{r.kind}' was guessed from the data; confirm or "
                        "correct it",
                    )
                )
            if r.kind is TrackKind.ACTIVITY and not r.has_timestamps:
                issues.append(
                    Issue("NO_TIMES", "an activity without times: no time values")
                )
            if (d := duplicates.get(r.id)) is not None:
                same = d.start_difference_s < 60 and d.length_difference < 0.005
                issues.append(
                    Issue(
                        "LIKELY_DUPLICATE",
                        f"looks like #{d.of_track_id}: same start time and length"
                        if same
                        else f"looks like #{d.of_track_id} (start "
                        f"{d.start_difference_s / 60:.0f} min apart, length "
                        f"{d.length_difference:.1%} different)",
                        d.of_track_id,
                    )
                )
            warnings = [*r.read_warnings, *analysis_warnings.get(r.id, ())]
            seen: set[str] = set()
            for w in warnings:
                if str(w.code) in _RESTATED or str(w.code) in seen:
                    continue
                seen.add(str(w.code))
                issues.append(Issue(str(w.code), w.message))
            if issues:
                # Things to fix first, then the recording notes.
                issues.sort(key=lambda x: not x.to_fix)
                items.append(TrackCheck(r.id, r.name, r.kind, tuple(issues)))
            if r.kind is TrackKind.ACTIVITY and (
                r.effort is None or not (r.conditions or r.equipment)
            ):
                unnoted.append(r.id)
    return DataCheck(len(records), tuple(items), tuple(unnoted))
