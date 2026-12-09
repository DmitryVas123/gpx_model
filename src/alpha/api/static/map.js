// Offline map for the local page (Phase 9, ADR-022).
//
// Everything is served by ALPHA itself: MapLibre, the PMTiles reader, the
// basemap style, fonts and icons (vendor/), the basemap file (/map/...),
// and the track coordinates (/tracks/{id}/geometry). Nothing is loaded from
// the internet. Server data reaches the page only as numbers and as text
// through textContent; no HTML is built from it.

import * as maplibregl from "./vendor/maplibre-gl/maplibre-gl.mjs";
import { currentLanguage, t } from "./js/i18n.js";

const { pmtiles, basemaps } = window; // classic scripts loaded before this module

// The {fontstack} and {range} tokens must stay literal: new URL() would
// percent-encode the braces, so only the folder goes through it.
const GLYPHS = new URL("./vendor/basemaps-assets/fonts/", import.meta.url).href + "{fontstack}/{range}.pbf";
const SPRITE = new URL("./vendor/basemaps-assets/sprites/v4/light", import.meta.url).href;
const BASEMAP = new URL("/map/basemap.pmtiles", location.href).href;

let info = null; // GET /map/info
let protocolAdded = false;

async function mapInfo() {
  if (info === null) {
    const response = await fetch("/map/info");
    info = response.ok ? await response.json() : { basemap: false, attribution: "" };
  }
  return info;
}

async function style() {
  const i = await mapInfo();
  const background = getComputedStyle(document.body).getPropertyValue("--bg").trim() || "#f7f7f5";
  if (!i.basemap) {
    return { version: 8, glyphs: GLYPHS, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": background } }] };
  }
  if (!protocolAdded) {
    maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tile);
    protocolAdded = true;
  }
  return {
    version: 8,
    glyphs: GLYPHS,
    sprite: SPRITE,
    sources: {
      protomaps: { type: "vector", url: `pmtiles://${BASEMAP}`, attribution: i.attribution },
    },
    layers: basemaps.layers("protomaps", basemaps.namedFlavor("light"), { lang: currentLanguage() }),
  };
}

const css = (name) => getComputedStyle(document.body).getPropertyValue(name).trim();

// Gradient bands exactly as in the profile strip (index.html BANDS).
const BAND_LIMITS = [[5, "--g0"], [15, "--g1"], [25, "--g2"], [40, "--g3"], [60, "--g4"], [Infinity, "--g5"]];
function bandColor(gradient) {
  if (gradient == null) return css("--line");
  return css(BAND_LIMITS.find(([hi]) => Math.abs(gradient) < hi)[1]);
}

// One line feature per run of vertices whose bin has the same colour.
// colorOf(bin) returns a colour; bins are profile bins or path bins (both
// on the profile axis, ADR-022, ADR-025).
function coloured(geometry, bins, colorOf) {
  const features = [];
  const binAt = (d) => {
    let lo = 0, hi = bins.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (bins[mid].start_distance_m <= d) lo = mid; else hi = mid - 1; }
    return bins[lo];
  };
  for (const part of geometry.parts) {
    let run = null;
    for (let k = 1; k < part.lat_deg.length; k++) {
      const mid = (part.distance_m[k - 1] + part.distance_m[k]) / 2;
      const color = bins.length ? colorOf(binAt(mid)) : css("--accent");
      const a = [part.lon_deg[k - 1], part.lat_deg[k - 1]], b = [part.lon_deg[k], part.lat_deg[k]];
      if (run && run.properties.color === color) run.geometry.coordinates.push(b);
      else { run = { type: "Feature", properties: { color }, geometry: { type: "LineString", coordinates: [a, b] } }; features.push(run); }
    }
  }
  return { type: "FeatureCollection", features };
}

