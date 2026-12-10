// Progress (Phase 11.4, ADR-026): your activities over time. Every value comes
// from GET /progress: points are observed, the band is fitted. The page draws
// them and states no trend.

import { api, state } from "./api.js";
import { activities, el, hm, km, metres, metric, showError, svgEl, table, num, trackName } from "./dom.js";
import { CONDITIONS, EQUIPMENT, SEASONS, contextText, seasonColour } from "./context.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";
import { repeatedClimbs } from "./climbs.js";

const EFFORT_COLOURS = { easy: "--e-easy", normal: "--e-normal", hard: "--e-hard" };
const effortColour = (e) => `var(${EFFORT_COLOURS[e] || "--e-none"})`;
const BEST_LABELS = {
  longest: "Longest", most_ascent: "Most ascent", highest: "Highest point",
  longest_moving: "Longest moving time", fastest_climb: "Fastest climb",
};
// Kept while the page is open. colour: effort | season; only: "" or "season:winter",
// "conditions:wet", "equipment:poles" (Phase 12.2).
const view = { effort: "normal", volume: "distance", colour: "effort", only: "" };

export async function renderProgress(container) {
  const page = el("div", { class: "page" });
  container.replaceChildren(page);
  const effort = el("select", { "aria-label": t("Efforts of the fitted band") },
    ...["normal", "all", "easy", "hard"].map((e) => el("option", { value: e }, t(e))));
  effort.value = view.effort;
  effort.addEventListener("change", () => { view.effort = effort.value; renderProgress(container); });
  const body = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  page.append(el("section", { class: "card" },
    el("div", { class: "chart-head" },
      el("h2", {}, t("Progress")),
      el("label", {}, t("Fitted band from efforts") + " ", effort)),
    exportLink(), body));
  let r;
  try {
    const q = new URLSearchParams({ effort: view.effort, elevation: state.elevation });
    r = await api(`/progress?${q}`);
  } catch (e) { showError(body, e); return; }
  if (!r.activities.length) {
    body.replaceChildren(el("p", { class: "empty" }, t("No activities yet. Import recorded hikes to see them over time.")));
    return;
  }
  body.replaceChildren(...[
    r.synthetic_data ? el("p", { class: "warn" }, t("Synthetic profile: these are generated test hikes.")) : null,
    // `years` came with report format 19; an older server simply has none.
    r.years?.length ? el("h3", {}, t("Year in numbers") + " ", el("span", { class: "tag" }, t("calculated"))) : null,
    r.years?.length ? years(r.years) : null,
    el("h3", {}, t("Speed factor by date") + " ", el("span", { class: "tag observed" }, t("observed"))),
    speedSection(r),
    el("h3", {}, t("Personal bests") + " ", el("span", { class: "tag observed" }, t("observed"))),
    bests(r),
    volume(r),
    el("h3", {}, t("Linked to the same plan")),
    repeated(r),
    // `same_line_routes` came with report format 31 (ADR-032).
    r.same_line_routes ? el("h3", {}, t("Same line, by shape") + " ", el("span", { class: "tag" }, t("calculated"))) : null,
    r.same_line_routes ? sameLine(r) : null,
    // `repeated_climbs` came with report format 38 (Phase 16.3, ADR-040).
    r.repeated_climbs ? el("h3", {}, t("Climbs walked more than once") + " ", el("span", { class: "tag" }, t("calculated"))) : null,
    r.repeated_climbs ? repeatedClimbs(r) : null,
    r.left_out.length ? el("h3", {}, t("Not included")) : null,
    r.left_out.length ? el("ul", { class: "notes" }, ...r.left_out.map((x) =>
      el("li", {}, `#${x.track_id} ${x.name || t("(unnamed)")}: ${x.reason}`))) : null,
    el("h3", {}, t("Notes")),
    el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n)))),
  ].filter((part) => part != null));
}

// Every track's values as one ZIP (Phase 17.2): GET /export.zip with the
// elevation series chosen in the header.
function exportLink() {
  const q = new URLSearchParams({ elevation: state.elevation });
  return el("p", { class: "export-data" },
    el("a", { href: `/export.zip?${q}`, download: "" }, t("Download all values (ZIP: CSV and JSON)")), " ",
    el("span", { class: "muted" },
      t("Every track, planned routes included, and the trip days, with the elevation chosen above. It contains your track names, dates, and notes; no coordinates or places. The original files are kept by alpha backup.")));
}

