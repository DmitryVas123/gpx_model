"""The same edit for several tracks (Phase 13.4)."""

import io
from collections.abc import Iterator
from pathlib import Path

import pytest

from alpha.application.tracks import (
    InvalidEditError,
    TrackNotFoundError,
    Workspace,
    edit_track,
    edit_tracks,
    import_file,
)
from alpha.cli import EXIT_BAD_PARAMS, EXIT_OK, main
from alpha.domain.track import Condition, Effort, Equipment, TrackKind
from tests.integration.test_baseline import add

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def ws(tmp_path: Path) -> Iterator[Workspace]:
    workspace = Workspace(tmp_path)
    yield workspace
    workspace.close()


def test_add_keeps_what_each_activity_has(ws: Workspace) -> None:
    a, b = add(ws, "a", 1.0), add(ws, "b", 1.1)
    edit_track(ws, a, conditions=[Condition.WET], equipment=[Equipment.POLES])
    edited = edit_tracks(
        ws,
        [a, b, a],  # a repeated ID counts once
        effort=Effort.NORMAL,
        add_conditions=[Condition.MUD],
        add_equipment=[Equipment.POLES],
    )
    assert [r.id for r in edited] == [a, b]
    ra, rb = edited
    assert ra.conditions == (Condition.WET, Condition.MUD)
    assert ra.equipment == (Equipment.POLES,)  # not doubled
    assert rb.conditions == (Condition.MUD,) and rb.effort is Effort.NORMAL

    # Replace and clear work for all, too.
    ra, rb = edit_tracks(ws, [a, b], conditions=[], clear_effort=True)
    assert (ra.conditions, rb.conditions, ra.effort, rb.effort) == ((), (), None, None)


def test_a_track_that_does_not_fit_changes_none(ws: Workspace) -> None:
    a = add(ws, "a", 1.0)
    plan = import_file(ws, "plan.gpx", (FIXTURES / "route_only.gpx").read_bytes())
    p = plan.tracks[0].id
    edit_track(ws, p, kind=TrackKind.PLANNED)
    with pytest.raises(InvalidEditError, match=f"not activities: #{p}"):
        edit_tracks(ws, [a, p], add_conditions=[Condition.MUD])
    with pytest.raises(TrackNotFoundError):
        edit_tracks(ws, [a, 999], effort=Effort.HARD)
    with ws.db.transaction() as repo:
        record = repo.get_track(a)
    assert record is not None and record.conditions == () and record.effort is None
    # Kind for several: allowed for any track.
    assert all(
        r.kind is TrackKind.UNKNOWN
        for r in edit_tracks(ws, [a, p], kind=TrackKind.UNKNOWN)
    )


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    a, b = add(ws, "a", 1.0), add(ws, "b", 1.1)
    ws.close()
    code, text = run(
        tmp_path, "edit", str(a), str(b), "--effort", "hard", "--add-conditions", "mud"
    )
    assert code == EXIT_OK, text
    assert text.count("[hard effort]  [mud]") == 2
    code, text = run(tmp_path, "edit", str(a), "--add-equipment", "poles")
    assert code == EXIT_OK and "[mud, poles]" in text
    code, text = run(tmp_path, "edit", str(a), str(b), "--planned-track", "3")
    assert code == EXIT_BAD_PARAMS and "one track at a time" in text
    code, text = run(tmp_path, "edit", str(a), "999", "--effort", "normal")
    assert code != EXIT_OK and "999" in text
    code, text = run(tmp_path, "edit", str(a), str(b), "--add-conditions", "foggy")
    assert code == EXIT_BAD_PARAMS
