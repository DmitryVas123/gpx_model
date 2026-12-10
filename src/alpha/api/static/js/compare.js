// Compare track B against track A (Phase 3; paths: ADR-025). The address is
// #/compare/A/B, so a plan and its activity can be linked from the details.

import { api, elevationQuery, state } from "./api.js";
import { button, el, hm, metric, km, metres, seriesNote, showError, signed, table, trackName, num } from "./dom.js";
import { demFallback, demMissingText, mapFailed, mapModule } from "./detail.js";
import { contextText } from "./context.js";
import { explainBlock } from "./explain.js";
import { gradientPairs, metricPairs, profileOverlay } from "./infographics.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";
import { renderPathComparison } from "./paths.js";
import { TIMELINE_KINDS } from "./scenarios.js";

const METRIC_LABELS = {
  distance_m: ["Distance", km], distance_3d_m: ["Distance 3D", km], ascent_m: ["Ascent", metres],
  descent_m: ["Descent", metres], min_elevation_m: ["Lowest point", metres],
  max_elevation_m: ["Highest point", metres], elapsed_time_s: ["Elapsed time", hm], moving_time_s: ["Moving time", hm],
};

export function renderCompare(view, a, b) {
  const pick = (label, value) => {
    const select = el("select", { "aria-label": label },
      ...state.tracks.map((i) => el("option", { value: String(i.record.id) }, trackName(i.record))));
    if (value != null && state.tracks.some((i) => i.record.id === value)) select.value = String(value);
    return select;
  };
  const ids = state.tracks.map((i) => i.record.id);
  // Without an address: the latest activity that followed a plan, against
  // that plan; otherwise the first two tracks.
  const linked = state.tracks.map((i) => i.record).filter((r) => r.planned_track_id)
    .sort((x, y) => String(y.started_at_utc || "").localeCompare(String(x.started_at_utc || "")))[0];
  if (a == null && b == null && linked) { // open straight on that comparison
    location.replace(`#/compare/${linked.planned_track_id}/${linked.id}`);
    return;
  }
  const selectA = pick("A", a ?? linked?.planned_track_id ?? ids[1] ?? ids[0]);
  const selectB = pick("B", b ?? linked?.id ?? ids[0]);
  const out = el("div", {});
  view.replaceChildren(el("div", { class: "page" },
    el("section", { class: "card" },
      el("h2", {}, t("Compare")),
      el("div", { class: "row" },
        el("label", {}, "A ", selectA), el("label", {}, "B ", selectB),
        button("A ⇄ B", () => { location.hash = `#/compare/${selectB.value}/${selectA.value}`; },
          { title: t("Swap A and B") }, "swap"),
        button(t("Compare B against A"), () => { location.hash = `#/compare/${selectA.value}/${selectB.value}`; },
          { class: "primary" }, "compare")),
      el("p", { class: "muted" }, t("A is the reference, e.g. the planned route; B is compared against it."), " ",
        el("a", { href: "#/plans" }, t("Several routes side by side"))),
      out)));
  if (a != null && b != null) compare(out, a, b);
}

async function compare(out, a, b) {
  out.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
  let c;
  try { c = await api(`/comparisons?a=${a}&b=${b}&${elevationQuery()}`); } catch (e) {
    if (e.code !== "DEM_PROFILE_MISSING") { showError(out, e); return; }
    // Which one lacks it: the server names the track ("track 15 has no ...").
    const id = Number((/track (\d+)/.exec(e.message) || [])[1]) || null;
    out.replaceChildren(...demFallback(id ? demMissingText(id) : e.message, id));
    return;
  }
  // Both profiles for the overlay; the comparison works without them.
  const profiles = Promise.all([a, b].map((id) => api(`/tracks/${id}?${elevationQuery()}`)
    .then((r) => r.profile).catch(() => null)));
  const metrics = table([[t("Metric")], ["A", true], ["B", true], ["B − A", true], ["B / A", true], [""]],
    c.metrics.map((m) => {
      const [label, fmt] = METRIC_LABELS[m.metric];
      return el("tr", {}, el("td", {}, t(label)), el("td", { class: "num" }, fmt(m.a)), el("td", { class: "num" }, fmt(m.b)),
        el("td", { class: "num" }, signed(m.delta, fmt)), el("td", { class: "num" }, m.ratio == null ? "–" : num(m.ratio, 2)),
        el("td", { class: "warn" }, m.material ? t("large difference") : ""));
    }));
  const bands = table([[t("Gradient band")], ["A", true], ["B", true], ["B − A", true]],
    c.gradient_bands_m.filter((g) => !(g.band === "unknown" && !g.a && !g.b)).map((g) =>
      el("tr", {}, el("td", {}, g.band === "unknown" ? t("unknown") : g.band + " %"), el("td", { class: "num" }, km(g.a)),
        el("td", { class: "num" }, km(g.b)), el("td", { class: "num" + (g.material ? " warn" : "") }, signed(g.delta, km)))));
  const pathsBox = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const mapBox = el("div", { class: "map" });
  const mapNote = el("p", { class: "muted" });
  const overlay = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const numbers = (table) => el("details", {}, el("summary", {}, t("Numbers")), el("div", { class: "scroll" }, table));
  out.replaceChildren(...[
    el("h3", {}, t("B #{b} against A #{a}", { a: c.a.id, b: c.b.id })),
    notesOf("A", a), notesOf("B", b),
    summary(c, a),
    metricPairs(c.metrics, METRIC_LABELS) || el("p", { class: "muted" }, t("none")),
    numbers(metrics),
    c.metrics.some((m) => m.material) ? el("p", { class: "muted" }, t("“Large difference” is a display hint, not a verdict.")) : null,
    explainBlock("/comparisons/explanation",
      new URLSearchParams({ a: String(c.a.id), b: String(c.b.id), elevation: state.elevation }),
      t("Explain this comparison")),
    el("h3", {}, t("Elevation profiles")), overlay,
    el("h3", {}, t("Map")), mapBox, mapNote,
    el("h3", {}, t("Gradient distribution")), gradientPairs(c.gradient_bands_m) || el("p", { class: "muted" }, t("none")),
    numbers(bands),
    el("h3", {}, t("Path type and surface") + " ", el("span", { class: "tag" }, t("as mapped"))), pathsBox,
    el("h3", {}, t("Notes")), el("ul", { class: "notes" }, ...c.notes.map((n) => el("li", {}, noteText(n)))),
    seriesNote(c.elevation_series.a)].filter((part) => part != null));
  mapModule.then((m) => m.showComparison(mapBox, mapNote, c.a.id, c.b.id)).catch((e) => mapFailed(mapNote, e));
  renderPathComparison(pathsBox, c.a.id, c.b.id);
  const [pa, pb] = await profiles;
  overlay.replaceChildren(pa && pb ? profileOverlay(pa, pb) || el("p", { class: "muted" }, t("No elevation: profile unknown."))
    : el("p", { class: "muted" }, t("The profiles could not be loaded.")));
}

