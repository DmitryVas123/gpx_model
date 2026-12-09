// Path type and surface (Phase 10, ADR-025): what OpenStreetMap contributors
// have mapped near the track. Descriptive only, never a difficulty or safety
// rating. Keys are ALPHA's fixed categories; the colour tokens come from these
// tables, never from server data.

import { api, elevationQuery, state } from "./api.js";
import { command, el, hm, km, metres, pct, showError, signed, table, num } from "./dom.js";
import { explainBlock } from "./explain.js";
import { t } from "./i18n.js";

export const PATH_TYPES = {
  path: ["footpath", "--p-path"], track: ["track", "--p-track"], road: ["road", "--p-road"],
  steps: ["steps", "--p-steps"], cycleway: ["cycle way", "--p-cycleway"], other: ["other way", "--p-other"],
};
export const SURFACES = {
  unpaved: ["unpaved", "--s-unpaved"], paved: ["paved", "--s-paved"], unknown: ["no surface mapped", "--s-unknown"],
};
const NOT_MATCHED = {
  unmatched: ["no mapped way near", "--p-none"], not_covered: ["outside the OpenStreetMap data", "--line"],
};
const entry = (names, key) => names[key] || (names === PATH_TYPES ? PATH_TYPES.other : SURFACES.unknown);
const NO_DATA = () => el("span", {}, t("No OpenStreetMap data yet. Path type and surface come from OpenStreetMap, "
  + "downloaded once for the areas around your tracks. In a terminal:"), " ", command("alpha get-osm"), " ",
  t("shows which regions (nothing is sent);"), " ", command("alpha get-osm --yes"), " ", t("downloads them."));

// { report, missing, error } for one track; missing: no OSM data at all.
export async function loadPaths(id) {
  if (state.osmData === false) return { report: null, missing: true, error: null }; // asked once (/health)
  try {
    return { report: await api(`/tracks/${id}/paths?${elevationQuery()}`), missing: false, error: null };
  } catch (e) {
    const missing = e.code === "OSM_DATA_MISSING";
    return { report: null, missing, error: missing ? null : e };
  }
}

// [label, metres] for a path summary, largest first, with the unmatched parts.
function shares(summary, names) {
  const by = names === PATH_TYPES ? summary.by_category_m : summary.by_surface_group_m;
  const rows = Object.entries(by).map(([k, m]) => [t(entry(names, k)[0]), m]);
  if (summary.unmatched_m > 0) rows.push([t(NOT_MATCHED.unmatched[0]), summary.unmatched_m]);
  if (summary.not_covered_m > 0) rows.push([t(NOT_MATCHED.not_covered[0]), summary.not_covered_m]);
  return rows.sort((a, b) => b[1] - a[1]);
}

function binStyle(mode, b) {
  if (b.status !== "matched") return NOT_MATCHED[b.status] || NOT_MATCHED.unmatched;
  return mode === "path" ? entry(PATH_TYPES, b.category) : entry(SURFACES, b.surface_group);
}

// Recolour the map's track: "gradient", "path", or "surface". Fills the legend.
export async function colourMap(mapModule, mode, report, legend) {
  if (mode === "gradient" || !report) {
    await mapModule.colourTrack(null);
    legend.replaceChildren();
    return;
  }
  const text = mode === "path"
    ? t("Track coloured by path type as mapped in OpenStreetMap (matched within {d} m); the profile below stays coloured by gradient.", { d: report.params.max_distance_m })
    : t("Track coloured by surface as mapped in OpenStreetMap (matched within {d} m); the profile below stays coloured by gradient.", { d: report.params.max_distance_m });
  const drawn = await mapModule.colourTrack(report.bins, (b) => binStyle(mode, b)[1], text);
  if (!drawn) return;
  const present = new Set(report.bins.map((b) => binStyle(mode, b)[0]));
  const all = [...Object.values(mode === "path" ? PATH_TYPES : SURFACES), ...Object.values(NOT_MATCHED)];
  legend.replaceChildren(...all.filter(([label]) => present.has(label)).map(([label, color]) =>
    el("span", {}, el("span", { class: "swatch", style: `background: var(${color})` }), t(label))));
}

