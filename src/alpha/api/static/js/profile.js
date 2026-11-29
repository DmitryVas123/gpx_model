// Elevation profile with the gradient strip (SVG). Linked to the map: moving
// over the profile calls onHover(distance or null); the returned function
// moves the profile's cursor from the map. A readout at the cursor shows the
// distance, the elevation, and the bin's gradient (values of the analysis;
// the elevation between a bin's ends is drawn as the straight line it is).
// { compact: true } draws a low version without the legend, for the header.

import { el, km, metres, svgEl, num } from "./dom.js";
import { t } from "./i18n.js";

export const BANDS = [
  ["< 5 %", 5, "--g0"], ["5–15 %", 15, "--g1"], ["15–25 %", 25, "--g2"],
  ["25–40 %", 40, "--g3"], ["40–60 %", 60, "--g4"], ["≥ 60 %", Infinity, "--g5"],
];
const bandColor = (g) => (g == null ? "var(--line)" : `var(${BANDS.find(([, hi]) => Math.abs(g) < hi)[2]})`);

export function renderProfile(box, legend, analysis, onHover, { compact = false } = {}) {
  const bins = analysis.profile.filter((b) => b.ele_start_m != null && b.ele_end_m != null);
  if (!bins.length) {
    box.replaceChildren(compact ? "" : el("p", { class: "muted" }, t("No elevation: profile unknown.")));
    legend?.replaceChildren();
    return () => {};
  }
  const W = 1000, H = compact ? 120 : 260, L = 50, R = 10, T = compact ? 22 : 24;
  const strip = compact ? 6 : 14, B = (compact ? 22 : 34) + strip;
  const total = bins[bins.length - 1].end_distance_m;
  const eles = bins.flatMap((b) => [b.ele_start_m, b.ele_end_m]);
  let lo = Math.min(...eles), hi = Math.max(...eles);
  const pad = Math.max(10, (hi - lo) * 0.05); lo -= pad; hi += pad;
  const x = (d) => L + (d / total) * (W - L - R);
  const y = (e) => T + (1 - (e - lo) / (hi - lo)) * (H - T - B);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", class: compact ? "profile compact" : "profile",
    "aria-label": t("Elevation profile, {distance}, {low} to {high}",
      { distance: km(total), low: metres(lo + pad), high: metres(hi - pad) }) });

  const points = [[x(0), y(bins[0].ele_start_m)], ...bins.map((b) => [x(b.end_distance_m), y(b.ele_end_m)])];
  const line = points.map(([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(" ");
  const base = H - B;
  svg.append(svgEl("polygon", { points: `${x(0)},${base} ${line} ${x(total)},${base}`, fill: "var(--area)" }));
  svg.append(svgEl("polyline", { points: line, fill: "none", stroke: "var(--accent)", "stroke-width": "2" }));
  for (const b of analysis.profile) {
    const rect = svgEl("rect", { x: x(b.start_distance_m), y: base + 3, height: strip,
      width: Math.max(0.5, x(b.end_distance_m) - x(b.start_distance_m)), fill: bandColor(b.gradient_percent) });
    if (!compact) {
      const title = svgEl("title");
      title.textContent = `km ${num((b.start_distance_m / 1000), 2)}: `
        + (b.gradient_percent == null ? t("unknown") : num(b.gradient_percent, 0) + " %");
      rect.append(title);
    }
    svg.append(rect);
  }
  const ticks = compact ? 1 : 5;
  for (let i = 0; i <= ticks; i++) {
    const e = lo + pad + (i / ticks) * (hi - lo - 2 * pad);
    svg.append(svgEl("line", { x1: L, x2: W - R, y1: y(e), y2: y(e), stroke: "var(--line)", "stroke-width": "0.5" }));
    const label = svgEl("text", { x: L - 6, y: y(e) + 4, "text-anchor": "end" });
    label.textContent = Math.round(e) + " m"; svg.append(label);
  }
  const step = total > 20000 ? 5000 : total > 5000 ? 1000 : 500;
  for (let d = 0; d <= total; d += step * (compact ? 2 : 1)) {
    const label = svgEl("text", { x: x(d), y: H - 5, "text-anchor": "middle" });
    label.textContent = num(d / 1000, 1, 0) + " km"; svg.append(label);
  }

  // Cursor and readout.
  const cursor = svgEl("line", { y1: T, y2: base, stroke: "var(--text)", "stroke-width": "1", visibility: "hidden" });
  const dot = svgEl("circle", { r: 4, fill: "var(--accent)", stroke: "var(--panel)", "stroke-width": "2", visibility: "hidden" });
  const readout = svgEl("text", { y: T - 8, class: "readout", visibility: "hidden" });
  svg.append(cursor, dot, readout);
  const binAt = (d) => bins.find((b) => d <= b.end_distance_m) || bins[bins.length - 1];
  const moveCursor = (d) => {
    const hidden = d == null;
    for (const node of [cursor, dot, readout]) node.setAttribute("visibility", hidden ? "hidden" : "visible");
    if (hidden) return;
    const b = binAt(d);
    const f = b.end_distance_m > b.start_distance_m
      ? Math.min(1, Math.max(0, (d - b.start_distance_m) / (b.end_distance_m - b.start_distance_m))) : 0;
    const e = b.ele_start_m + f * (b.ele_end_m - b.ele_start_m);
    cursor.setAttribute("x1", x(d)); cursor.setAttribute("x2", x(d));
    dot.setAttribute("cx", x(d)); dot.setAttribute("cy", y(e));
    readout.textContent = `km ${num(d / 1000, 2)} · ${Math.round(e)} m · `
      + (b.gradient_percent == null ? t("unknown") : `${num(b.gradient_percent, 0)} %`);
    const right = x(d) > W * 0.75;
    readout.setAttribute("x", x(d) + (right ? -8 : 8));
    readout.setAttribute("text-anchor", right ? "end" : "start");
  };
  svg.addEventListener("mousemove", (e) => {
    const r = svg.getBoundingClientRect();
    const d = Math.min(total, Math.max(0, ((((e.clientX - r.left) / r.width) * W - L) / (W - L - R)) * total));
    moveCursor(d);
    onHover(d);
  });
  svg.addEventListener("mouseleave", () => { moveCursor(null); onHover(null); });
  box.replaceChildren(svg);
  legend?.replaceChildren(el("span", {}, t("Gradient per 50 m bin (absolute):")), ...BANDS.map(([label, , color]) =>
    el("span", {}, el("span", { class: "swatch", style: `background: var(${color})` }), label)));
  return moveCursor;
}
