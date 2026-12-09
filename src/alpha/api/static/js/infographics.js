// Pictures of numbers the reports already contain (Phase 11.6). The page only
// draws: shares are value / total for the bar widths, nothing is estimated.
// Colours come from the page's tokens (gradient bands, A grey, B blue).

import { el, hm, km, metres, num, svgEl } from "./dom.js";
import { t } from "./i18n.js";

// Gradient bands of the reports (DATA_MODEL §5.6), steep downhill to steep
// uphill, with the profile strip's colour for their steepness.
export const GRADIENT_BANDS = [
  ["< -25", "< −25 %", "--g3"], ["-25..-15", "−25…−15 %", "--g2"], ["-15..-5", "−15…−5 %", "--g1"],
  ["-5..5", "−5…5 %", "--g0"], ["5..15", "5…15 %", "--g1"], ["15..25", "15…25 %", "--g2"],
  ["25..40", "25…40 %", "--g3"], [">= 40", "≥ 40 %", "--g4"],
];

function svg(W, H, label) {
  return svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label });
}

function text(x, y, value, anchor = "middle", attrs = {}) {
  const node = svgEl("text", { x, y, "text-anchor": anchor, ...attrs });
  node.textContent = value;
  return node;
}

function titled(node, value) {
  const title = svgEl("title");
  title.textContent = value;
  node.append(title);
  return node;
}

// --- one track ---------------------------------------------------------------------------

// Elapsed time split into moving and stopped (an activity's recorded times).
export function timeSplit(summary) {
  const elapsed = summary.elapsed_time_s.value, moving = summary.moving_time_s.value;
  const stopped = summary.stopped_time_s.value;
  if (elapsed == null || moving == null || stopped == null || elapsed <= 0) return null;
  const W = 1000, H = 64;
  const image = svg(W, H, t("Elapsed {elapsed}: moving {moving}, stopped {stopped}",
    { elapsed: hm(elapsed), moving: hm(moving), stopped: hm(stopped) }));
  const wMoving = (moving / elapsed) * W;
  image.append(
    titled(svgEl("rect", { x: 0, y: 8, width: wMoving, height: 30, fill: "var(--accent)", rx: 3 }),
      `${t("Moving time")}: ${hm(moving)}`),
    titled(svgEl("rect", { x: wMoving, y: 8, width: W - wMoving, height: 30, fill: "var(--line)", rx: 3 }),
      `${t("Stopped time")}: ${hm(stopped)}`),
    text(4, 58, `${t("moving")} ${hm(moving)} (${Math.round((100 * moving) / elapsed)} %)`, "start"),
    text(W - 4, 58, `${t("stopped")} ${hm(stopped)} (${Math.round((100 * stopped) / elapsed)} %)`, "end"));
  const stops = summary.stop_count?.value;
  return el("div", {}, image, el("p", { class: "muted" }, t("Elapsed {elapsed}; {n} stops.",
    { elapsed: hm(elapsed), n: stops ?? "?" })));
}

// Distance per gradient band, steep downhill on the left, steep uphill on the right.
export function gradientHistogram(distribution) {
  const values = GRADIENT_BANDS.map(([key]) => distribution[key] ?? 0);
  const total = values.reduce((a, b) => a + b, 0) + (distribution.unknown ?? 0);
  if (!total) return null;
  const W = 1000, H = 190, B = 40, T = 22;
  const max = Math.max(...values) || 1;
  const slot = W / GRADIENT_BANDS.length, bar = slot * 0.72;
  const image = svg(W, H, t("Distance by gradient band"));
  image.append(svgEl("line", { x1: 0, x2: W, y1: H - B, y2: H - B, stroke: "var(--line)" }));
  GRADIENT_BANDS.forEach(([, label, colour], i) => {
    const v = values[i], cx = slot * (i + 0.5);
    const h = (v / max) * (H - B - T);
    if (v > 0) {
      image.append(titled(svgEl("rect", { x: cx - bar / 2, y: H - B - h, width: bar, height: Math.max(h, 1),
        fill: `var(${colour})`, stroke: "var(--muted)", "stroke-width": "0.5", rx: 2 }),
      `${label}: ${km(v)} (${Math.round((100 * v) / total)} %)`));
      image.append(text(cx, H - B - h - 6, km(v)));
    }
    image.append(text(cx, H - B + 16, label));
  });
  image.append(text(W * 0.25, H - 4, "← " + t("downhill")), text(W * 0.75, H - 4, t("uphill") + " →"));
  return image;
}

