// Where an activity's time went (Phase 15.2, ADR-033): pace by gradient band,
// and the parts of the way, each against the DIN 33466 standard for its own
// terrain. The page only draws the report; it computes nothing.

import { api, state } from "./api.js";
import { el, hm, km, metres, num, showError, svgEl, table } from "./dom.js";
import { t } from "./i18n.js";
import { GRADIENT_BANDS } from "./infographics.js";
import { noteText } from "./notes.js";

const BAND_LABEL = Object.fromEntries(GRADIENT_BANDS.map(([key, label]) => [key, label]));

export function pacingBlock(id) {
  const box = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const q = new URLSearchParams({ elevation: state.elevation });
  api(`/tracks/${id}/pacing?${q}`).then((r) => {
    if (r.unknown_reason != null) { box.replaceChildren(); return; } // nothing to show
    box.replaceChildren(
      el("h3", {}, t("Pace by gradient") + " ", el("span", { class: "tag" }, t("calculated"))),
      bands(r),
      el("h3", {}, t("Along the way") + " ", el("span", { class: "tag" }, t("calculated"))),
      parts(r),
      el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n)))));
  }).catch((e) => showError(box, e));
  return box;
}

const speed = (v) => (v == null ? "–" : num(v * 3.6, 1) + " km/h");
const rate = (v) => (v == null ? "–" : num(Math.round(v), 0) + " m/h");
const factor = (v) => (v == null ? "–" : "x" + num(v, 2));

function bands(r) {
  const rows = r.bands.filter((b) => b.distance_m > 0).map((b) => el("tr", {},
    el("td", {}, b.band === "unknown" ? t("unknown") : BAND_LABEL[b.band] || b.band),
    el("td", { class: "num" }, km(b.distance_m)),
    el("td", { class: "num" }, hm(b.moving_s)),
    el("td", { class: "num" }, hm(b.not_moving_s)),
    el("td", { class: "num" }, speed(b.speed_m_s)),
    el("td", { class: "num" }, rate(b.vertical_m_h))));
  return el("div", { class: "scroll" }, table(
    [[t("Gradient")], [t("Distance"), true], [t("Moving"), true], [t("Not moving"), true],
      [t("Speed"), true], [t("Up or down per hour"), true]], rows));
}

function parts(r) {
  const known = r.parts.map((x) => x.speed_factor).filter((v) => v != null);
  const children = [];
  if (known.length) children.push(factorBars(r.parts, Math.max(...known)));
  children.push(el("div", { class: "scroll" }, table(
    [[t("Part")], [t("Distance")], [t("Ascent / descent"), true], [t("Moving"), true], [t("Not moving"), true],
      [t("DIN standard"), true], [t("Speed factor"), true]],
    r.parts.map((x) => el("tr", {},
      el("td", {}, String(x.index + 1)),
      el("td", {}, `${num(x.start_distance_m / 1000, 1)}–${km(x.end_distance_m)}`),
      el("td", { class: "num" }, x.ascent_m == null ? "–" : `${metres(x.ascent_m)} / ${metres(x.descent_m)}`),
      el("td", { class: "num" }, hm(x.moving_s)),
      el("td", { class: "num" }, hm(x.not_moving_s)),
      el("td", { class: "num" }, hm(x.din_moving_s)),
      el("td", { class: "num" }, factor(x.speed_factor)))))));
  children.push(el("p", { class: "muted" }, r.last_to_first == null
    ? t("Last part against the first: unknown (needs elevation and moving time in both).")
    : t("Last part against the first, for its terrain: {f}. Above x1 the end was faster, below slower; "
      + "this describes the hike, it does not say why.", { f: factor(r.last_to_first) })));
  return el("div", {}, ...children);
}

// One bar per part: its speed factor (x1 = the DIN 33466 standard hiker).
function factorBars(list, max) {
  const W = 1000, H = 120, B = 22, top = Math.max(max, 1) * 1.15;
  const slot = W / list.length, bar = slot * 0.6;
  const image = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("Speed factor by part") });
  const y1 = H - B - ((H - B) * 1) / top;
  const ref = svgEl("line", { x1: 0, x2: W, y1, y2: y1, stroke: "var(--line)", "stroke-dasharray": "6 4" });
  image.append(ref);
  list.forEach((x, i) => {
    const cx = slot * i + slot / 2;
    const label = svgEl("text", { x: cx, y: H - 6, "text-anchor": "middle" });
    label.textContent = t("Part {n}", { n: x.index + 1 });
    image.append(label);
    if (x.speed_factor == null) return;
    const h = ((H - B) * x.speed_factor) / top;
    const rect = svgEl("rect", { x: cx - bar / 2, y: H - B - h, width: bar, height: h, fill: "var(--accent)", rx: 3 });
    const title = svgEl("title");
    title.textContent = factor(x.speed_factor);
    rect.append(title);
    const value = svgEl("text", { x: cx, y: H - B - h - 4, "text-anchor": "middle" });
    value.textContent = factor(x.speed_factor);
    image.append(rect, value);
  });
  return image;
}
