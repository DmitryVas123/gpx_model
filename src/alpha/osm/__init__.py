"""OpenStreetMap path data: Geofabrik regions, download, reader (ADR-025)."""

from alpha.osm.geofabrik import OsmDownloadError, download, fetch_index, file_size
from alpha.osm.reader import has_cache, load, read_ways, save
from alpha.osm.regions import Region, covering, regions_from_index

__all__ = [
    "OsmDownloadError",
    "Region",
    "covering",
    "download",
    "fetch_index",
    "file_size",
    "has_cache",
    "load",
    "read_ways",
    "regions_from_index",
    "save",
]
