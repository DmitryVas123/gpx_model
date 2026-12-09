// The selected track: a header with corrections, and tabs (Phase 11.1).

import { api, loadTracks, patchTrack, state, trackItem } from "./api.js";
import { renderDem } from "./dem.js";
import { button, el, hm, km, metres, metric, seriesNote, showError, trackName } from "./dom.js";
import { contextPicker, seasonLabel } from "./context.js";
import { explainBlock } from "./explain.js";
import { icon } from "./icons.js";
import { climbStrip, gradientHistogram, timeSplit } from "./infographics.js";
import { t } from "./i18n.js";
import { pacingBlock } from "./pacing.js";
import { sameLineBlock } from "./same_line.js";
import { climbTable, colourMap, loadPaths, renderPaths } from "./paths.js";
import { climbWalks, loadClimbs, otherWalks } from "./climbs.js";
import { renderProfile } from "./profile.js";
import { routeNote, wayBackPicker } from "./route.js";
import { renderScenarios } from "./scenarios.js";
import { issueLabel, noteText } from "./notes.js";
import { weatherBlock } from "./weather.js";

export const TABS = [
  ["overview", "Overview"], ["map", "Map & profile"], ["paths", "Paths"],
  ["elevation", "Elevation"], ["scenarios", "Scenarios"],
];

// The map is an ES module of its own; without it (e.g. no WebGL) the page works.
const mapModule = import("../map.js");
let cache = null; // { id, elevation, analysis, paths: Promise }
let mapColour = "gradient"; // kept across tracks
let renderToken = 0;

export function invalidateDetail() {
  cache = null;
}

// refresh(): re-render the current route after a change (edit, DEM added).
export async function renderDetail(panel, id, tab, refresh) {
  const token = ++renderToken;
  if (id == null) {
    panel.replaceChildren(el("div", { class: "empty" },
      el("p", {}, state.tracks.length ? t("Select a track in the list.") : t("No tracks yet."))
      , el("p", {}, t("Import GPX or FIT files with the button at the top, or drop them anywhere on this page."))));
    return;
  }
  const item = trackItem(id);
  if (!item) { panel.replaceChildren(el("p", { class: "empty" }, t("Track #{id} not found.", { id }))); return; }
  if (!cache || cache.id !== id || cache.elevation !== state.elevation) {
    panel.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
    try {
      const analysis = await api(`/tracks/${id}?elevation=${encodeURIComponent(state.elevation)}`);
      cache = { id, elevation: state.elevation, analysis, paths: loadPaths(id) };
    } catch (e) {
      if (token !== renderToken) return;
      if (e.code === "DEM_PROFILE_MISSING") demMissing(panel, item.record, id);
      else showError(panel, e);
      return;
    }
    if (token !== renderToken) return; // another track was chosen meanwhile
  }
  const active = TABS.some(([key]) => key === tab) ? tab : "overview";
  const body = el("div", {});
  // Every tab but the map shows the hike's shape under the header (the map
  // tab has the full profile, linked to the map).
  const shapeChart = el("div", {});
  const shapeLegend = el("div", { class: "legend" });
  const shape = el("div", { class: "shape" }, shapeChart, shapeLegend);
  panel.replaceChildren(...[
    header(item.record, cache.analysis, refresh),
    active === "map" ? null : shape,
    el("nav", { class: "tabs", "aria-label": t("Track details") }, ...TABS.map(([key, label]) =>
      el("a", { href: `#/track/${id}/${key}`, class: key === active ? "active" : null }, icon(key), t(label)))),
    body].filter(Boolean));
  if (active !== "map") renderProfile(shapeChart, shapeLegend, cache.analysis, () => {}, { compact: true });
  panel.querySelector(".tabs a.active")?.scrollIntoView({ block: "nearest", inline: "nearest" }); // narrow windows
  const changed = async () => { invalidateDetail(); await loadTracks(); refresh(); };
  if (active === "overview") overview(body, item, cache.analysis);
  else if (active === "map") await mapTab(body, id, cache);
  else if (active === "paths") renderPaths(body, id, await cache.paths);
  else if (active === "elevation") await renderDem(body, id, changed);
  else renderScenarios(body, id);
}

