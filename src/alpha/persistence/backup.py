"""Copies of the SQLite database (the backup command and schema upgrades).

SQLite's online backup copies a consistent snapshot page by page, also while
another process (``alpha serve``) has the database open. A restore runs the
same copy in the other direction, into the live database, after checking the
backup. Plain files only; nothing here leaves the data directory.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from alpha.persistence.schema import SCHEMA_VERSION


class BackupError(Exception):
    """A backup cannot be read or restored."""


@dataclass(frozen=True)
class BackupContents:
    schema_version: int | None
    tracks: int | None  # None when the backup has no tracks table


def _read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise BackupError(f"{path.name} does not exist")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy of ``source`` at ``target`` (written beside it first,
    then renamed, so a half-written copy never has the final name)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    partial.unlink(missing_ok=True)
    with closing(_read_only(source)) as src, closing(sqlite3.connect(partial)) as dst:
        src.backup(dst)
    partial.replace(target)


def backup_contents(path: Path) -> BackupContents:
    """Schema version and number of tracks, read without changing the file."""
    try:
        with closing(_read_only(path)) as db:
            tables = {r[0] for r in db.execute("select name from sqlite_master")}
            version = None
            if "meta" in tables:
                row = db.execute(
                    "select value from meta where key = 'schema_version'"
                ).fetchone()
                version = int(row[0]) if row and str(row[0]).isdigit() else None
            tracks = None
            if "tracks" in tables:
                tracks = int(db.execute("select count(*) from tracks").fetchone()[0])
            return BackupContents(version, tracks)
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"{path.name} is not a readable database: {exc}") from None


def stored_paths(path: Path) -> list[str]:
    """The original GPX files a database refers to (relative paths)."""
    with closing(_read_only(path)) as db:
        return [r[0] for r in db.execute("select stored_path from source_files")]


def restore_database(backup: Path, live: Path) -> BackupContents:
    """Replace the contents of ``live`` with ``backup`` after checking it: an
    intact SQLite file with a schema this ALPHA can open (an older one is
    upgraded on the next start)."""
    contents = backup_contents(backup)
    if contents.schema_version is None or contents.tracks is None:
        raise BackupError(f"{backup.name} is not an ALPHA database")
    if contents.schema_version > SCHEMA_VERSION:
        raise BackupError(
            f"{backup.name} has schema {contents.schema_version}; this ALPHA "
            f"knows up to {SCHEMA_VERSION}"
        )
    with closing(_read_only(backup)) as src:
        status = src.execute("pragma integrity_check").fetchone()[0]
        if status != "ok":
            raise BackupError(f"{backup.name} failed the integrity check: {status}")
        with closing(sqlite3.connect(live)) as dst:
            src.backup(dst)
    return contents