function lineOf(geometry, color) {
  return {
    type: "FeatureCollection",
    features: geometry.parts.map((p) => ({
      type: "Feature", properties: { color },
      geometry: { type: "LineString", coordinates: p.lon_deg.map((lon, i) => [lon, p.lat_deg[i]]) },
    })),
  };
}

// Position at a distance along the track (linear between kept vertices).
function positionAt(geometry, d) {
  for (const p of geometry.parts) {
    const ds = p.distance_m;
    if (!ds.length || d < ds[0] || d > ds[ds.length - 1]) continue;
    let k = 1;
    while (k < ds.length - 1 && ds[k] < d) k++;
    const span = ds[k] - ds[k - 1], f = span > 0 ? (d - ds[k - 1]) / span : 0;
    return [p.lon_deg[k - 1] + f * (p.lon_deg[k] - p.lon_deg[k - 1]), p.lat_deg[k - 1] + f * (p.lat_deg[k] - p.lat_deg[k - 1])];
  }
  return null;
}

function nearestDistance(geometry, lngLat) {
  let best = null, bestD = Infinity;
  const cos = Math.cos((lngLat.lat * Math.PI) / 180);
  for (const p of geometry.parts) {
    for (let i = 0; i < p.lat_deg.length; i++) {
      const dx = (p.lon_deg[i] - lngLat.lng) * cos, dy = p.lat_deg[i] - lngLat.lat;
      const dd = dx * dx + dy * dy;
      if (dd < bestD) { bestD = dd; best = p.distance_m[i]; }
    }
  }
  return best;
}

// The map's own control labels in the page language (16.1).
function mapLocale() {
  return {
    "NavigationControl.ZoomIn": t("Zoom in"), "NavigationControl.ZoomOut": t("Zoom out"),
    "NavigationControl.ResetBearing": t("Drag to rotate map, click to reset north"),
    "AttributionControl.ToggleAttribution": t("Toggle attribution"),
    "AttributionControl.MapFeedback": t("Map feedback"),
    "Map.Title": t("Map"), "Marker.Title": t("Map marker"),
  };
}

async function createMap(container, note, geometry) {
  container.replaceChildren();
  const map = new maplibregl.Map({
    container, style: await style(), attributionControl: { compact: true }, locale: mapLocale(),
    bounds: geometry.bbox_deg, fitBoundsOptions: { padding: 30 },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
  map.addControl(new maplibregl.ScaleControl({ unit: "metric" }));
  // An invalid style never fires "load": report it instead of waiting forever.
  await new Promise((resolve, reject) => {
    map.once("load", resolve);
    map.once("error", (e) => { if (!map.loaded()) reject(e.error || e); });
  }).catch((e) => { note.textContent = t("Map error: ") + (e.message || e); throw e; });
  return map;
}

function addLine(map, id, data, width) {
  map.addSource(id, { type: "geojson", data });
  map.addLayer({ id, type: "line", source: id, layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "color"], "line-width": width } });
}

// Start (filled) and end (ring) of each track, so a walk begun elsewhere on
// a loop shows (Phase 16.1). Circles only: a plain background has no fonts.
function addEnds(map, tracks) {
  const features = [];
  for (const [geometry, color] of tracks) {
    const first = geometry.parts[0], last = geometry.parts[geometry.parts.length - 1];
    if (!first?.lat_deg.length || !last?.lat_deg.length) continue;
    const point = (p, i, end) => ({ type: "Feature", properties: { color, end },
      geometry: { type: "Point", coordinates: [p.lon_deg[i], p.lat_deg[i]] } });
    features.push(point(first, 0, false), point(last, last.lat_deg.length - 1, true));
  }
  map.addSource("ends", { type: "geojson", data: { type: "FeatureCollection", features } });
  // The end is a larger hollow ring, so on a loop the start dot shows inside it.
  map.addLayer({ id: "ends", type: "circle", source: "ends", paint: {
    "circle-radius": ["case", ["get", "end"], 11, 6], "circle-stroke-width": ["case", ["get", "end"], 3, 2],
    "circle-stroke-color": ["case", ["get", "end"], ["get", "color"], css("--panel")],
    "circle-color": ["case", ["get", "end"], "rgba(0, 0, 0, 0)", ["get", "color"]] } });
}

