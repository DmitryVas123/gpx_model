"""Backups of a data directory (a profile): the database and the original GPX
files.

-   ``create_backup``: a consistent copy of ``alpha.db`` in
    ``<data dir>/backups/alpha-<UTC time>-<reason>.db``, and every original
    GPX file into ``backups/files/`` (named by content hash, so each file is
    copied once, however many backups refer to it).
-   ``restore_backup``: checks the backup, copies the current database first
    (``before-restore``), then restores it and puts back the original files
    it refers to that are missing.
-   Schema upgrades copy the database first on their own
    (``before-schema-<n>``, ``alpha.persistence``).

Caches that can be downloaded again (DEM tiles, map, OSM) are not copied.
"""

import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from alpha.application.tracks import DATABASE_FILENAME
from alpha.persistence import (
    BACKUP_DIRNAME,
    BackupContents,
    BackupError,
    backup_contents,
    backup_path,
    copy_database,
    restore_database,
    stored_paths,
)

FILES_DIRNAME = "files"
_NAME = re.compile(r"alpha-(\d{8}-\d{6})-([a-z0-9-]+)\.db")


@dataclass(frozen=True)
class BackupInfo:
    name: str  # file name in backups/
    created_utc: datetime
    reason: str  # manual, before-restore, before-schema-<n>
    size_bytes: int
    contents: BackupContents | None  # None when the file cannot be read


@dataclass(frozen=True)
class BackupOutcome:
    backup: BackupInfo
    files_copied: int  # new original files in backups/files/
    files_total: int


@dataclass(frozen=True)
class RestoreOutcome:
    restored: BackupInfo
    safety: BackupOutcome  # the copy of the database made just before
    files_restored: int
    files_missing: tuple[str, ...]  # referred to, but in neither place


def _folder(root: Path) -> Path:
    return root / BACKUP_DIRNAME


def _info(path: Path) -> BackupInfo:
    m = _NAME.fullmatch(path.name)
    if m is None:
        raise BackupError(f"{path.name} is not a backup name")
    created = datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=UTC)
    try:
        contents: BackupContents | None = backup_contents(path)
    except BackupError:
        contents = None
    return BackupInfo(path.name, created, m.group(2), path.stat().st_size, contents)


def create_backup(root: Path, reason: str = "manual") -> BackupOutcome:
    database = root / DATABASE_FILENAME
    if not database.is_file():
        raise BackupError(f"no database in {root.name or root}: nothing to back up")
    target = backup_path(root, reason)
    copy_database(database, target)
    pool = _folder(root) / FILES_DIRNAME
    pool.mkdir(parents=True, exist_ok=True)
    copied = total = 0
    originals = [
        *(root / FILES_DIRNAME).glob("*.gpx"),
        *(root / FILES_DIRNAME).glob("*.fit"),
    ]
    for original in sorted(originals):
        total += 1
        kept = pool / original.name
        if not kept.exists():
            partial = kept.with_name(kept.name + ".partial")
            shutil.copyfile(original, partial)
            partial.replace(kept)
            copied += 1
    return BackupOutcome(_info(target), copied, total)


def list_backups(root: Path) -> list[BackupInfo]:
    """Newest first."""
    folder = _folder(root)
    if not folder.is_dir():
        return []
    paths = [p for p in folder.glob("alpha-*.db") if _NAME.fullmatch(p.name)]
    # Same second: the file written last is the newer one.
    paths.sort(key=lambda p: (_info_time(p), p.stat().st_mtime_ns), reverse=True)
    return [_info(p) for p in paths]


def _info_time(path: Path) -> str:
    m = _NAME.fullmatch(path.name)
    return m.group(1) if m else ""


def restore_backup(root: Path, name: str) -> RestoreOutcome:
    """Restore the backup ``name`` (a file name from ``list_backups``)."""
    if not _NAME.fullmatch(name):  # a plain name: no paths, no other files
        raise BackupError(f"{name!r} is not a backup name (see alpha backup --list)")
    source = _folder(root) / name
    if not source.is_file():
        raise BackupError(f"no backup {name} (see alpha backup --list)")
    info = _info(source)
    if info.contents is None:
        raise BackupError(f"{name} cannot be read")
    safety = create_backup(root, "before-restore")
    restore_database(source, root / DATABASE_FILENAME)
    restored = 0
    lost: list[str] = []
    pool = _folder(root) / FILES_DIRNAME
    for relative in stored_paths(root / DATABASE_FILENAME):
        target = root / relative
        if target.exists():
            continue
        kept = pool / Path(relative).name
        if kept.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(kept, target)
            restored += 1
        else:
            lost.append(relative)
    return RestoreOutcome(info, safety, restored, tuple(lost))
