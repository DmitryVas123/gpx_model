"""Historical weather from the Open-Meteo archive (Phase 12.3, ADR-029).

The only package besides ``dem``, ``llm``, ``basemap``, and ``osm`` that
contacts the network, and only on explicit request (``alpha weather ID
--yes``, or ``POST /tracks/{id}/weather`` after a confirmation on the
page). It sends a location snapped to a 0.1 degree grid and dates, never
the track.
"""

from alpha.weather.openmeteo import (
    ATTRIBUTION,
    HOST,
    LICENCE_URL,
    MODEL,
    SOURCE_URL,
    ArchiveResult,
    WeatherDownloadError,
    fetch_hourly,
)

__all__ = [
    "ATTRIBUTION",
    "HOST",
    "LICENCE_URL",
    "MODEL",
    "SOURCE_URL",
    "ArchiveResult",
    "WeatherDownloadError",
    "fetch_hourly",
]