// --- year in numbers (sums from the report, the two latest years) --------------------
function years(list) {
  return el("div", { class: "years" }, ...list.slice(-2).reverse().map((y) => {
    const partly = (known) => (known < y.activities ? t(" (known on {k})", { k: known }) : "");
    return el("div", { class: "year" },
      el("div", { class: "year-title" }, y.year),
      el("div", { class: "year-grid" },
        metric(t("Activities"), String(y.activities)),
        metric(t("Distance"), km(y.distance_m)),
        metric(t("Ascent"), metres(y.ascent_m) + partly(y.ascent_known), y.ascent_m == null),
        metric(t("Moving time"), hm(y.moving_time_s) + partly(y.moving_known), y.moving_time_s == null)));
  }));
}

// --- speed factor by date ---------------------------------------------------------------
function niceStep(range) {
  for (const s of [0.05, 0.1, 0.2, 0.25, 0.5, 1, 2]) if (range / s <= 6) return s;
  return 5;
}

// Colour by effort or season; highlight one season, condition, or equipment
// (the others stay as faint dots, so the picture keeps its scale).
function speedSection(r) {
  const colour = el("select", { "aria-label": t("Colour by") },
    el("option", { value: "effort" }, t("effort")), el("option", { value: "season" }, t("season")));
  colour.value = view.colour;
  const group = (title, field, options) => el("optgroup", { label: t(title) },
    ...options.map(([value, label]) => el("option", { value: `${field}:${value}` }, t(label))));
  const only = el("select", { "aria-label": t("Highlight") },
    el("option", { value: "" }, t("all activities")),
    group("Season", "season", SEASONS), group("Conditions", "conditions", CONDITIONS),
    group("Equipment", "equipment", EQUIPMENT));
  only.value = view.only;
  const chart = el("div", {});
  const draw = () => {
    view.colour = colour.value; view.only = only.value;
    chart.replaceChildren(speedChart(r));
  };
  colour.addEventListener("change", draw);
  only.addEventListener("change", draw);
  draw();
  return el("div", {}, el("div", { class: "chart-tools" },
    el("label", {}, t("Colour by") + " ", colour), el("label", {}, t("Highlight") + " ", only)), chart);
}

function matches(a) {
  if (!view.only) return true;
  const [field, value] = view.only.split(":");
  return field === "season" ? a.season === value : (a[field] || []).includes(value);
}

const dotColour = (a) => (view.colour === "season" ? seasonColour(a.season) : effortColour(a.effort));

