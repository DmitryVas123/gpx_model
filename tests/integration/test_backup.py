"""Backups of a profile (alpha backup): the database and the original GPX
files, listing, restore with a safety copy, and the copy before a schema
upgrade."""

import io
import shutil
import sqlite3
from pathlib import Path

import pytest

from alpha.application.backup import create_backup, list_backups, restore_backup
from alpha.application.tracks import Workspace, delete_source_of_track
from alpha.cli import EXIT_BAD_PARAMS, EXIT_INVALID, EXIT_OK, main
from alpha.persistence import BackupError, Database
from alpha.persistence.schema import SCHEMA_VERSION
from tests.integration.test_baseline import add


def tracks_in(root: Path) -> int:
    ws = Workspace(root)
    try:
        with ws.db.transaction() as repo:
            return len(repo.list_tracks())
    finally:
        ws.close()


def test_backup_list_and_restore(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    first = add(ws, "a", 1.0)
    add(ws, "b", 1.1)
    # A backup while the database is open (as with alpha serve running).
    made = create_backup(tmp_path)
    assert made.backup.reason == "manual"
    assert made.backup.contents is not None
    assert (made.backup.contents.schema_version, made.backup.contents.tracks) == (
        SCHEMA_VERSION,
        2,
    )
    assert (made.files_total, made.files_copied) == (2, 2)
    assert create_backup(tmp_path).files_copied == 0  # each file once

    delete_source_of_track(ws, first, confirm=True)  # its GPX file goes too
    ws.close()
    assert tracks_in(tmp_path) == 1
    assert len(list(tmp_path.joinpath("files").glob("*.gpx"))) == 1

    outcome = restore_backup(tmp_path, made.backup.name)
    assert outcome.files_restored == 1 and outcome.files_missing == ()
    assert outcome.safety.backup.reason == "before-restore"
    assert outcome.safety.backup.contents and outcome.safety.backup.contents.tracks == 1
    assert tracks_in(tmp_path) == 2
    assert len(list(tmp_path.joinpath("files").glob("*.gpx"))) == 2

    names = [b.name for b in list_backups(tmp_path)]
    assert len(names) == 3 and names[0] == outcome.safety.backup.name  # newest first


def test_restore_refuses_bad_names_and_newer_schemas(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    add(ws, "a", 1.0)
    ws.close()
    made = create_backup(tmp_path).backup
    for bad in (
        "../alpha.db",
        "alpha.db",
        "alpha-2026-x.db",
        "x/alpha-20261205-120000-manual.db",
    ):
        with pytest.raises(BackupError, match="not a backup name"):
            restore_backup(tmp_path, bad)
    with pytest.raises(BackupError, match="no backup"):
        restore_backup(tmp_path, "alpha-20200101-000000-manual.db")

    newer = tmp_path / "backups" / made.name.replace("manual", "future")
    shutil.copyfile(tmp_path / "backups" / made.name, newer)
    db = sqlite3.connect(newer)
    db.execute("update meta set value = '99'")
    db.commit()
    db.close()
    with pytest.raises(BackupError, match="schema 99"):
        restore_backup(tmp_path, newer.name)
    assert tracks_in(tmp_path) == 1  # nothing changed

    junk = tmp_path / "backups" / "alpha-20200101-000000-junk.db"
    junk.write_bytes(b"not a database")
    listed = {b.name: b for b in list_backups(tmp_path)}
    assert listed[junk.name].contents is None  # listed, marked unreadable
    with pytest.raises(BackupError, match="cannot be read"):
        restore_backup(tmp_path, junk.name)


def test_nothing_to_back_up(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="nothing to back up"):
        create_backup(tmp_path)
    assert list_backups(tmp_path) == []


def test_schema_upgrade_copies_the_database_first(tmp_path: Path) -> None:
    path = tmp_path / "alpha.db"
    ws = Workspace(tmp_path)
    add(ws, "a", 1.0)
    ws.close()
    db = sqlite3.connect(path)
    db.execute("drop table trip_days")  # the tables new in the last version
    db.execute("drop table trips")
    db.execute(f"update meta set value = '{SCHEMA_VERSION - 1}'")
    db.commit()
    db.close()

    Database(path).close()
    (before,) = list_backups(tmp_path)
    assert before.reason == f"before-schema-{SCHEMA_VERSION}"
    assert before.contents is not None
    assert (before.contents.schema_version, before.contents.tracks) == (
        SCHEMA_VERSION - 1,
        1,
    )
    Database(path).close()  # already upgraded: no second copy
    assert len(list_backups(tmp_path)) == 1


def run(base: Path, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["--data-dir", str(base), *argv], out=out), out.getvalue()


def test_cli(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    add(ws, "a", 1.0)
    ws.close()
    assert run(tmp_path, "profile", "create", "dev", "--synthetic")[0] == EXIT_OK

    code, text = run(tmp_path, "backup", "--list")
    assert code == EXIT_OK and "No backups yet" in text
    code, text = run(tmp_path, "backup")
    assert (
        code == EXIT_OK and "Backed up to backups/alpha-" in text and "1 tracks" in text
    )
    code, text = run(tmp_path, "backup", "--list")
    name = next(w for w in text.split() if w.startswith("alpha-"))
    assert name.startswith("alpha-") and name.endswith("-manual.db")

    code, text = run(tmp_path, "backup", "--restore", name)
    assert code == EXIT_OK and "Nothing changed yet" in text
    assert len(list_backups(tmp_path)) == 1
    code, text = run(tmp_path, "backup", "--restore", name, "--yes")
    assert code == EXIT_OK and "Restored" in text and "before-restore" in text
    code, text = run(tmp_path, "backup", "--restore", "../x.db", "--yes")
    assert code == EXIT_INVALID and "not a backup name" in text

    # --all: every profile; the empty dev profile has nothing to back up yet.
    ws = Workspace(tmp_path / "profiles" / "dev", synthetic=True)
    ws.close()  # creates its database
    code, text = run(tmp_path, "backup", "--all")
    assert code == EXIT_OK, text
    assert "== profile default" in text and "== profile dev" in text
    assert list_backups(tmp_path / "profiles" / "dev")
    code, text = run(tmp_path, "backup", "--all", "--restore", name)
    assert code == EXIT_BAD_PARAMS