// The chosen terrain model (header) has no elevation for this track yet: offer
// the recorded elevation, or the Elevation tab where it can be added.
function demMissing(panel, record, id) {
  panel.replaceChildren(el("div", { class: "detail-head" }, el("h2", {}, trackName(record)),
    ...demFallback(t("There is no {name} elevation for this track yet.", { name: demName() }), id)));
}

const demName = () => (document.getElementById("elevation")?.selectedOptions[0]?.textContent || state.elevation)
  .replace(/^DEM:\s*/, "");

// Shared with Compare: offer the recorded elevation, or the Elevation tab of
// the track that lacks the terrain model (UX review 2, F6).
export function demFallback(text, id) {
  const useRecorded = (hash) => {
    const select = document.getElementById("elevation");
    if (hash) location.hash = hash;
    select.value = "recorded";
    select.dispatchEvent(new Event("change"));
  };
  return [el("p", {}, text), el("div", { class: "row" },
    button(t("Use the recorded elevation"), () => useRecorded(null), { class: "primary" }, "check"),
    id == null ? null : button(t("Add it in the Elevation tab…"), () => useRecorded(`#/track/${id}/elevation`), {},
      "elevation"))];
}

export function demMissingText(id) {
  return t("There is no {name} elevation for #{id} yet.", { name: demName(), id });
}

// "Seems to have followed plan #15" (Phase 13.3): asked only when plans exist;
// the user links it, nothing is linked automatically.
function planSuggestion(record, save) {
  const box = el("div", { class: "suggestion" });
  if (!state.tracks.some((i) => i.record.kind.value === "planned")) return null;
  api(`/tracks/${record.id}/plan-suggestions`).then((r) => {
    const best = r.suggestions[0];
    if (!best || best.linked) return;
    box.append(icon("compare"), el("span", {}, t("Seems to have followed {plan}: {a} % of this activity is on it, "
      + "{b} % of the plan was walked.", { plan: `#${best.plan_id} ${best.name || t("(unnamed)")}`,
      a: Math.round(best.activity_on_plan * 100), b: Math.round(best.plan_walked * 100) })),
    button(t("Link to #{id}", { id: best.plan_id }), () => save({ planned_track_id: best.plan_id }), {}, "check"));
  }).catch(() => {}); // a suggestion is optional
  return box;
}

// The same question from the plan (Phase 15.4): activities that seem to have
// followed it and are not linked to it, each with "Link"; nothing is linked
// automatically. One linked to another plan says so, and moving its link is
// asked first. The activities linked to the plan are listed too.
let justLinked = null; // {plan, track}: shown once after the header is redrawn
function activitySuggestions(record, refresh) {
  if (!state.tracks.some((i) => i.record.kind.value === "activity")) return null;
  const box = el("div", { class: "suggestion" });
  const linked = state.tracks.filter((i) => i.record.planned_track_id === record.id).map((i) => i.record);
  const done = justLinked?.plan === record.id ? justLinked.track : null;
  justLinked = null;
  if (done != null) box.append(el("span", {}, "✓ " + t("#{id} is now linked to this plan.", { id: done })));
  if (linked.length) {
    box.append(el("span", { class: "muted" }, t("Linked to this plan:") + " "),
      ...linked.flatMap((r, k) => [k ? ", " : "", el("a", { href: `#/track/${r.id}/overview` }, trackName(r))]));
  }
  api(`/tracks/${record.id}/activity-suggestions`).then((r) => {
    const open = r.suggestions.filter((s) => s.linked_plan_id !== record.id);
    if (!open.length) return;
    const link = async (s) => {
      if (s.linked_plan_id != null && !confirm(t("#{id} is linked to plan #{from}. Move its link to this plan?",
        { id: s.track_id, from: s.linked_plan_id }))) return;
      try {
        await patchTrack(s.track_id, { planned_track_id: record.id });
        justLinked = { plan: record.id, track: s.track_id };
        invalidateDetail();
        await loadTracks();
        refresh();
      } catch (e) { alert(e.message); }
    };
    const way = { same: "same way", reversed: "other way round", unclear: "direction unclear" };
    box.append(el("div", { style: "width:100%" }, icon("compare"), " ",
      t("Activities that seem to have followed this plan:")),
    el("ul", { class: "notes", style: "width:100%;margin:0" }, ...open.map((s) => el("li", {},
      el("a", { href: `#/track/${s.track_id}/overview` }, `#${s.track_id} ${s.name || t("(unnamed)")}`),
      " ", el("span", { class: "muted" }, [
        s.started_at_utc ? s.started_at_utc.slice(0, 10) : t("undated"),
        // `direction` came with report format 35.
        s.direction ? t(way[s.direction]) : null,
        t("{a} % of it on the plan, {b} % of the plan walked",
          { a: Math.round(s.activity_on_plan * 100), b: Math.round(s.plan_walked * 100) }),
        s.linked_plan_id == null ? null : t("linked to plan #{id} now", { id: s.linked_plan_id }),
      ].filter(Boolean).join(" · ")),
      " ", s.linked_plan_id == null
        ? button(t("Link"), () => link(s), {}, "check")
        : button(t("Move link here from #{id}", { id: s.linked_plan_id }), () => link(s), {}, "check")))));
  }).catch(() => {}); // a suggestion is optional
  return box;
}