function speedChart(r) {
  const points = r.activities.filter((a) => a.started_at_utc && a.speed_factor != null);
  const missing = r.activities.filter((a) => !a.started_at_utc || a.speed_factor == null);
  const fit = r.fitted;
  const band = fit.single_activity_interval_95;
  const box = el("div", {});
  if (!points.length) {
    box.append(el("p", { class: "muted" }, t("No activity has both a date and a speed factor.")));
    return box;
  }
  const W = 1000, H = 300, L = 54, R = 16, T = 14, B = 34;
  const times = points.map((a) => Date.parse(a.started_at_utc));
  let t0 = Math.min(...times), t1 = Math.max(...times);
  const day = 86400000;
  const padT = Math.max(15 * day, (t1 - t0) * 0.04);
  t0 -= padT; t1 += padT;
  const ys = [...points.map((a) => a.speed_factor), 1, ...(band || []), ...(fit.speed_multiplier ? [fit.speed_multiplier] : [])];
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  const padY = Math.max(0.1, (y1 - y0) * 0.1);
  y0 = Math.max(0, y0 - padY); y1 += padY;
  const x = (ms) => L + ((ms - t0) / (t1 - t0)) * (W - L - R);
  const y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": t("Speed factor of {n} activities by date", { n: points.length }) });

  // Axes: factor ticks and month labels.
  const step = niceStep(y1 - y0);
  for (let v = Math.ceil(y0 / step) * step; v <= y1 + 1e-9; v += step) {
    svg.append(svgEl("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "var(--line)", "stroke-width": "0.5" }));
    const label = svgEl("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" });
    label.textContent = "x" + num(v, 2); svg.append(label);
  }
  const months = monthStarts(t0, t1);
  const every = Math.max(1, Math.ceil(months.length / 8));
  months.forEach((ms, i) => {
    if (i % every) return;
    const label = svgEl("text", { x: x(ms), y: H - 8, "text-anchor": "middle" });
    label.textContent = new Date(ms).toISOString().slice(0, 7); svg.append(label);
    svg.append(svgEl("line", { x1: x(ms), x2: x(ms), y1: H - B, y2: H - B + 4, stroke: "var(--muted)" }));
  });

  // The fitted band (one new hike, 95 %) and factor, then the DIN reference.
  if (band) {
    svg.append(svgEl("rect", { x: L, width: W - L - R, y: y(band[1]), height: Math.max(1, y(band[0]) - y(band[1])),
      fill: "var(--area)" }));
  }
  if (fit.speed_multiplier != null) {
    svg.append(svgEl("line", { x1: L, x2: W - R, y1: y(fit.speed_multiplier), y2: y(fit.speed_multiplier),
      stroke: "var(--accent)", "stroke-width": "1.5", "stroke-dasharray": "6 4" }));
  }
  svg.append(svgEl("line", { x1: L, x2: W - R, y1: y(1), y2: y(1), stroke: "var(--muted)", "stroke-width": "1",
    "stroke-dasharray": "2 4" }));
  const din = svgEl("text", { x: W - R - 4, y: y(1) - 5, "text-anchor": "end" });
  din.textContent = t("DIN standard hiker (x1.00)"); svg.append(din);

  // Faint (not highlighted) dots first, so the highlighted ones stay on top.
  const shown = points.filter(matches);
  for (const a of [...points.filter((p) => !matches(p)), ...shown]) {
    const colour = dotColour(a);
    const link = svgEl("a", { href: `#/track/${a.track_id}/overview` });
    const dot = svgEl("circle", { cx: x(Date.parse(a.started_at_utc)), cy: y(a.speed_factor), r: 6,
      fill: a.in_fit ? colour : "var(--panel)", stroke: colour, "stroke-width": "2",
      opacity: matches(a) ? "1" : "0.18" });
    const title = svgEl("title");
    const context = contextText(a);
    title.textContent = `#${a.track_id} ${a.name || t("(unnamed)")}, ${a.started_at_utc.slice(0, 10)}: `
      + `x${num(a.speed_factor, 2)} (${t(a.effort || "not stated")}${a.in_fit ? ", " + t("in the fit") : ""})`
      + (context ? ` · ${context}` : "");
    dot.append(title); link.append(dot); svg.append(link);
  }
  box.append(svg, legend(r));
  if (view.only) {
    box.append(el("p", { class: "muted" }, t("Highlighted: {n} of {m} plotted activities.",
      { n: shown.length, m: points.length })));
  }
  if (missing.length) {
    box.append(el("p", { class: "muted" }, t("Not plotted (no date, moving time, or elevation): ")
      + missing.map((a) => `#${a.track_id}`).join(", ")));
  }
  return box;
}

function monthStarts(t0, t1) {
  const out = [];
  const d = new Date(t0);
  let ms = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1);
  while (ms <= t1) {
    out.push(ms);
    const m = new Date(ms);
    ms = Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + 1, 1);
  }
  return out;
}

function legend(r) {
  const fit = r.fitted;
  const keys = view.colour === "season" ? [...SEASONS.map(([s]) => s), null] : ["easy", "normal", "hard", null];
  const paint = view.colour === "season" ? seasonColour : effortColour;
  const items = keys.map((k) => el("span", {},
    el("span", { class: "swatch", style: `background: ${paint(k)}; border-radius: 50%` }),
    t(k || (view.colour === "season" ? "undated" : "not stated"))));
  items.push(el("span", {}, t("filled = used by the fitted model")));
  const band = fit.single_activity_interval_95;
  const text = fit.speed_multiplier != null && band
    ? t("Band: your fitted factor x{k} ({effort} efforts, {n} routes); shaded: x{lo}–x{hi}, the 95 % range for one new hike.",
      { k: num(fit.speed_multiplier, 2), effort: t(fit.effort), n: fit.n_routes,
        lo: num(band[0], 2), hi: num(band[1], 2) })
    : t("No band: the personal model is not fitted ({n} routes with {effort} efforts).",
      { n: fit.n_routes, effort: t(fit.effort) });
  return el("div", {}, el("div", { class: "legend" }, ...items), el("p", { class: "muted" }, text));
}

