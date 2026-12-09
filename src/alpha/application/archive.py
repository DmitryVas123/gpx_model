"""Import from a data-export archive (Phase 13.2): the ZIP that Strava or
Garmin send on "download your data".

The archive is untrusted input. It is read in place (nothing is extracted to
disk), names are only used as labels, every member is size-checked before
and while it is read, and nested ZIPs (Garmin packs its files that way) are
opened one level deep. GPX and FIT files are imported, also gzipped
(Strava's ``.gpx.gz`` and ``.fit.gz``); TCX files are counted and reported,
not read.
"""

import gzip
import io
import zipfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol

from alpha.application.tracks import ImportOutcome, Workspace, import_file
from alpha.gpx.reader import DEFAULT_MAX_BYTES, GpxReadError

MAX_NESTED_ZIP_BYTES = 2 * 1024**3  # a nested archive larger than this is skipped
CHUNK = 1 << 20


class _Readable(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


class ArchiveError(Exception):
    """The file is not a readable ZIP archive."""


@dataclass
class ArchiveOutcome:
    imported: list[tuple[str, ImportOutcome]] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)  # member, reason
    # Files ALPHA cannot read yet, by format ("fit", "tcx", ...).
    unsupported: Counter[str] = field(default_factory=Counter)

    @property
    def new(self) -> int:
        return sum(1 for _, o in self.imported if o.created)

    @property
    def known(self) -> int:
        return sum(1 for _, o in self.imported if not o.created)


def _kind(name: str) -> str | None:
    """'gpx', 'gpx.gz', 'fit', 'fit.gz', 'zip', or another track format; None
    for the rest."""
    lower = name.lower()
    for suffix, kind in (
        (".gpx.gz", "gpx.gz"),
        (".gpx", "gpx"),
        (".zip", "zip"),
        (".fit.gz", "fit.gz"),
        (".fit", "fit"),
        (".tcx.gz", "tcx"),
        (".tcx", "tcx"),
    ):
        if lower.endswith(suffix):
            return kind
    return None


def _read_limited(stream: _Readable, limit: int) -> bytes:
    """Read at most ``limit`` bytes; more is an error, never a truncation."""
    buffer = io.BytesIO()
    while chunk := stream.read(CHUNK):
        buffer.write(chunk)
        if buffer.tell() > limit:
            raise ValueError(f"larger than {limit // (1024 * 1024)} MB")
    return buffer.getvalue()


def _members(
    archive: zipfile.ZipFile, depth: int
) -> Iterator[tuple[str, str, bytes | None, str | None]]:
    """(label, kind, GPX or FIT bytes or None, error or None) for every track
    file."""
    for info in archive.infolist():
        if info.is_dir():
            continue
        label = PurePosixPath(info.filename).name or info.filename
        kind = _kind(info.filename)
        if kind is None:
            continue
        if kind == "zip":
            if depth >= 1:
                yield label, kind, None, "nested deeper than one level"
                continue
            if info.file_size > MAX_NESTED_ZIP_BYTES:
                yield label, kind, None, "nested archive too large"
                continue
            try:
                with (
                    archive.open(info) as inner_file,
                    zipfile.ZipFile(inner_file) as inner,
                ):
                    yield from _members(inner, depth + 1)
            except (zipfile.BadZipFile, OSError) as exc:
                yield label, kind, None, f"not a readable archive ({exc})"
            continue
        if kind not in ("gpx", "gpx.gz", "fit", "fit.gz"):
            yield label, kind, None, None
            continue
        if info.file_size > DEFAULT_MAX_BYTES and kind in ("gpx", "fit"):
            yield label, kind, None, "larger than the file limit"
            continue
        try:
            with archive.open(info) as raw:
                if kind.endswith(".gz"):
                    with gzip.GzipFile(fileobj=raw) as unzipped:
                        data = _read_limited(unzipped, DEFAULT_MAX_BYTES)
                else:
                    data = _read_limited(raw, DEFAULT_MAX_BYTES)
        except (ValueError, OSError, EOFError, zipfile.BadZipFile) as exc:
            yield label, kind, None, str(exc)
            continue
        yield label, kind, data, None


def import_archive(ws: Workspace, path: Path) -> ArchiveOutcome:
    """Import every GPX and FIT file of the archive; report what was skipped."""
    outcome = ArchiveOutcome()
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ArchiveError(
            f"{path.name} is not a readable ZIP archive: {exc}"
        ) from None
    with archive:
        for label, kind, data, error in _members(archive, 0):
            if error is not None:
                outcome.failed.append((label, error))
            elif data is None:
                outcome.unsupported[kind] += 1
            else:
                name = label[:-3] if kind.endswith(".gz") else label
                try:
                    outcome.imported.append((name, import_file(ws, name, data)))
                except GpxReadError as exc:
                    outcome.failed.append((name, f"{exc.code}: {exc.message}"))
    return outcome