// UX review 2 (F1): delete from the page. Shows what the GPX file holds first
// (a file can contain several tracks); the server deletes only after OK.
async function deleteTrack(record) {
  let plan;
  try { plan = await api(`/tracks/${record.id}/source-file?dry_run=true`, { method: "DELETE" }); } catch (e) {
    alert(e.message); return;
  }
  const names = plan.tracks.map((r) => `#${r.id} ${r.name || t("(unnamed)")}`).join("\n");
  const ok = confirm(t("Delete {file}? This removes the stored file and these tracks, with their notes:",
    { file: plan.source_filename }) + "\n\n" + names + "\n\n"
    + t("This cannot be undone here; `alpha backup` keeps copies."));
  if (!ok) return;
  try {
    await api(`/tracks/${record.id}/source-file`, { method: "DELETE" });
    invalidateDetail();
    await loadTracks();
    location.hash = "#/tracks";
  } catch (e) { alert(e.message); }
}

// The header is redrawn after a save; this keeps "saved" visible once.
let savedNotes = null;
function noteStatus(id) {
  const shown = savedNotes === id ? "✓ " + t("saved") : "";
  savedNotes = null;
  return shown;
}

function header(record, analysis, refresh) {
  const saveNotes = async (body) => {
    await patchTrack(record.id, body);
    savedNotes = record.id;
    invalidateDetail();
    await loadTracks();
    refresh();
  };
  const save = async (body) => {
    try {
      await patchTrack(record.id, body);
      invalidateDetail();
      await loadTracks();
      refresh();
    } catch (e) { alert(e.message); }
  };
  const kind = el("select", { "aria-label": t("Kind") },
    ...["planned", "activity", "unknown"].map((k) => el("option", { value: k }, t(k))));
  kind.value = record.kind.value;
  kind.addEventListener("change", () => save({ kind: kind.value }));
  const edits = [el("label", {}, t("Kind") + " ", kind)];
  if (record.kind.inferred_by === "heuristic") {
    edits.push(button(t("Confirm kind"), () => save({ kind: kind.value }),
      { title: t("The kind was guessed from the data; confirm it to drop the warning.") }, "check"));
  }
  if (record.kind.value === "activity") {
    const effort = el("select", { "aria-label": t("Effort") }, el("option", { value: "" }, t("not stated")),
      ...["easy", "normal", "hard"].map((e) => el("option", { value: e }, t(e))));
    effort.value = record.effort || "";
    effort.addEventListener("change", () => save(effort.value ? { effort: effort.value } : { clear_effort: true }));
    const plan = el("select", { "aria-label": t("Followed plan") }, el("option", { value: "" }, t("— no plan —")),
      ...state.tracks.filter((i) => i.record.kind.value === "planned")
        .map((i) => el("option", { value: String(i.record.id) }, trackName(i.record))));
    plan.value = record.planned_track_id ? String(record.planned_track_id) : "";
    plan.addEventListener("change", () => save(plan.value
      ? { planned_track_id: Number(plan.value) } : { clear_planned_track: true }));
    edits.push(el("label", {}, t("Effort") + " ", effort), el("label", {}, t("Followed plan") + " ", plan));
  }
  if (record.kind.value === "planned") edits.push(wayBackPicker(record, save));
  const links = [];
  if (record.planned_track_id) {
    links.push(el("a", { href: `#/compare/${record.planned_track_id}/${record.id}` }, t("Compare with its plan")));
  }
  if (record.kind.value === "planned" && state.tracks.filter((x) => x.record.kind.value === "planned").length > 1) {
    links.push(el("a", { href: `#/plans/${record.id}` }, t("Side by side with other plans")));
  }
  if (record.kind.value === "planned") links.push(el("a", { href: `#/sheet/${record.id}` }, t("Printable sheet")));
  for (const i of state.tracks.filter((x) => x.record.planned_track_id === record.id)) {
    links.push(el("a", { href: `#/compare/${record.id}/${i.record.id}` },
      t("Compare with activity #{id}", { id: i.record.id })));
  }
  edits.push(button(t("Delete…"), () => deleteTrack(record), { class: "danger",
    title: t("Delete the file of this track, with all its tracks") }));
  const date = record.started_at_utc ? record.started_at_utc.slice(0, 10) : null;
  return el("div", { class: "detail-head" },
    el("h2", {}, trackName(record)),
    el("div", { class: "row muted meta" },
      el("span", {}, t(analysis.track.kind.value) + (analysis.track.kind.inferred_by === "heuristic" ? t(" (guessed)") : "")),
      date && el("span", {}, date),
      record.season && el("span", { title: t("Meteorological season of the start") }, seasonLabel(record.season)),
      el("span", {}, t("from {file}", { file: analysis.stored.source_filename })),
      ...links),
    el("div", { class: "row", style: "margin-top:8px" }, ...edits),
    record.kind.value === "activity" && !record.planned_track_id ? planSuggestion(record, save) : null,
    record.kind.value === "planned" ? activitySuggestions(record, refresh) : null,
    record.kind.value === "activity" ? contextPicker(record, saveNotes, { status: noteStatus(record.id) }) : null);
}