// --- personal bests ----------------------------------------------------------------------
function bests(r) {
  if (!r.bests.length) return el("p", { class: "muted" }, t("none"));
  return el("div", { class: "bests" }, ...r.bests.map((b) => {
    const value = b.unit === "s" ? hm(b.value)
      : b.unit === "m/h" ? `${Math.round(b.value)} m/h`
        : b.key === "longest" ? km(b.value) : metres(b.value);
    const card = metric(t(BEST_LABELS[b.key] || b.key), value);
    const date = b.started_at_utc ? b.started_at_utc.slice(0, 10) : t("undated");
    card.append(el("div", {}, el("a", { href: `#/track/${b.track_id}/overview` },
      `#${b.track_id} ${b.name || t("(unnamed)")}`), el("span", { class: "muted" }, ` · ${date}`)));
    if (b.climb) {
      card.append(el("div", { class: "muted", style: "font-size:12px" }, t("{gain} in {time}, km {from}–{to}, stops included", {
        gain: metres(b.climb.gain_m), time: hm(b.climb.elapsed_s),
        from: num((b.climb.start_distance_m / 1000), 2), to: num((b.climb.end_distance_m / 1000), 2) })));
    }
    return card;
  }));
}

// --- volume per month --------------------------------------------------------------------
const VOLUME = {
  distance: ["Distance", (m) => m.distance_m, (v) => km(v), null],
  ascent: ["Ascent", (m) => m.ascent_m, (v) => metres(v), "ascent_known"],
  moving: ["Moving time", (m) => m.moving_time_s, (v) => hm(v), "moving_known"],
};

function volume(r) {
  const box = el("div", {});
  const pick = el("select", { "aria-label": t("Value per month") },
    ...Object.entries(VOLUME).map(([key, [label]]) => el("option", { value: key }, t(label))));
  pick.value = view.volume;
  const chart = el("div", {});
  const draw = () => { view.volume = pick.value; chart.replaceChildren(monthBars(r.months, VOLUME[pick.value])); };
  pick.addEventListener("change", draw);
  box.append(el("div", { class: "chart-head" },
    el("h3", {}, t("Per month (UTC)") + " ", el("span", { class: "tag" }, t("calculated"))),
    el("label", {}, t("Show") + " ", pick)), chart);
  draw();
  return box;
}

function monthBars(months, [, value, fmt, knownKey]) {
  if (!months.length) return el("p", { class: "muted" }, t("No dated activities."));
  // Every month from the first to the last, so gaps show as gaps.
  const byMonth = new Map(months.map((m) => [m.month, m]));
  const all = [];
  let [yy, mm] = months[0].month.split("-").map(Number);
  const last = months[months.length - 1].month;
  for (;;) {
    const key = `${yy}-${String(mm).padStart(2, "0")}`;
    all.push(key);
    if (key === last || all.length > 600) break;
    mm += 1; if (mm > 12) { mm = 1; yy += 1; }
  }
  const W = 1000, H = 220, L = 10, R = 10, T = 22, B = 28;
  const values = all.map((k) => (byMonth.has(k) ? value(byMonth.get(k)) : null));
  const max = Math.max(...values.filter((v) => v != null), 0) || 1;
  const slot = (W - L - R) / all.length;
  const bar = Math.min(48, slot * 0.7);
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("Values per month") });
  svg.append(svgEl("line", { x1: L, x2: W - R, y1: H - B, y2: H - B, stroke: "var(--line)" }));
  const every = Math.max(1, Math.ceil(all.length / 12));
  all.forEach((key, i) => {
    const cx = L + slot * (i + 0.5);
    const v = values[i];
    if (v != null) {
      const h = (v / max) * (H - T - B);
      const rect = svgEl("rect", { x: cx - bar / 2, y: H - B - h, width: bar, height: Math.max(h, 1), fill: "var(--accent)", rx: 2 });
      const m = byMonth.get(key);
      const title = svgEl("title");
      title.textContent = `${key}: ${fmt(v)}, ${activities(m.activities)}`
        + (knownKey && m[knownKey] < m.activities ? t(" (known on {k})", { k: m[knownKey] }) : "");
      rect.append(title); svg.append(rect);
      if (all.length <= 18) {
        const label = svgEl("text", { x: cx, y: H - B - h - 5, "text-anchor": "middle" });
        label.textContent = fmt(v); svg.append(label);
      }
    }
    if (i % every === 0) {
      const label = svgEl("text", { x: cx, y: H - 8, "text-anchor": "middle" });
      label.textContent = key; svg.append(label);
    }
  });
  return svg;
}

