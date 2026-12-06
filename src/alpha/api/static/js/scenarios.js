// Duration scenarios for the selected track (Phase 4; personal: ADR-019).

import { api, state, trackItem } from "./api.js";
import { button, clock, el, hm, km, metres, seriesNote, showError, table, num } from "./dom.js";
import { explainBlock } from "./explain.js";
import { scenarioRange } from "./infographics.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

// Timeline points (Phase 14.1; turnaround and back: a way back, Phase 15).
export const TIMELINE_KINDS = {
  start: "start", top: "top of a climb", bottom: "bottom of a descent", highest: "highest point",
  turnaround: "turnaround", end: "end", back: "back at the start",
};

// Kept while the page is open, so switching tracks keeps your inputs. The
// start time and breaks are shared with the printable sheet (Phase 15.4).
const form = { source: "standard", h: "", up: "", down: "", breakMin: "0", start: "" };
export const planInputs = form;

// Start time and breaks as query parameters (empty start: none).
export function planQuery() {
  const q = {};
  if (form.start) q.start = form.start;
  if (form.breakMin && Number(form.breakMin) > 0) q.break_min = form.breakMin;
  return q;
}

// A time cell: moving time, and with a start time the clock time too.
export function timeCell(point, label) {
  const c = point.clock_s?.[label];
  return c == null ? hm(point.moving_s[label]) : `${hm(point.moving_s[label])} · ${clock(c)}`;
}

// With a start time: when the hike ends (all scenarios, breaks included).
export function endLine(timeline, labels) {
  const end = timeline.points[timeline.points.length - 1];
  if (!end?.clock_s) return null;
  const times = labels.map((l) => end.clock_s[l]);
  return el("p", {}, t("Start {start}: estimated end about {end} (faster–slower {lo} – {hi}), breaks included.", {
    start: timeline.start_time, end: clock(end.clock_s.baseline ?? times[0]),
    lo: clock(Math.min(...times)), hi: clock(Math.max(...times)) }));
}

export function renderScenarios(box, id) {
  const out = el("div", { class: "scroll" });
  const input = (key, step, placeholder) => {
    const field = el("input", { type: "number", step, placeholder, value: form[key] });
    field.addEventListener("input", () => { form[key] = field.value; });
    return field;
  };
  const source = el("select", {},
    el("option", { value: "standard" }, t("DIN 33466 standard (or speeds I enter)")),
    el("option", { value: "personal" }, t("Personal (fitted from my activities)")));
  source.value = form.source;
  const speedFields = [input("h", "0.1", t("DIN: {v}", { v: 4 })), input("up", "10", t("DIN: {v}", { v: 300 })),
    input("down", "10", t("DIN: {v}", { v: 500 }))];
  const syncDisabled = () => { for (const f of speedFields) f.disabled = form.source === "personal"; };
  source.addEventListener("change", () => { form.source = source.value; syncDisabled(); });
  syncDisabled();
  const run = () => estimate(out, id);
  box.replaceChildren(
    el("div", { class: "row" },
      el("label", {}, t("Assumptions") + " ", source),
      el("label", {}, t("Horizontal (km/h)"), speedFields[0]),
      el("label", {}, t("Ascent (m/h)"), speedFields[1]),
      el("label", {}, t("Descent (m/h)"), speedFields[2]),
      el("label", {}, t("Breaks (min)"), input("breakMin", "5", "0")),
      startInput(),
      button(t("Estimate"), run, { class: "primary" }, "scenarios")),
    el("p", { class: "muted" }, t("Empty speeds use the DIN 33466 standard values (an average hiker, not you). "
      + "Personal speeds are fitted from your normal-effort activities and need enough routes (see Personal speeds).")),
    out);
  run();
}

// Phase 14.5: the plan as GPX with the timeline as waypoints (DIN 33466 or,
// when chosen, personal speeds; the speeds typed here are not used).
export function gpxLink(id, personal, note = true) {
  const q = new URLSearchParams({ elevation: state.elevation, ...planQuery() });
  if (personal) q.set("assumptions", "personal");
  return el("p", {}, el("a", { href: `/tracks/${id}/export.gpx?${q}`, download: "" },
    personal ? t("Download GPX with these times (your speeds)") : t("Download GPX with these times (DIN 33466 standard)")),
  note ? " " : null, note ? el("span", { class: "muted" },
    t("Times as waypoints for a watch or an app; the file contains the route's coordinates.")) : null);
}

// The optional start time (Phase 15.4), shared with the printable sheet.
export function startInput(onChange) {
  const field = el("input", { type: "time", value: form.start, "aria-label": t("Start time") });
  field.addEventListener("change", () => { form.start = field.value; if (onChange) onChange(); });
  return el("label", { title: t("Optional: adds estimated clock times; breaks are spread along the route.") },
    t("Start time"), field);
}