// Where the climb sections lie along the track (up warm, down cool).
export function climbStrip(climbs, totalM) {
  if (!climbs.length || !totalM) return null;
  const W = 1000, H = 86, Y = 26, BAR = 26, M = 24; // M: room for the end labels
  const x = (d) => M + (d / totalM) * (W - 2 * M);
  const image = svg(W, H, t("{n} climb sections along {distance}", { n: climbs.length, distance: km(totalM) }));
  image.append(svgEl("rect", { x: M, y: Y, width: W - 2 * M, height: BAR, fill: "var(--bg)", stroke: "var(--line)", rx: 3 }));
  for (const c of climbs) {
    const up = c.direction === "up";
    const x0 = x(c.start_distance_m), w = Math.max(2, x(c.end_distance_m) - x0);
    const change = (up ? "+" : "−") + metres(c.elevation_change_m);
    image.append(titled(svgEl("rect", { x: x0, y: Y, width: w, height: BAR, rx: 2,
      fill: up ? "var(--g3)" : "var(--g1)" }),
    t("{direction} from km {from} to km {to}: {change}, mean {mean} %", {
      direction: t(c.direction), from: num(c.start_distance_m / 1000, 2), to: num(c.end_distance_m / 1000, 2),
      change, mean: num(Math.abs(c.mean_gradient_percent), 0) })));
    if (w > 46) image.append(text(x0 + w / 2, Y - 6, change));
  }
  const step = totalM > 20000 ? 5000 : totalM > 5000 ? 1000 : 500;
  for (let d = 0; d <= totalM; d += step) image.append(text(x(d), H - 6, num(d / 1000, 1, 0) + " km"));
  return el("div", {}, image, el("div", { class: "legend" },
    el("span", {}, el("span", { class: "swatch", style: "background: var(--g3)" }), t("uphill")),
    el("span", {}, el("span", { class: "swatch", style: "background: var(--g1)" }), t("downhill"))));
}

// --- two tracks ---------------------------------------------------------------------------

// A and B side by side for each metric, each pair scaled to its larger value.
export function metricPairs(metrics, labels) {
  const rows = metrics.filter((m) => m.a != null || m.b != null);
  if (!rows.length) return null;
  const W = 1000, rowH = 46, L = 190, R = 120;
  const image = svg(W, rows.length * rowH + 8, t("A and B per metric"));
  rows.forEach((m, i) => {
    const [label, fmt] = labels[m.metric];
    const y = 6 + i * rowH;
    const max = Math.max(m.a ?? 0, m.b ?? 0) || 1;
    const w = (v) => ((v ?? 0) / max) * (W - L - R);
    image.append(text(0, y + 18, t(label), "start", { "font-size": "13", fill: "var(--text)" }));
    for (const [side, value, colour, dy] of [["A", m.a, "var(--muted)", 0], ["B", m.b, "var(--accent)", 18]]) {
      if (value != null) {
        image.append(titled(svgEl("rect", { x: L, y: y + dy, width: Math.max(w(value), 1), height: 14, fill: colour, rx: 2 }),
          `${side}: ${fmt(value)}`));
      }
      image.append(text(L + w(value) + 6, y + dy + 12, `${side} ${fmt(value)}`, "start"));
    }
    if (m.material) image.append(text(0, y + 38, t("large difference"), "start", { fill: "var(--warn)" }));
  });
  return image;
}

