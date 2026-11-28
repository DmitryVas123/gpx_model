"""Geofabrik downloads over HTTPS (ADR-025).

Only ``download.geofabrik.de`` is contacted, and only on ``alpha get-osm
--yes``. The index and each region file are fetched whole; each file is
checked against the MD5 that Geofabrik publishes next to it. The server
learns which regions are downloaded, never the tracks.
"""

import hashlib
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

INDEX_URL = "https://download.geofabrik.de/index-v1.json"
HOST = "download.geofabrik.de"
HEADERS = {"User-Agent": "ALPHA-osm/1.0"}  # generic; nothing personal
TIMEOUT_S = 120.0
CHUNK = 1 << 20
_NAME = re.compile(r"[a-z0-9-]+-latest\.osm\.pbf")


class OsmDownloadError(Exception):
    """A download failed or did not verify."""


def _checked(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != HOST:
        raise OsmDownloadError(f"refusing to contact {parts.hostname!r}")
    return url


def _open(url: str, method: str = "GET") -> Any:
    request = urllib.request.Request(_checked(url), headers=HEADERS, method=method)
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT_S)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OsmDownloadError(f"cannot reach Geofabrik: {exc}") from None


def fetch_index() -> dict[str, Any]:
    with _open(INDEX_URL) as r:
        try:
            data = json.loads(r.read(50_000_000))
        except ValueError as exc:
            raise OsmDownloadError(f"the region index is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise OsmDownloadError("unexpected region index")
    return data


def file_size(url: str) -> int:
    with _open(url, "HEAD") as r:
        return int(r.headers.get("Content-Length", 0))


def download(
    url: str, directory: Path, progress: Callable[[int, int], None] | None = None
) -> tuple[Path, str]:
    """Download and verify one region file; returns (path, md5). The old file
    stays in place until the new one has verified."""
    name = url.rsplit("/", 1)[-1]
    if not _NAME.fullmatch(name):
        raise OsmDownloadError(f"not a region file name: {name!r}")
    with _open(url + ".md5") as r:
        expected = r.read(1000).decode("ascii", "replace").split()[0].lower()
    if not re.fullmatch(r"[0-9a-f]{32}", expected):
        raise OsmDownloadError("the published checksum is not an MD5")
    directory.mkdir(parents=True, exist_ok=True)
    out = directory / name
    partial = out.with_suffix(out.suffix + ".part")
    digest = hashlib.md5(usedforsecurity=False)
    done = 0
    with _open(url) as r, partial.open("wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        while chunk := r.read(CHUNK):
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, total)
    if digest.hexdigest() != expected:
        partial.unlink(missing_ok=True)
        raise OsmDownloadError(f"{name}: checksum mismatch; nothing replaced")
    partial.replace(out)
    return out, expected