async function estimate(out, id) {
  const q = new URLSearchParams();
  const personal = form.source === "personal";
  const add = (key, value) => { if (value !== "") q.set(key, value); };
  if (personal) q.set("assumptions", "personal");
  else { add("horizontal_speed_km_h", form.h); add("ascent_rate_m_h", form.up); add("descent_rate_m_h", form.down); }
  add("break_min", form.breakMin);
  add("start", form.start);
  q.set("elevation", state.elevation);
  out.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
  let s;
  try { s = await api(`/tracks/${id}/scenarios?${q}`); } catch (e) { showError(out, e); return; }
  const a = s.assumptions;
  const rows = s.scenarios.map((sc) => {
    const b = sc.breakdown_s;
    return el("tr", {}, el("td", { class: "estimated" }, t(sc.label)), el("td", { class: "num" }, "×" + num(sc.speed_multiplier, 2, 0)),
      el("td", { class: "num" }, hm(b.horizontal)), el("td", { class: "num" }, hm(b.vertical)),
      el("td", { class: "num" }, hm(b.moving)), el("td", { class: "num" }, hm(b.break + b.delay)),
      el("td", { class: "num estimated" }, hm(sc.estimated_duration_s)));
  });
  const parts = [
    el("p", {}, t("Method {name} v{version}. Assumptions ({source}{label}): {h} km/h, {up} m/h up, {down} m/h down, "
      + "breaks {breaks}. Inputs (calculated): {distance}, +{ascent}, −{descent}.", {
      name: s.method.name, version: s.method.version, source: t(a.source), label: a.label ? ": " + t(a.label) : "",
      h: num(a.horizontal_speed_m_h / 1000, 2, 0), up: a.ascent_rate_m_h, down: a.descent_rate_m_h, breaks: hm(a.break_s),
      distance: km(s.inputs.distance_m), ascent: metres(s.inputs.ascent_m), descent: metres(s.inputs.descent_m) })),
    scenarioRange(s) || el("span", {}),
    el("div", { class: "scroll" }, table([[t("Scenario")], [t("Speed"), true], [t("Horizontal"), true],
      [t("Vertical"), true], [t("Moving"), true], [t("Breaks + delay"), true], [t("Total"), true]], rows)),
  ];
  if (s.personal) {
    const p = s.personal;
    parts.splice(1, 0, el("p", { class: "muted" }, t("Fitted with model '{model}' on {n} activities, {routes} routes "
      + "(effort '{effort}'); leave-one-route-out error median {error} %. Faster/slower: {meaning}.", {
      model: p.model, n: p.n_activities, routes: p.n_routes, effort: p.effort,
      error: Math.round(100 * p.loo_median_abs_error), meaning: p.range_meaning })));
  }
  // Phase 14.1: moving time from the start to points of the route.
  const points = s.timeline?.points || [];
  if (points.length > 2) {
    const labels = s.scenarios.map((x) => x.label);
    parts.push(el("h3", {}, t("Timeline") + " ", el("span", { class: "tag estimated" }, t("estimated"))),
      el("div", { class: "scroll" }, table(
        [[t("km"), true], [t("Elevation"), true], [t("Point")], ...labels.map((l) => [t(l), true])],
        points.map((p) => el("tr", { class: p.kind === "end" || p.kind === "back" ? "total" : null },
          el("td", { class: "num" }, num(p.distance_m / 1000, 1)),
          el("td", { class: "num" }, metres(p.elevation_m)),
          el("td", {}, t(TIMELINE_KINDS[p.kind] || p.kind)),
          ...labels.map((l) => el("td", { class: "num" }, timeCell(p, l))))))),
      endLine(s.timeline, labels),
      el("p", { class: "muted" }, noteText(s.timeline.clock_note || s.timeline.note)));
    if (trackItem(id)?.record.kind.value === "planned") parts.push(gpxLink(id, personal));
  }
  if (s.observed.length) {
    parts.push(el("h3", { class: "observed" }, t("Observed (recorded, not estimated)")));
    parts.push(el("ul", { class: "notes" }, ...s.observed.map((o) => el("li", { class: "observed" },
      t("#{id} {name} ({relation}): moving {moving}, elapsed {elapsed}", {
        id: o.track_id, name: o.name || t("(unnamed)"), relation: t(o.relation),
        moving: hm(o.moving_time_s), elapsed: hm(o.elapsed_time_s) })
      + (o.implied_speed_multiplier == null ? "" : t(" — matches at ×{m} speed on its own route (one activity, not a personal model)",
        { m: num(o.implied_speed_multiplier, 2) }))))));
  }
  parts.push(el("h3", {}, t("Notes")), el("ul", { class: "notes" }, ...s.uncertainty_notes.map((n) => el("li", {}, noteText(n)))),
    seriesNote(s.elevation_series));
  const eq = new URLSearchParams({ topic: "scenarios", elevation: state.elevation });
  if (personal) eq.set("personal", "true");
  if (form.breakMin !== "") eq.set("break_min", form.breakMin);
  parts.push(explainBlock(`/tracks/${id}/explanation`, eq, t("Explain this estimate")));
  out.replaceChildren(...parts.filter((x) => x != null));
}