// Gradient bands of A and B, bars side by side per band.
export function gradientPairs(bands) {
  const byKey = new Map(bands.map((b) => [b.band, b]));
  const pairs = GRADIENT_BANDS.map(([key, label]) => [label, byKey.get(key)?.a ?? 0, byKey.get(key)?.b ?? 0]);
  const max = Math.max(...pairs.flatMap(([, a, b]) => [a, b])) || 0;
  if (!max) return null;
  const W = 1000, H = 200, B = 40, T = 18;
  const slot = W / pairs.length, bar = slot * 0.34;
  const image = svg(W, H, t("Distance by gradient band, A and B"));
  image.append(svgEl("line", { x1: 0, x2: W, y1: H - B, y2: H - B, stroke: "var(--line)" }));
  pairs.forEach(([label, a, b], i) => {
    const cx = slot * (i + 0.5);
    for (const [side, v, colour, dx] of [["A", a, "var(--muted)", -bar], ["B", b, "var(--accent)", 0]]) {
      const h = (v / max) * (H - B - T);
      if (v > 0) {
        image.append(titled(svgEl("rect", { x: cx + dx, y: H - B - h, width: bar - 2, height: Math.max(h, 1), fill: colour, rx: 2 }),
          `${side} ${label}: ${km(v)}`));
      }
    }
    image.append(text(cx, H - B + 16, label));
  });
  image.append(text(W * 0.25, H - 4, "← " + t("downhill")), text(W * 0.75, H - 4, t("uphill") + " →"));
  return el("div", {}, image, pairLegend());
}

// Both elevation profiles over distance (each from its own start).
export function profileOverlay(profileA, profileB) {
  const line = (profile) => {
    const bins = profile.filter((b) => b.ele_start_m != null && b.ele_end_m != null);
    if (!bins.length) return null;
    return [[bins[0].start_distance_m, bins[0].ele_start_m], ...bins.map((b) => [b.end_distance_m, b.ele_end_m])];
  };
  const a = line(profileA), b = line(profileB);
  if (!a && !b) return null;
  const points = [...(a || []), ...(b || [])];
  const total = Math.max(...points.map(([d]) => d));
  let lo = Math.min(...points.map(([, e]) => e)), hi = Math.max(...points.map(([, e]) => e));
  const pad = Math.max(10, (hi - lo) * 0.05); lo -= pad; hi += pad;
  const W = 1000, H = 260, L = 50, R = 10, T = 10, B = 30;
  const x = (d) => L + (d / total) * (W - L - R);
  const y = (e) => T + (1 - (e - lo) / (hi - lo)) * (H - T - B);
  const image = svg(W, H, t("Elevation profiles of A and B over distance"));
  for (let i = 0; i <= 4; i++) {
    const e = lo + pad + (i / 4) * (hi - lo - 2 * pad);
    image.append(svgEl("line", { x1: L, x2: W - R, y1: y(e), y2: y(e), stroke: "var(--line)", "stroke-width": "0.5" }),
      text(L - 6, y(e) + 4, Math.round(e) + " m", "end"));
  }
  const step = total > 20000 ? 5000 : total > 5000 ? 1000 : 500;
  for (let d = 0; d <= total; d += step) image.append(text(x(d), H - 8, num(d / 1000, 1, 0) + " km"));
  const draw = (pts, colour, width) => {
    if (!pts) return;
    image.append(svgEl("polyline", { points: pts.map(([d, e]) => `${x(d).toFixed(1)},${y(e).toFixed(1)}`).join(" "),
      fill: "none", stroke: colour, "stroke-width": width, "stroke-linejoin": "round" }));
  };
  draw(a, "var(--muted)", "3");
  draw(b, "var(--accent)", "2");
  return el("div", {}, image, pairLegend(),
    el("p", { class: "muted" }, t("Each profile starts at its own 0 km; the tracks need not run side by side.")));
}

function pairLegend() {
  return el("div", { class: "legend" },
    el("span", {}, el("span", { class: "swatch", style: "background: var(--muted)" }), "A"),
    el("span", {}, el("span", { class: "swatch", style: "background: var(--accent)" }), "B"));
}

