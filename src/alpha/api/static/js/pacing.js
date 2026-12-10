// Where an activity's time went (Phase 15.2, ADR-033): pace by gradient band,
// and the parts of the way, each against the DIN 33466 standard for its own
// terrain. The page only draws the report; it computes nothing.

import { api, state } from "./api.js";
import { el, hm, km, metres, num, showError, svgEl, table } from "./dom.js";
import { t } from "./i18n.js";
import { GRADIENT_BANDS } from "./infographics.js";
import { noteText } from "./notes.js";

const BAND_LABEL = Object.fromEntries(GRADIENT_BANDS.map(([key, label]) => [key, label]));

// brief: on a printed sheet, without the notes (they stay on the Overview tab).
export function pacingBlock(id, { brief = false } = {}) {
  const box = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const q = new URLSearchParams({ elevation: state.elevation });
  api(`/tracks/${id}/pacing?${q}`).then((r) => {
    if (r.unknown_reason != null) { box.replaceChildren(); return; } // nothing to show
    box.replaceChildren(...[
      el("h3", {}, t("Pace by gradient") + " ", el("span", { class: "tag" }, t("calculated"))),
      bands(r),
      el("h3", {}, t("Along the way") + " ", el("span", { class: "tag" }, t("calculated"))),
      parts(r),
      brief ? null : el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n))))].filter(Boolean));
  }).catch((e) => showError(box, e));
  return box;
}

const speed = (v) => (v == null ? "–" : num(v * 3.6, 1) + " km/h");
const rate = (v) => (v == null ? "–" : num(Math.round(v), 0) + " m/h");
const factor = (v) => (v == null ? "–" : "×" + num(v, 2));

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
      el("td", { class: "nowrap" }, `${num(x.start_distance_m / 1000, 1)}–${num(x.end_distance_m / 1000, 1)} km`),
      el("td", { class: "num" }, x.ascent_m == null ? "–" : `${metres(x.ascent_m)} / ${metres(x.descent_m)}`),
      el("td", { class: "num" }, hm(x.moving_s)),
      el("td", { class: "num" }, hm(x.not_moving_s)),
      el("td", { class: "num" }, hm(x.din_moving_s)),
      el("td", { class: "num" }, factor(x.speed_factor)))))));
  children.push(el("p", { class: "muted" }, r.last_to_first == null
    ? t("Last part against the first: unknown (needs elevation and moving time in both).")
    : t("Last part against the first, for its terrain: {f}. Above ×1 the end was faster, below slower; "
      + "this describes the hike, it does not say why.", { f: factor(r.last_to_first) })));
  // `last_to_first_beyond_chance` came with report format 35.
  if (r.last_to_first_beyond_chance != null && r.chance_range) {
    const range = { low: num(r.chance_range[0], 2), high: num(r.chance_range[1], 2) };
    children.push(el("p", {}, r.last_to_first_beyond_chance
      ? el("strong", {}, t("This is outside the range chance alone gives ({low} to {high}).", range))
      : t("This is within the range chance alone gives ({low} to {high}): no difference ALPHA can tell apart "
        + "from chance.", range)));
  }
  return el("div", {}, ...children);
}

// One bar per part: its speed factor (x1 = the DIN 33466 standard hiker).
function factorBars(list, max) {
  // Text at 24 units stays readable when the 1000-wide picture is drawn about
  // 500 px wide.
  const W = 1000, H = 180, B = 34, top = Math.max(max, 1) * 1.2, FONT = 24;
  const LABEL = 190; // room right of the bars for the ×1 label
  const slot = (W - LABEL) / list.length, bar = slot * 0.6;
  const image = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", class: "factor-bars", "aria-label": t("Speed factor by part") });
  const y1 = H - B - ((H - B) * 1) / top;
  const ref = svgEl("line", { x1: 0, x2: W, y1, y2: y1, stroke: "var(--line)", "stroke-dasharray": "6 4" });
  const refLabel = svgEl("text", { x: W - LABEL + 12, y: y1 + FONT / 3, "text-anchor": "start", style: `font-size:${FONT}px`, fill: "var(--muted)" });
  refLabel.textContent = t("×1 standard");
  image.append(ref, refLabel);
  list.forEach((x, i) => {
    const cx = slot * i + slot / 2;
    const label = svgEl("text", { x: cx, y: H - 8, "text-anchor": "middle", style: `font-size:${FONT}px` });
    label.textContent = t("Part {n}", { n: x.index + 1 });
    image.append(label);
    if (x.speed_factor == null) return;
    const h = ((H - B) * x.speed_factor) / top;
    const rect = svgEl("rect", { x: cx - bar / 2, y: H - B - h, width: bar, height: h, fill: "var(--accent)", rx: 3 });
    const title = svgEl("title");
    title.textContent = factor(x.speed_factor);
    rect.append(title);
    const value = svgEl("text", { x: cx, y: H - B - h - 6, "text-anchor": "middle", style: `font-size:${FONT}px` });
    value.textContent = factor(x.speed_factor);
    image.append(rect, value);
  });
  return image;
}