// Where the device got its elevation (the GPX does not always say).
const ELEVATION_SOURCES = {
  gps: "GPS", barometric: "barometer", planner_dem: "the route planner's terrain model",
  dem_enriched: "a terrain model", unknown: "not stated in the file",
};

function overview(body, item, analysis) {
  const s = analysis.summary;
  const warnings = [...item.record.read_warnings, ...analysis.warnings];
  const planned = item.record.kind.value === "planned";
  // A plan has no times: one tile pointing to the estimates instead of three
  // "unknown" ones (UX 15.12).
  const planTimes = metric(t("Times"), t("unknown"), true);
  planTimes.append(el("div", { class: "label" },
    el("a", { href: `#/track/${item.record.id}/scenarios` }, t("estimated in Scenarios"))));
  const times = planned ? [planTimes] : [
    metric(t("Elapsed time"), hm(s.elapsed_time_s.value), s.elapsed_time_s.value == null),
    metric(t("Moving time"), hm(s.moving_time_s.value), s.moving_time_s.value == null),
    metric(t("Stopped time"), hm(s.stopped_time_s.value), s.stopped_time_s.value == null)];
  body.append(
    el("div", { class: "metrics" },
      metric(t("Distance"), km(s.distance_m.value)),
      metric(t("Ascent / descent"), `${metres(s.ascent_m.value)} / ${metres(s.descent_m.value)}`, s.ascent_m.value == null),
      metric(t("Elevation range"), `${metres(s.min_elevation_m.value)} – ${metres(s.max_elevation_m.value)}`,
        s.min_elevation_m.value == null),
      ...times),
    ...routeNote(analysis.route),
    el("p", { class: "muted" }, planned
      ? t("All values calculated from the imported file; a planned route has no times.")
      : t("All values calculated from the imported file.")),
    ...pictures(analysis),
    ...(item.record.kind.value === "activity" && item.record.has_timestamps ? [pacingBlock(item.record.id)] : []),
    ...(item.record.kind.value === "activity" && item.record.has_timestamps ? [sameLineBlock(item.record.id)] : []),
    ...(item.record.kind.value === "activity" && item.record.has_timestamps ? [weatherBlock(item.record)] : []),
    explainBlock(`/tracks/${item.record.id}/explanation`,
      new URLSearchParams({ topic: "track", elevation: state.elevation }), t("Explain this track")),
    el("h3", {}, t("Warnings")),
    el("ul", { class: "notes" }, ...(warnings.length
      ? warnings.map((w) => el("li", { class: "warn" }, `${issueLabel(w.code)}: ${noteText(w.message)}`))
      : [el("li", {}, t("none"))])),
    el("h3", {}, t("Analysis")),
    el("p", { class: "muted", title: t("parameters {hash}", { hash: analysis.analysis.params_hash.slice(0, 12) }) },
      t("Recorded elevation from: {source}. ALPHA algorithm {version}.", {
        source: t(ELEVATION_SOURCES[analysis.track.elevation_source.value] || "not stated in the file")
          + (analysis.track.elevation_source.inferred_by === "heuristic" ? t(" (guessed)") : ""),
        version: analysis.analysis.algorithm_version })),
    seriesNote(analysis.elevation_series));
}