// --- same line, by shape (ADR-032) -------------------------------------------------------
const DIRECTION = { same: "same way", reversed: "other way round", unclear: "unclear" };

function sameLine(r) {
  const share = num(100 * r.params.same_line_min_share, 0);
  const intro = el("p", { class: "muted" }, t("Activities that each follow the other's line for at least {p} %, "
    + "linked to a plan or not. The direction is relative to the first activity.", { p: share }));
  if (!r.same_line_routes.length) return el("div", {}, intro, el("p", { class: "muted" }, t("None found.")));
  return el("div", {}, intro, ...r.same_line_routes.map((group) => el("div", {},
    el("p", {}, el("strong", {}, groupName(group)), " · ", activities(group.activities.length), " · ",
      t("lowest match {p} %", { p: num(100 * group.min_share, 0) }), " · ",
      el("a", { href: `#/track/${group.activities[0].track_id}/overview/walks` }, t("Compare these walks"))),
    el("div", { class: "scroll" }, table(
      [[t("Activity")], [t("Date")], [t("Direction")], [t("Followed plan")], [t("Moving time"), true], [t("Speed factor"), true]],
      group.activities.map((a) => el("tr", {},
        el("td", {}, el("a", { href: `#/track/${a.track_id}/overview` }, `#${a.track_id} ${a.name || t("(unnamed)")}`)),
        el("td", {}, a.started_at_utc ? a.started_at_utc.slice(0, 10) : t("undated")),
        el("td", {}, t(DIRECTION[a.direction])),
        el("td", {}, a.route === a.track_id ? "–" : el("a", { href: `#/track/${a.route}/overview` }, `#${a.route}`)),
        el("td", { class: "num" }, hm(a.moving_time_s)),
        el("td", { class: "num" }, a.speed_factor == null ? "–" : "x" + num(a.speed_factor, 2)))))))));
}

// A same-line group is named after its first walk; a plan by its name.
function groupName(group) {
  const first = group.activities[0];
  return t("The line of #{id} {name}", { id: first.track_id, name: first.name || t("(unnamed)") });
}

function planName(id) {
  const plan = state.tracks.find((i) => i.record.id === id)?.record;
  return plan ? trackName(plan) : t("Route #{id}", { id });
}

// --- repeated routes ---------------------------------------------------------------------
function repeated(r) {
  if (!r.repeated_routes.length) {
    return el("p", { class: "muted" }, t("None yet. Link activities to the planned route they followed "
      + "(Followed plan, in a track's header) to see them side by side here. Walks of the same line found "
      + "by their shape are below, linked or not."));
  }
  const byId = new Map(r.activities.map((a) => [a.track_id, a]));
  return el("div", {}, ...r.repeated_routes.map((route) => el("div", {},
    el("p", {}, el("a", { href: `#/track/${route.route}/overview` }, planName(route.route)),
      " · ", activities(route.activities.length)),
    el("div", { class: "scroll" }, table(
      [[t("Activity")], [t("Date")], [t("Moving time"), true], [t("Speed factor"), true], [t("Notes")]],
      route.activities.map((a) => el("tr", {},
        el("td", {}, el("a", { href: `#/track/${a.track_id}/overview` }, `#${a.track_id} ${a.name || t("(unnamed)")}`)),
        el("td", {}, a.started_at_utc ? a.started_at_utc.slice(0, 10) : t("undated")),
        el("td", { class: "num" }, hm(a.moving_time_s)),
        el("td", { class: "num" }, a.speed_factor == null ? "–" : "x" + num(a.speed_factor, 2)),
        el("td", { class: "muted" }, contextText(byId.get(a.track_id) || {}) || "–"))))))));
}