// --- scenarios: estimated moving time and what was recorded -------------------------------

// The scenarios' moving times as a range, with recorded moving times marked
// (moving against moving: breaks are not part of either).
export function scenarioRange(s) {
  const estimates = s.scenarios.map((sc) => [t(sc.label), sc.breakdown_s.moving]).sort((a, b) => a[1] - b[1]);
  const observed = s.observed.filter((o) => o.moving_time_s != null);
  if (!estimates.length) return null;
  const values = [...estimates.map(([, v]) => v), ...observed.map((o) => o.moving_time_s)];
  const lo = Math.min(...values) * 0.9, hi = Math.max(...values) * 1.08;
  const W = 1000, L = 20, R = 20, Y = 54;
  const H = 96 + observed.length * 22;
  const x = (v) => L + ((v - lo) / (hi - lo)) * (W - L - R);
  const image = svg(W, H, t("Estimated moving time {lo} to {hi}", {
    lo: hm(estimates[0][1]), hi: hm(estimates[estimates.length - 1][1]) }));
  const first = estimates[0][1], last = estimates[estimates.length - 1][1];
  image.append(titled(svgEl("rect", { x: x(first), y: Y - 12, width: Math.max(2, x(last) - x(first)), height: 24,
    fill: "var(--area)", stroke: "var(--est)", rx: 4 }), t("estimated range")));
  for (const [label, v] of estimates) {
    image.append(svgEl("line", { x1: x(v), x2: x(v), y1: Y - 12, y2: Y + 12, stroke: "var(--est)", "stroke-width": "2" }),
      text(x(v), Y - 18, `${label} ${hm(v)}`, "middle", { fill: "var(--est)" }));
  }
  const stepH = hi - lo > 6 * 3600 ? 3600 : 1800;
  for (let v = Math.ceil(lo / stepH) * stepH; v <= hi; v += stepH) {
    image.append(svgEl("line", { x1: x(v), x2: x(v), y1: Y + 14, y2: Y + 20, stroke: "var(--muted)" }),
      text(x(v), Y + 32, hm(v)));
  }
  observed.forEach((o, i) => {
    const yy = Y + 52 + i * 22, xx = x(o.moving_time_s);
    image.append(svgEl("line", { x1: xx, x2: xx, y1: Y - 12, y2: yy - 10, stroke: "var(--obs)", "stroke-width": "2",
      "stroke-dasharray": "3 3" }),
    titled(svgEl("circle", { cx: xx, cy: Y, r: 6, fill: "var(--obs)" }), `#${o.track_id}: ${hm(o.moving_time_s)}`),
    text(xx, yy, t("#{id} recorded {time}", { id: o.track_id, time: hm(o.moving_time_s) }),
      xx > W * 0.8 ? "end" : xx < W * 0.2 ? "start" : "middle", { fill: "var(--obs)" }));
  });
  return el("div", {}, image, el("div", { class: "legend" },
    el("span", {}, el("span", { class: "swatch", style: "background: var(--est)" }), t("estimated moving time (scenarios)")),
    observed.length ? el("span", {}, el("span", { class: "swatch", style: "background: var(--obs); border-radius: 50%" }),
      t("recorded moving time")) : null));
}

// --- personal speeds -------------------------------------------------------------------------

