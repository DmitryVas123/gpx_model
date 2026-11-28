"""Protomaps daily builds over HTTPS range requests (ADR-023).

Only two hosts are contacted, and only on ``alpha get-map --yes`` or while
planning it: the build list and the build archive itself. The server sees
which byte ranges are read, so it learns roughly which map tiles (areas)
are wanted, never the tracks.
"""

import json
import re
import urllib.error
import urllib.request
from datetime import date, timedelta
from urllib.parse import urlsplit

from alpha.basemap.extract import ExtractError, GetBytes

BUILDS_URL = "https://build-metadata.protomaps.dev/builds.json"
BUILD_URL = "https://build.protomaps.com/{key}"
HOSTS = ("build-metadata.protomaps.dev", "build.protomaps.com")
TIMEOUT_S = 60.0
# A generic client name; some CDNs refuse Python's default. Nothing personal.
HEADERS = {"User-Agent": "ALPHA-basemap/1.0"}
_KEY = re.compile(r"(\d{8})\.pmtiles")


def _checked(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise ExtractError(f"refusing to contact {parts.hostname!r}")
    return url


def latest_build(today: date, min_age_days: int = 1) -> tuple[str, str]:
    """(key, basemap version) of the newest build at least ``min_age_days``
    old, so it is completely uploaded."""
    try:
        request = urllib.request.Request(_checked(BUILDS_URL), headers=HEADERS)
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as r:
            builds = json.loads(r.read(2_000_000))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ExtractError(f"cannot read the Protomaps build list: {exc}") from None
    newest = today - timedelta(days=min_age_days)
    usable = []
    for build in builds if isinstance(builds, list) else []:
        key = str(build.get("key", ""))
        if (m := _KEY.fullmatch(key)) is None:
            continue  # plain file names only
        built = date(int(m[1][:4]), int(m[1][4:6]), int(m[1][6:]))
        if built <= newest:
            usable.append((key, str(build.get("version", ""))))
    if not usable:
        raise ExtractError("no usable Protomaps build in the list")
    return max(usable)


def ranges(key: str) -> GetBytes:
    """Byte ranges of one build; each response must be exactly those bytes."""
    if _KEY.fullmatch(key) is None:
        raise ExtractError(f"not a build name: {key!r}")
    url = _checked(BUILD_URL.format(key=key))

    def get(offset: int, length: int) -> bytes:
        request = urllib.request.Request(
            url, headers={**HEADERS, "Range": f"bytes={offset}-{offset + length - 1}"}
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as r:
                if r.status != 206:
                    raise ExtractError(f"server ignored the range (HTTP {r.status})")
                data: bytes = r.read(length + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ExtractError(f"download failed: {exc}") from None
        if len(data) != length:
            raise ExtractError(f"expected {length} bytes, got {len(data)}")
        return data

    return get