// The overview's infographics (Phase 11.6); a picture is left out when its
// values are unknown (a planned route has no times).
function pictures(analysis) {
  const s = analysis.summary;
  const total = analysis.profile.length
    ? analysis.profile[analysis.profile.length - 1].end_distance_m : s.distance_m.value;
  const parts = [];
  const time = timeSplit(s);
  if (time) parts.push(el("h3", {}, t("Where the time went") + " ", el("span", { class: "tag observed" }, t("observed"))), time);
  const gradient = gradientHistogram(analysis.gradient_distribution_m);
  if (gradient) parts.push(el("h3", {}, t("Distance by gradient") + " ", el("span", { class: "tag" }, t("calculated"))), gradient);
  const climbs = climbStrip(analysis.climb_sections, total);
  if (climbs) {
    parts.push(el("h3", {}, t("Climbs along the track")), climbs,
      el("p", { class: "muted" }, el("a", { href: `#/track/${analysis.stored.id}/map` },
        t("Each climb with its length, gradient, and time: Map & profile"))));
  }
  return parts;
}

async function mapTab(body, id, data) {
  const colour = el("select", {},
    el("option", { value: "gradient" }, t("gradient")),
    el("option", { value: "path" }, t("path type (OpenStreetMap)")),
    el("option", { value: "surface" }, t("surface (OpenStreetMap)")));
  const mapBox = el("div", { class: "map" });
  const note = el("p", { class: "muted" });
  const mapLegend = el("div", { class: "legend" });
  const profileBox = el("div", {});
  const profileLegend = el("div", { class: "legend" });
  const climbs = el("div", {});
  body.append(
    el("div", { class: "row", style: "margin-bottom:8px" }, el("label", {}, t("Colour the track by") + " ", colour)),
    mapBox, note, mapLegend,
    el("h3", {}, t("Elevation profile and gradient")), profileBox, profileLegend,
    el("h3", {}, t("Climb sections")), climbs);

  let module = null;
  const moveCursor = renderProfile(profileBox, profileLegend, data.analysis,
    (d) => { module?.setMarker(d); });
  const paths = await data.paths;
  climbs.replaceChildren(climbTable(data.analysis.climb_sections, paths.report));
  // Every walk up the same climbs (Phase 16.3); the table gains a count.
  loadClimbs(id).then((report) => {
    const counts = report.error ? null : otherWalks(report);
    climbs.replaceChildren(climbTable(data.analysis.climb_sections, paths.report, counts),
      ...[climbWalks(report)].filter(Boolean));
  });
  for (const o of colour.options) o.disabled = o.value !== "gradient" && !paths.report;
  colour.value = paths.report ? mapColour : "gradient";
  colour.addEventListener("change", () => {
    mapColour = colour.value;
    if (module) colourMap(module, mapColour, paths.report, mapLegend).catch((e) => failed(note, e));
  });
  try {
    module = await mapModule;
    await module.showTrack(mapBox, note, id, data.analysis.profile, (d) => moveCursor(d));
    await colourMap(module, colour.value, paths.report, mapLegend);
  } catch (e) { failed(note, e); }
}

const failed = (note, e) => { note.textContent = t("Map not available: ") + (e.message || e); };

// For other views: the map module and the failure note.
export { mapModule, failed as mapFailed };
