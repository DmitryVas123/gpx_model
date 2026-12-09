// Walks of the same line, side by side (Phase 15.3, ADR-034): this activity
// and the stored activities that follow its line, stretch by stretch. Loaded
// on request (it reads every stored line), then kept open for the track while
// the page is open; #/track/ID/overview/walks opens it directly (from
// Progress). The page only draws the report; it computes nothing.

import { api, state } from "./api.js";
import { button, el, hm, num, showError, table } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

const opened = new Set(); // track IDs whose comparison was asked for

export function sameLineBlock(id) {
  const box = el("div", {},
    el("p", { class: "muted" }, t("Other stored activities that follow this line, stretch by stretch.")),
    el("div", { class: "row" }, button(t("Compare walks of this line"), () => load(id, box), {}, "compare")));
  const block = el("div", {},
    el("h3", {}, t("Walks of this line") + " ", el("span", { class: "tag" }, t("calculated"))), box);
  const linked = location.hash.endsWith("/walks");
  if (opened.has(id) || linked) {
    load(id, box);
    if (linked) setTimeout(() => block.scrollIntoView({ block: "start" }), 300);
  }
  return block;
}

function load(id, box) {
  opened.add(id);
  box.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
  const q = new URLSearchParams({ elevation: state.elevation });
  api(`/tracks/${id}/same-line?${q}`).then((r) => box.replaceChildren(...render(r))).catch((e) => showError(box, e));
}

const factor = (v) => (v == null ? "–" : "×" + num(v, 2));
const km1 = (m) => num(m / 1000, 1);
const climb = (m) => num(Math.round(m), 0);

function render(r) {
  if (r.walks.length < 2) {
    return [el("p", { class: "muted" }, t("This is the only stored walk of this line (checked {n} other activities; "
      + "a walk counts when at least {p} % of each line is within {d} m of the other).",
    { n: r.activities_compared, p: num(100 * r.params.min_share, 0), d: num(r.params.max_distance_m, 0) }))];
  }
  const out = [el("div", { class: "scroll walks" }, table(
    [[t("Activity")], [t("Direction")], [t("Moving"), true],
      ...r.stretches.map((s) => [stretchHead(s), true]), [t("Outside the line"), true]],
    r.walks.map((w) => walkRow(w, r.stretches.at(-1)?.end_distance_m))))];
  const range = r.chance_range
    ? " " + t("Bold: outside the range chance alone gives ({low} to {high} times this activity's time).",
      { low: num(r.chance_range[0], 2), high: num(r.chance_range[1], 2) })
    : "";
  out.push(el("p", { class: "muted" }, t("Each cell: moving time on the stretch, the speed factor for the walk's "
    + "direction (above ×1 faster than a standard hiker), and for walks the same way round how much faster or "
    + "slower than this activity. – where a walk covered less than 80 % of the stretch.") + range));
  if (r.left_out.length) {
    out.push(el("h4", {}, t("Not included")), el("ul", { class: "notes" }, ...r.left_out.map((x) =>
      el("li", {}, `#${x.track_id} ${x.name || t("(unnamed)")}: ${noteText(x.reason)}`))));
  }
  out.push(el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n)))));
  return out;
}

// Two short lines: where the stretch is, and its climb (no "−0").
function stretchHead(s) {
  const where = `${s.index + 1}: ${km1(s.start_distance_m)}–${km1(s.end_distance_m)} km`;
  if (s.ascent_m == null) return where;
  const up = Math.round(s.ascent_m), down = Math.round(s.descent_m);
  return el("span", {}, where, el("br"),
    el("span", { class: "muted" }, `${up ? "+" + climb(up) : "0"} / ${down ? "−" + climb(down) : "0"} m`));
}

// Phase 16.1: a walk begun more than this far from where the line starts (or,
// the other way round, ends) says where it began.
const ELSEWHERE_M = 500;

function startNote(w, length) {
  if (w.reference || w.start_distance_m == null || length == null) return null;
  const expected = w.direction === "reversed" ? length : 0;
  if (Math.abs(w.start_distance_m - expected) <= ELSEWHERE_M) return null;
  return el("div", { class: "muted" }, t("started at km {km} of this line", { km: km1(w.start_distance_m) }));
}

function walkRow(w, length) {
  const name = `#${w.track_id} ${w.name || t("(unnamed)")}`;
  const date = w.started_at_utc ? w.started_at_utc.slice(0, 10) : t("undated");
  return el("tr", {},
    el("td", {}, w.reference ? el("strong", {}, name) : el("a", { href: `#/track/${w.track_id}/overview` }, name),
      el("div", { class: "muted" }, date)),
    el("td", {}, w.reference ? t("this activity") : t(w.direction === "reversed" ? "other way round" : "same way"),
      startNote(w, length)),
    el("td", { class: "num" }, hm(w.moving_time_s)),
    ...w.stretches.map((s) => el("td", { class: "num", title: t("covered {p} %", { p: num(100 * s.coverage, 0) }) },
      hm(s.moving_s),
      el("div", { class: "muted" }, factor(s.speed_factor)),
      w.reference || w.direction !== "same" ? null : difference(s))),
    el("td", { class: "num" }, hm(w.outside_moving_s)));
}

// Minutes against this activity, in words, from the times as shown; bold
// when outside the range chance alone gives.
function difference(s) {
  if (s.vs_reference_min == null) return el("div", { class: "muted" }, "–");
  const m = s.vs_reference_min;
  const text = m === 0 ? t("same time")
    : m > 0 ? t("{n} min slower", { n: m }) : t("{n} min faster", { n: -m });
  return el("div", { class: s.beyond_chance ? "nowrap" : "muted nowrap" },
    s.beyond_chance ? el("strong", {}, text) : text);
}