// Date, season, and the user's notes of a compared track (Phase 12.2).
function notesOf(letter, id) {
  const r = state.tracks.find((i) => i.record.id === id)?.record;
  if (!r) return null;
  const parts = [r.started_at_utc ? r.started_at_utc.slice(0, 10) : null, contextText(r) || null,
    r.effort ? t("{effort} effort", { effort: t(r.effort) }) : null].filter(Boolean);
  return el("p", { class: "muted context-line" }, `${letter}: ${trackName(r)}`
    + (parts.length ? " · " + parts.join(" · ") : ""));
}

// One line before the bars: which values differ a lot, and where a planned
// route's time is (it has none of its own; its Scenarios estimate one).
function summary(c, a) {
  const flagged = c.metrics.filter((m) => m.material).map((m) => t(METRIC_LABELS[m.metric][0]));
  const parts = [flagged.length
    ? t("Large differences: {list}.", { list: flagged.join(", ") })
    : t("No large difference in the compared values.")];
  const box = el("p", { class: "context-line" }, parts.join(" "));
  const p = c.plan_against_activity;
  if (!p) return box;
  return el("div", {}, box, planBlock(p));
}

// Phase 14.2: the plan's estimated moving time next to the recorded one; also
// on the activity sheet (17.5), with the per-point table open for paper.
export function planBlock(p, { open = false } = {}) {
  return el("div", { class: "plan-vs" },
    el("h3", {}, t("Plan against activity") + " "),
    el("div", { class: "metrics" },
      metric(t("Recorded moving time (#{id})", { id: p.activity_id }), hm(p.recorded.moving_time_s),
        p.recorded.moving_time_s == null),
      ...p.estimates.map((e) => metric(
        e.source === "fitted" ? t("Estimated, your speeds") : t("Estimated, DIN 33466 standard"),
        el("span", {}, hm(e.moving_s), el("div", { class: "label" }, `${hm(e.range_s[0])} – ${hm(e.range_s[1])}`))))),
    el("p", { class: "muted" }, noteText(p.note), " ",
      el("a", { href: `#/track/${p.plan_id}/scenarios`, class: "no-print" }, t("Timeline of the plan"))),
    ...planPoints(p, open));
}

// Recorded minus estimated, in minutes ("+10 min", "−5 min").
function minutesDiff(s) {
  const min = Math.round(s / 60);
  return t("{sign}{min} min", { sign: min > 0 ? "+" : min < 0 ? "−" : "±", min: Math.abs(min) });
}

// Phase 15.10: the plan's timeline points where the activity passed them, folded
// away so the comparison stays short.
function planPoints(p, open = false) {
  if (!p.points?.length) return [];
  const head = [[t("km"), true], [t("Point")],
    ...p.estimates.map((e) => [e.source === "fitted" ? t("Your speeds") : t("DIN"), true]),
    [t("Recorded"), true], [t("Elapsed"), true]];
  const rows = p.points.map((x) => {
    const rec = x.recorded.moving_time_s;
    const passed = x.offset_m != null;
    return el("tr", { class: passed ? null : "muted" },
      el("td", { class: "num" }, num(x.distance_m / 1000, 1)),
      el("td", {}, t(TIMELINE_KINDS[x.kind] || x.kind)),
      ...x.estimated_s.map((v) => el("td", { class: "num" }, el("span", { class: "time-cell" }, hm(v),
        rec == null || x.kind === "start" ? null : el("span", { class: "clock muted" }, minutesDiff(rec - v))))),
      passed ? el("td", { class: "num" }, hm(rec)) : el("td", { class: "num" }, t("not passed")),
      el("td", { class: "num" }, passed ? hm(x.recorded.elapsed_time_s) : ""));
  });
  const notes = [t("Moving time from the start of the plan to each point: estimated (below it: recorded "
    + "minus estimated) and recorded (moving time) where the activity passed the point. Elapsed: recorded time including stops.")];
  if (!p.start_passed) notes.push(t("The activity did not pass the plan's start: recorded times count from "
    + "the activity's own start."));
  return [el("details", open ? { open: true } : {}, el("summary", {}, t("Per point of the plan's timeline")),
    el("div", { class: "scroll" }, table(head, rows)), el("p", { class: "muted" }, notes.join(" ")))];
}