let current = null; // { map, geometry, marker, note }
const GRADIENT_NOTE = () => t("Track coloured by gradient, as in the profile below.");

// The track of the detail view, coloured like the profile strip. onHover(d)
// is called with the distance under the pointer, or null.
export async function showTrack(container, note, trackId, bins, onHover) {
  current?.map.remove();
  current = null;
  const response = await fetch(`/tracks/${trackId}/geometry`);
  if (!response.ok) { note.textContent = t("Map: the track geometry could not be loaded."); return; }
  const geometry = await response.json();
  if (!geometry.bbox_deg) { note.textContent = t("Map: this track has no points."); return; }
  const map = await createMap(container, note, geometry);
  addLine(map, "track", coloured(geometry, bins, (b) => bandColor(b.gradient_percent)), 4);
  const marker = new maplibregl.Marker({ color: css("--accent") });
  current = { map, geometry, marker, note, bins };
  map.on("mousemove", "track", (e) => onHover(nearestDistance(geometry, e.lngLat)));
  map.on("mouseleave", "track", () => onHover(null));
  map.on("mouseenter", "track", () => { map.getCanvas().style.cursor = "crosshair"; });
  note.textContent = GRADIENT_NOTE() + (await basemapNote());
}

async function basemapNote() {
  return (await mapInfo()).basemap
    ? " " + t("Map: offline file.")
    : " " + t("No offline basemap yet: the background is plain. A map of the areas around your tracks is "
      + "downloaded once with 'alpha get-map --yes' in a terminal ('alpha get-map' first shows its size).");
}

// Recolour the current track. bins = null goes back to the gradient of the
// profile bins; otherwise varOf(bin) names a CSS colour token of the page
// (e.g. "--p-path"), and text replaces the note. Returns false without a map.
export async function colourTrack(bins, varOf, text) {
  if (!current) return false;
  const data = bins
    ? coloured(current.geometry, bins, (b) => css(varOf(b)))
    : coloured(current.geometry, current.bins, (b) => bandColor(b.gradient_percent));
  current.map.getSource("track").setData(data);
  current.note.textContent = (bins ? text : GRADIENT_NOTE()) + (await basemapNote());
  return true;
}

// Marker at a distance along the current track (from the profile), or hidden.
export function setMarker(d) {
  if (!current) return;
  const at = d == null ? null : positionAt(current.geometry, d);
  if (at) current.marker.setLngLat(at).addTo(current.map); else current.marker.remove();
}

// A comparison: plan (A) and activity (B) together.
export async function showComparison(container, note, a, b) {
  const [ga, gb] = await Promise.all([a, b].map(async (id) => {
    const r = await fetch(`/tracks/${id}/geometry`);
    return r.ok ? r.json() : null;
  }));
  if (!ga?.bbox_deg || !gb?.bbox_deg) { note.textContent = t("Map: a track geometry could not be loaded."); return; }
  const bbox = [Math.min(ga.bbox_deg[0], gb.bbox_deg[0]), Math.min(ga.bbox_deg[1], gb.bbox_deg[1]),
    Math.max(ga.bbox_deg[2], gb.bbox_deg[2]), Math.max(ga.bbox_deg[3], gb.bbox_deg[3])];
  const map = await createMap(container, note, { bbox_deg: bbox });
  addLine(map, "a", lineOf(ga, css("--muted")), 6);
  addLine(map, "b", lineOf(gb, css("--accent")), 3);
  addEnds(map, [[ga, css("--muted")], [gb, css("--accent")]]);
  note.textContent = t("Grey: A (#{a}); blue: B (#{b}).", { a, b }) + " "
    + t("Filled circle: start; ring: end.");
}