// Climb sections, with the two largest path types and surfaces when known.
// others: Map of a climb's rounded start (m) to the number of other walks up
// it (Phase 16.3), or null while unknown.
export function climbTable(climbs, paths, others = null) {
  const top = (rows, total) => rows.slice(0, 2).map(([label, m]) => `${label} ${pct(m, total)}`).join(", ");
  const headers = [[t("Direction")], [t("From km"), true], [t("Length"), true], [t("Change"), true],
    [t("Mean"), true], [t("Steepest 50 m"), true]];
  // Recorded activities: elapsed time on each climb (stops included) and its rate.
  const timed = climbs.some((c) => c.elapsed_s != null);
  if (timed) headers.push([t("Elapsed"), true], [t("m/h (elapsed)"), true]);
  if (others) headers.push([t("Other walks"), true]);
  if (paths) headers.push([t("Path type (as mapped)")], [t("Surface (as mapped)")]);
  const rows = climbs.map((c) => {
    const p = paths?.climb_sections.find((x) => x.direction === c.direction
      && Math.abs(x.start_distance_m - c.start_distance_m) < 1);
    const pathCells = paths ? [el("td", {}, p ? top(shares(p.paths, PATH_TYPES), p.paths.total_m) : "–"),
      el("td", {}, p ? top(shares(p.paths, SURFACES), p.paths.total_m) : "–")] : [];
    return el("tr", {}, el("td", {}, t(c.direction)),
      el("td", { class: "num" }, num((c.start_distance_m / 1000), 2)),
      el("td", { class: "num" }, km(c.end_distance_m - c.start_distance_m)),
      el("td", { class: "num" }, (c.direction === "up" ? "+" : "−") + metres(c.elevation_change_m)),
      el("td", { class: "num" }, num(c.mean_gradient_percent, 0) + " %"),
      el("td", { class: "num" }, num(c.max_bin_gradient_percent, 0) + " %"),
      ...(timed ? [el("td", { class: "num" }, hm(c.elapsed_s)),
        el("td", { class: "num" }, c.rate_m_h == null ? "–" : String(c.rate_m_h))] : []),
      ...(others ? [el("td", { class: "num" }, c.direction !== "up" ? ""
        : String(others.get(Math.round(c.start_distance_m)) ?? "–"))] : []),
      ...pathCells);
  });
  if (!climbs.length) rows.push(el("tr", {}, el("td", { colspan: String(headers.length), class: "muted" }, t("none"))));
  return el("div", { class: "scroll" }, table(headers, rows));
}

// The Paths tab of one track.
export function renderPaths(box, id, info) {
  if (info.missing) { box.replaceChildren(el("p", { class: "muted" }, NO_DATA())); return; }
  if (info.error) { showError(box, info.error); return; }
  const r = info.report, total = r.total;
  const shareTable = (title, rows) => table([[title], [t("Distance"), true], [t("Share"), true]],
    rows.map(([label, m]) => el("tr", {}, el("td", {}, label), el("td", { class: "num" }, km(m)),
      el("td", { class: "num" }, pct(m, total.total_m)))));
  const regions = r.source.regions.map((x) => x.name).join(", ");
  box.replaceChildren(
    el("p", {}, t("Matched to a mapped way within {d} m: {matched} of {total} ({share}).",
      { d: r.params.max_distance_m, matched: km(total.matched_m), total: km(total.total_m),
        share: pct(total.matched_m, total.total_m) })),
    shareTable(t("Path type"), shares(total, PATH_TYPES)),
    el("div", { style: "height:12px" }),
    shareTable(t("Surface"), shares(total, SURFACES)),
    el("p", { class: "muted" }, r.note),
    el("p", { class: "muted" }, t("OpenStreetMap data") + (regions ? ` (${regions})` : "")
      + (r.source.created_utc ? t(", prepared {date}", { date: r.source.created_utc.slice(0, 10) }) : "") + ". "
      + (r.source.attribution || "© OpenStreetMap contributors (ODbL)")),
    explainBlock(`/tracks/${id}/explanation`,
      new URLSearchParams({ topic: "paths", elevation: state.elevation }), t("Explain path type and surface")));
}

// Path type and surface of B against A: shares are of each track's whole
// length, so unmatched parts stay visible.
export async function renderPathComparison(box, a, b) {
  let r;
  if (state.osmData === false) { box.replaceChildren(el("p", { class: "muted" }, NO_DATA())); return; }
  try {
    r = await api(`/comparisons/paths?a=${a}&b=${b}&${elevationQuery()}`);
  } catch (e) {
    if (e.code === "OSM_DATA_MISSING") box.replaceChildren(el("p", { class: "muted" }, NO_DATA()));
    else showError(box, e);
    return;
  }
  const share = (v) => (v == null ? "" : ` (${Math.round(100 * v)} %)`);
  const compareTable = (title, rows, names) => table(
    [[title], ["A", true], ["B", true], ["B − A", true]],
    rows.map((x) => el("tr", {}, el("td", {}, t(entry(names, x.key)[0])),
      el("td", { class: "num" }, km(x.a_m) + share(x.a_share)),
      el("td", { class: "num" }, km(x.b_m) + share(x.b_share)),
      el("td", { class: "num" }, signed(x.delta_m, km)))));
  const coverage = (label, c) => el("li", {}, t(
    "{label}: matched {matched} of {total} ({share}); no mapped way near {unmatched}; outside the OpenStreetMap data {outside}",
    { label, matched: km(c.matched_m), total: km(c.total_m), share: pct(c.matched_m, c.total_m),
      unmatched: km(c.unmatched_m), outside: km(c.not_covered_m) }));
  box.replaceChildren(
    compareTable(t("Path type"), r.by_category, PATH_TYPES),
    compareTable(t("Surface"), r.by_surface_group, SURFACES),
    el("ul", { class: "notes" }, coverage(`A (#${r.a.id})`, r.coverage.a), coverage(`B (#${r.b.id})`, r.coverage.b)),
    el("p", { class: "muted" }, t("Shares are of each track's whole length. ") + r.note),
    el("p", { class: "muted" }, r.source.attribution || "© OpenStreetMap contributors (ODbL)"));
}
