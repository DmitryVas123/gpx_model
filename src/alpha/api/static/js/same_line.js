// Walks of the same line, side by side (Phase 15.3, ADR-034): this activity
// and the stored activities that follow its line, stretch by stretch. Loaded
// on request (it reads every stored line). The page only draws the report;
// it computes nothing.

import { api, state } from "./api.js";
import { button, el, hm, km, metres, num, showError, signed, table } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

export function sameLineBlock(id) {
  const box = el("div", {},
    el("p", { class: "muted" }, t("Other stored activities that follow this line, stretch by stretch.")),
    el("div", { class: "row" }, button(t("Compare walks of this line"), () => load(id, box), {}, "compare")));
  return el("div", {}, el("h3", {}, t("Walks of this line") + " ", el("span", { class: "tag" }, t("calculated"))), box);
}

function load(id, box) {
  box.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
  const q = new URLSearchParams({ elevation: state.elevation });
  api(`/tracks/${id}/same-line?${q}`).then((r) => box.replaceChildren(...render(r))).catch((e) => showError(box, e));
}

const factor = (v) => (v == null ? "–" : "x" + num(v, 2));
const minutes = (s) => num(Math.round(s / 60), 0) + " min";

function render(r) {
  const out = [];
  if (r.walks.length < 2) {
    out.push(el("p", { class: "muted" }, t("No other activity follows this line (checked {n}; both ways at least {p} % within {d} m).",
      { n: r.activities_compared, p: num(100 * r.params.min_share, 0), d: num(r.params.max_distance_m, 0) })));
  } else {
    out.push(el("div", { class: "scroll" }, table(
      [[t("Activity")], [t("Direction")], [t("Moving"), true],
        ...r.stretches.map((s) => [stretchHead(s), true]), [t("Outside the line"), true]],
      r.walks.map((w) => walkRow(w)))));
    out.push(el("p", { class: "muted" }, t("Each cell: moving time on the stretch; below it, for walks the same way, "
      + "the difference to this activity, and for walks the other way round the speed factor for their direction. "
      + "– where a walk covered too little of the stretch.")));
  }
  if (r.left_out.length) {
    out.push(el("h4", {}, t("Not included")), el("ul", { class: "notes" }, ...r.left_out.map((x) =>
      el("li", {}, `#${x.track_id} ${x.name || t("(unnamed)")}: ${noteText(x.reason)}`))));
  }
  out.push(el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n)))));
  return out;
}

function stretchHead(s) {
  const updown = s.ascent_m == null ? "" : ` · +${metres(s.ascent_m)} / −${metres(s.descent_m)}`;
  return `${s.index + 1}: ${num(s.start_distance_m / 1000, 1)}–${km(s.end_distance_m)}${updown}`;
}

function walkRow(w) {
  const name = `#${w.track_id} ${w.name || t("(unnamed)")}`;
  const date = w.started_at_utc ? w.started_at_utc.slice(0, 10) : t("undated");
  return el("tr", {},
    el("td", {}, w.reference ? el("strong", {}, name) : el("a", { href: `#/track/${w.track_id}/overview` }, name),
      el("div", { class: "muted" }, date)),
    el("td", {}, w.reference ? t("this activity") : t(w.direction === "reversed" ? "other way round" : "same way")),
    el("td", { class: "num" }, hm(w.moving_time_s)),
    ...w.stretches.map((s) => el("td", { class: "num", title: t("covered {p} %", { p: num(100 * s.coverage, 0) }) },
      hm(s.moving_s), el("div", { class: "muted" }, detail(w, s)))),
    el("td", { class: "num" }, w.outside_moving_s > 0 ? hm(w.outside_moving_s) : "–"));
}

function detail(w, s) {
  if (w.reference) return factor(s.speed_factor);
  if (w.direction === "same") {
    if (s.vs_reference_s == null) return "–";
    const m = Math.round(s.vs_reference_s / 60); // sign after rounding: never "−0 min"
    return signed(m === 0 ? 0 : m * 60, minutes);
  }
  return factor(s.speed_factor);
}