// The fitted factor on a line: the range for one new hike (light), the range of
// the average (darker), your factor, the DIN standard, and each fitted activity.
export function factorLine(report) {
  const m = report.models.multiplier;
  const dots = report.activities.map((a) => [a.track_id, a.implied_speed_multiplier]).filter(([, v]) => v != null);
  const single = m.single_activity_interval_95, average = m.average_interval_95;
  const values = [1, ...dots.map(([, v]) => v), ...(single || []), ...(m.speed_multiplier ? [m.speed_multiplier] : [])];
  if (values.length < 2) return null;
  const lo = Math.min(...values) - 0.1, hi = Math.max(...values) + 0.1;
  const W = 1000, L = 20, R = 20, Y = 60, H = 122;
  const x = (v) => L + ((v - lo) / (hi - lo)) * (W - L - R);
  const image = svg(W, H, t("Your speed factor against the DIN standard hiker"));
  const step = hi - lo > 1.5 ? 0.25 : 0.1;
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
    image.append(svgEl("line", { x1: x(v), x2: x(v), y1: Y + 26, y2: Y + 32, stroke: "var(--muted)" }),
      text(x(v), Y + 46, "x" + num(v, 2)));
  }
  if (single) {
    image.append(titled(svgEl("rect", { x: x(single[0]), y: Y - 18, width: x(single[1]) - x(single[0]), height: 36,
      fill: "var(--area)", rx: 4 }), t("one new hike: x{lo}–x{hi} (95 %)", { lo: num(single[0], 2), hi: num(single[1], 2) })));
  }
  if (average) {
    image.append(titled(svgEl("rect", { x: x(average[0]), y: Y - 8, width: x(average[1]) - x(average[0]), height: 16,
      fill: "var(--accent)", opacity: "0.35", rx: 3 }),
    t("your average: x{lo}–x{hi} (95 %)", { lo: num(average[0], 2), hi: num(average[1], 2) })));
  }
  image.append(svgEl("line", { x1: x(1), x2: x(1), y1: Y - 26, y2: Y + 26, stroke: "var(--muted)", "stroke-dasharray": "2 4" }),
    text(x(1), Y - 32, t("DIN standard x1.00")));
  for (const [id, v] of dots) {
    image.append(titled(svgEl("circle", { cx: x(v), cy: Y, r: 5, fill: "var(--panel)", stroke: "var(--text)",
      "stroke-width": "1.5" }), `#${id}: x${num(v, 2)}`));
  }
  if (m.speed_multiplier != null) {
    const xm = x(m.speed_multiplier);
    image.append(svgEl("line", { x1: xm, x2: xm, y1: Y - 26, y2: Y + 26, stroke: "var(--accent)", "stroke-width": "3" }),
      text(xm, Y - 32, t("you x{k}", { k: num(m.speed_multiplier, 2) }), "middle",
        { fill: "var(--accent)", "font-size": "14", "font-weight": "600" }));
  }
  const parts = [image];
  if (single && average) {
    parts.push(el("p", { class: "muted" }, t("Your factor x{k}: the average lies within x{alo}–x{ahi}; one new hike "
      + "within x{slo}–x{shi} (95 %). Dots: the fitted activities.", {
      k: num(m.speed_multiplier, 2), alo: num(average[0], 2), ahi: num(average[1], 2),
      slo: num(single[0], 2), shi: num(single[1], 2) })));
  }
  return el("div", {}, ...parts);
}

// How far each model is from enough routes.
export function routeGates(report) {
  const rows = [
    [t("Model 1: one speed factor"), report.models.multiplier],
    [t("Model 2: flat and vertical factors"), report.models.split],
  ];
  return el("div", { class: "gates" }, ...rows.map(([label, model]) => {
    const have = Math.min(report.n_routes, model.min_routes);
    const done = model.status === "fitted";
    return el("div", { class: "gate" },
      el("div", { class: "row" }, el("strong", {}, label),
        el("span", { class: done ? "observed" : "muted" }, done ? t("fitted") : t(model.status))),
      el("div", { class: "gate-bar", role: "img",
        "aria-label": t("{n} routes (needs {need})", { n: report.n_routes, need: model.min_routes }) },
      el("div", { class: "gate-fill" + (done ? " done" : ""), style: `width: ${Math.round((100 * have) / model.min_routes)}%` })),
      el("div", { class: "muted" }, t("{n} routes (needs {need})", { n: report.n_routes, need: model.min_routes })
        // The server's reason, when it is more than the count (e.g. too similar routes).
        + (model.reason && !done && report.n_routes >= model.min_routes ? ` · ${model.reason}` : "")));
  }));
}
