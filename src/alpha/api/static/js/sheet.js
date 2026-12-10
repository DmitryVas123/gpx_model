// Printable plan sheet (Phase 14.4): one track's profile, climb sections, path
// types, and estimated timeline on one page, to print or save as PDF with the
// browser. Built from the same endpoints as the detail tabs; nothing new is
// calculated here.

import { api, elevationQuery, state, trackItem } from "./api.js";
import { button, clock, el, hm, km, metres, metric, num, seriesNote, showError, table, trackName } from "./dom.js";
import { t } from "./i18n.js";
import { PATH_TYPES, climbTable, loadPaths } from "./paths.js";
import { renderProfile } from "./profile.js";
import { routeNote } from "./route.js";
import { renderActivitySheet } from "./activity_sheet.js";
import {
  TIMELINE_KINDS, dateInput, daylightLine, endLine, gpxLink, heightsBlock, planInputs, planQuery, startInput, timeCell,
} from "./scenarios.js";

export async function renderSheet(view, id) {
  const item = id == null ? null : trackItem(id);
  if (!item) {
    view.replaceChildren(el("p", { class: "empty" }, t("Track #{id} not found.", { id: id ?? "?" })));
    return;
  }
  // An activity gets its own sheet (17.5): what was walked, not an estimate.
  if (item.record.kind.value === "activity") { renderActivitySheet(view, item); return; }
  const again = () => renderSheet(view, id);
  const breaks = el("input", { type: "number", step: "5", min: "0", value: planInputs.breakMin,
    "aria-label": t("Breaks (min)") });
  breaks.addEventListener("change", () => { planInputs.breakMin = breaks.value; again(); });
  const tools = el("div", { class: "row no-print sheet-tools" },
    el("a", { href: `#/track/${id}/overview` }, t("Back to the track")),
    button(t("Print or save as PDF"), () => window.print(), { class: "primary" }),
    startInput(again),
    dateInput(again),
    el("label", {}, t("Breaks (min)"), breaks),
    el("span", { class: "muted" }, t("The browser's print dialog can save the sheet as a PDF.")));
  const sheet = el("article", { class: "sheet" }, el("p", { class: "muted" }, t("Loading…")));
  view.replaceChildren(el("div", { class: "page" }, tools, sheet));

  const q = new URLSearchParams(elevationQuery() + "&" + new URLSearchParams(planQuery()));
  let analysis, din;
  try {
    [analysis, din] = await Promise.all([api(`/tracks/${id}?${q}`), api(`/tracks/${id}/scenarios?${q}`)]);
  } catch (e) { showError(sheet, e); return; }
  // Personal speeds only when they are fitted; otherwise the sheet has DIN only.
  const personal = await api(`/tracks/${id}/scenarios?assumptions=personal&${q}`).catch(() => null);
  const paths = (await loadPaths(id)).report;
  fill(sheet, item.record, analysis, din, personal, paths);
  if (item.record.kind.value === "planned") {
    tools.after(el("div", { class: "no-print row" }, gpxLink(id, false, false), personal ? gpxLink(id, true, false) : null,
      el("span", { class: "muted" }, t("Times as waypoints for a watch or an app; the file contains the route's coordinates."))));
  }
}

// A time tile: the baseline moving time, the faster–slower range below it.
function timeTile(label, s) {
  const b = s.scenarios.find((x) => x.label === "baseline") || s.scenarios[0];
  const times = s.scenarios.map((x) => x.breakdown_s.moving);
  const tile = metric(label, hm(b.breakdown_s.moving));
  tile.append(el("div", { class: "label" }, `${hm(Math.min(...times))} – ${hm(Math.max(...times))}`));
  const end = s.timeline?.points?.at(-1)?.clock_s?.[b.label];
  if (end != null) tile.append(el("div", { class: "label" }, t("end about {time}", { time: clock(end) })));
  return tile;
}

function fill(sheet, record, analysis, din, personal, paths) {
  const s = analysis.summary;
  const chart = el("div", {});
  const legend = el("div", { class: "legend" });
  const tiles = [
    metric(t("Distance"), km(s.distance_m.value)),
    metric(t("Ascent / descent"), `${metres(s.ascent_m.value)} / ${metres(s.descent_m.value)}`, s.ascent_m.value == null),
    metric(t("Elevation range"), `${metres(s.min_elevation_m.value)} – ${metres(s.max_elevation_m.value)}`,
      s.min_elevation_m.value == null),
    timeTile(t("Moving time, DIN 33466 standard"), din),
  ];
  if (personal) tiles.push(timeTile(t("Moving time, your speeds"), personal));

  const parts = [
    el("h2", {}, trackName(record)),
    el("p", { class: "muted" }, [t(record.kind.value), t("from {file}", { file: analysis.stored.source_filename }),
      t("printed {date}", { date: new Date().toISOString().slice(0, 10) }),
      din.timeline?.start_time ? t("start {time}", { time: din.timeline.start_time }) : null,
      Number(din.assumptions.break_s) > 0 ? t("breaks {time}", { time: hm(din.assumptions.break_s) }) : null,
    ].filter(Boolean).join(" · ")),
    el("div", { class: "metrics" }, ...tiles),
    ...routeNote(analysis.route),
    el("p", { class: "muted" }, t("Distance, ascent, and elevation are calculated from the GPX file; times are "
      + "estimated moving times without breaks (below: faster to slower scenario).")),
    chart, legend,
    el("h3", {}, t("Climb sections")),
    climbTable(analysis.climb_sections, paths),
  ];
  if (paths) {
    const total = paths.total;
    const shares = Object.entries(total.by_category_m).sort((a, b) => b[1] - a[1])
      .map(([k, m]) => `${t((PATH_TYPES[k] || PATH_TYPES.other)[0])} ${Math.round((100 * m) / total.total_m)} %`);
    if (total.unmatched_m > 0) shares.push(`${t("no mapped way near")} ${Math.round((100 * total.unmatched_m) / total.total_m)} %`);
    parts.push(el("h3", {}, t("Path type (as mapped)")), el("p", {}, shares.join(", ")),
      el("p", { class: "muted" }, t("As mapped in OpenStreetMap, matched within {d} m. © OpenStreetMap contributors (ODbL)",
        { d: paths.params.max_distance_m })));
  }
  parts.push(...timeline(din, personal));
  parts.push(...heightsBlock((personal || din).heights, false, personal ? t("Times with your speeds.") : t("Times with the DIN 33466 standard.")));
  parts.push(el("h3", {}, t("Your notes")),
    el("div", { class: "sheet-notes", "aria-label": t("Space for your own notes") }),
    el("p", { class: "muted" }, t("ALPHA is not a navigation aid and does not assess conditions, difficulty, or safety.")),
    seriesNote(analysis.elevation_series));
  sheet.replaceChildren(...parts.filter((x) => x != null));
  renderProfile(chart, legend, analysis, () => {});
}

function timeline(din, personal) {
  const points = din.timeline?.points || [];
  if (points.length < 2) return [];
  const labels = din.scenarios.map((x) => x.label);
  const mine = personal?.timeline?.points?.length === points.length ? personal.timeline.points : null;
  const head = [[t("km"), true], [t("Elevation"), true], [t("Point")],
    ...labels.map((l) => [t("DIN, {scenario}", { scenario: t(l) }), true])];
  if (mine) head.push([t("Your speeds"), true]);
  const rows = points.map((p, n) => el("tr", { class: p.kind === "end" || p.kind === "back" ? "total" : null },
    el("td", { class: "num" }, num(p.distance_m / 1000, 1)),
    el("td", { class: "num" }, metres(p.elevation_m)),
    el("td", {}, t(TIMELINE_KINDS[p.kind] || p.kind)),
    ...labels.map((l) => el("td", { class: "num" }, timeCell(p, l))),
    mine ? el("td", { class: "num" }, timeCell(mine[n], "baseline")) : null));
  return [
    el("h3", {}, t("Timeline") + " ", el("span", { class: "tag estimated" }, t("estimated"))),
    table(head, rows),
    endLine(din.timeline, labels),
    daylightLine(din.daylight, true),
    // One short line on paper (16.1); the full notes are on the Scenarios tab.
    el("p", { class: "muted" }, din.timeline.start_time
      ? t("Clock times include the breaks, spread along the route. Estimates, not a schedule; daylight and conditions are yours to check.")
      : t("Moving times without breaks. Estimates, not a schedule.")),
  ];
}
