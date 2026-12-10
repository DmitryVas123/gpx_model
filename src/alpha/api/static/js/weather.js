// Weather of a past activity (Phase 12.3, ADR-029). Reading is offline; a
// lookup contacts the Open-Meteo archive only after the user confirmed what is
// sent (a location on a 0.1° grid and the dates, never the track).

import { api } from "./api.js";
import { button, el, metric, num, showError, svgEl } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

const deg = (v) => (v == null ? t("unknown") : `${num(v, 1)} °C`);
const mm = (v) => (v == null ? t("unknown") : `${num(v, 1)} mm`);
const cm = (v) => (v == null ? t("unknown") : `${num(v, 1)} cm`);
const ms = (v) => (v == null ? t("unknown") : `${num(v, 1)} m/s`);

export function weatherBlock(record) {
  const box = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const section = el("div", {},
    el("h3", {}, t("Weather (archive)") + " ", el("span", { class: "tag" }, t("estimated"))), box);
  load(record.id, box);
  return section;
}

async function load(id, box) {
  let w;
  try { w = await api(`/tracks/${id}/weather`); } catch (e) {
    if (e.code === "WEATHER_NOT_POSSIBLE") { box.replaceChildren(el("p", { class: "muted" }, t("Needs recorded times."))); return; }
    showError(box, e); return;
  }
  box.replaceChildren(...(w.stored ? stored(id, w, box) : notStored(id, w, box)));
}

function dates(q) {
  return q.first_date === q.last_date ? q.first_date : `${q.first_date} – ${q.last_date}`;
}

async function lookUp(id, w, box, refresh) {
  const ok = confirm(t("Look up the weather of this activity in the Open-Meteo archive?") + "\n\n"
    + t("Sent to {host}: a location snapped to a {grid}° grid (about 11 km) and the date(s) {dates}; never the track. "
      + "Open-Meteo keeps server logs, which can contain that location, for 90 days. "
      + "It shows what the weather was during the hike, as context for your notes. Cancel: nothing is sent.",
    { host: w.request.host, grid: num(w.request.grid_deg, 1), dates: dates(w.request) }));
  if (!ok) return;
  box.append(el("p", { class: "muted" }, t("Looking up…")));
  try {
    await api(`/tracks/${id}/weather${refresh ? "?refresh=true" : ""}`, { method: "POST" });
    await load(id, box);
  } catch (e) { box.append(el("p", { class: "error" }, String(e.message || e))); }
}

function notStored(id, w, box) {
  return [
    el("p", { class: "muted" }, t("Not looked up yet. ALPHA can ask a weather archive what the weather was "
      + "around this activity: modelled values for a grid cell of about 11 km, not a measurement on the trail.")),
    el("div", { class: "row" }, button(t("Look up weather…"), () => lookUp(id, w, box, false), {}, "cloud")),
  ];
}

function stored(id, w, box) {
  return [...facts(w), el("div", { class: "row" }, button(t("Look up again…"), () => lookUp(id, w, box, true), {}, "reword"))];
}

// For the activity sheet (17.5): the stored weather, or nothing. Reading is
// offline; the sheet never looks anything up.
export async function storedWeather(id) {
  let w;
  try { w = await api(`/tracks/${id}/weather`); } catch { return null; }
  if (!w.stored) return null;
  return el("div", {}, el("h3", {}, t("Weather (archive)") + " ", el("span", { class: "tag" }, t("estimated"))), ...facts(w));
}

function facts(w) {
  const s = w.summary;
  const wet = s.wet_hours == null ? "" : " " + t("({n} h with ≥ 0.1 mm)", { n: s.wet_hours });
  const parts = [
    el("div", { class: "metrics" },
      metric(t("Temperature"), `${deg(s.temperature_min_c)} – ${deg(s.temperature_max_c)}`, s.temperature_min_c == null),
      metric(t("Precipitation"), mm(s.precipitation_mm) + wet, s.precipitation_mm == null),
      metric(t("Snowfall"), cm(s.snowfall_cm), s.snowfall_cm == null),
      metric(t("Wind"), t("{wind}, gusts {gusts}", { wind: ms(s.wind_max_m_s), gusts: ms(s.gusts_max_m_s) }),
        s.wind_max_m_s == null)),
  ];
  const chart = hourlyChart(w.hourly, s);
  if (chart) parts.push(chart);
  const src = w.source;
  parts.push(
    el("p", { class: "muted" }, t("During the activity (UTC {from}–{to}; {n} hourly values); grid cell elevation {ele}.", {
      n: s.hours, from: (s.start_utc || "").slice(11, 16), to: (s.end_utc || "").slice(11, 16),
      ele: src.cell_elevation_m == null ? t("unknown") : `${src.cell_elevation_m} m` })),
    el("ul", { class: "notes" }, ...w.notes.map((n) => el("li", {}, noteText(n)))),
    // One attribution with its links, as the licence asks (ADR-029).
    el("p", { class: "muted" }, t("Weather data:"), " ",
      el("a", { href: src.url, target: "_blank", rel: "noopener noreferrer" }, "Open-Meteo.com"), " (",
      el("a", { href: src.licence_url, target: "_blank", rel: "noopener noreferrer" }, "CC BY 4.0"), "), ",
      t("from the Copernicus Climate Change Service (ERA5, ERA5-Land) and ECMWF IFS; summarised by ALPHA; looked up {date}.",
        { date: (src.retrieved_at_utc || "").slice(0, 10) })));
  return parts;
}

// Temperature as a line, precipitation as bars, the activity shaded.
function hourlyChart(hours, s) {
  const temps = hours.filter((h) => h.temperature_c != null);
  if (hours.length < 2 || !temps.length) return null;
  const W = 1000, H = 150, L = 46, R = 46, T = 12, B = 24;
  const times = hours.map((h) => Date.parse(h.time_utc));
  const t0 = times[0], t1 = times[times.length - 1];
  const x = (ms) => L + ((ms - t0) / (t1 - t0)) * (W - L - R);
  let lo = Math.min(...temps.map((h) => h.temperature_c)), hi = Math.max(...temps.map((h) => h.temperature_c));
  if (hi - lo < 4) { const mid = (hi + lo) / 2; lo = mid - 2; hi = mid + 2; }
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const rainMax = Math.max(1, ...hours.map((h) => h.precipitation_mm || 0));
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("Hourly temperature and precipitation") });
  const a = Date.parse(s.start_utc), b = Date.parse(s.end_utc);
  svg.append(svgEl("rect", { x: x(a), y: T, width: Math.max(2, x(b) - x(a)), height: H - T - B, fill: "var(--area)" }));
  const slot = (W - L - R) / Math.max(1, hours.length - 1);
  hours.forEach((h, i) => {
    if (!h.precipitation_mm) return;
    const bh = (h.precipitation_mm / rainMax) * (H - T - B) * 0.6;
    const bar = svgEl("rect", { x: x(times[i]) - slot * 0.6, y: H - B - bh, width: slot * 0.5, height: bh, fill: "var(--s-unknown)" });
    const title = svgEl("title"); title.textContent = `${h.time_utc.slice(11, 16)} UTC: ${mm(h.precipitation_mm)}`;
    bar.append(title); svg.append(bar);
  });
  const d = hours.map((h, i) => (h.temperature_c == null ? null : `${x(times[i]).toFixed(1)},${y(h.temperature_c).toFixed(1)}`))
    .filter(Boolean).join(" L");
  svg.append(svgEl("path", { d: `M${d}`, fill: "none", stroke: "var(--e-hard)", "stroke-width": "2" }));
  for (const [v, anchor] of [[hi, T + 10], [lo, H - B]]) {
    const label = svgEl("text", { x: L - 6, y: anchor, "text-anchor": "end" }); label.textContent = deg(v); svg.append(label);
  }
  const every = Math.max(1, Math.ceil(hours.length / 8));
  hours.forEach((h, i) => {
    if (i % every) return;
    const label = svgEl("text", { x: x(times[i]), y: H - 6, "text-anchor": "middle" });
    label.textContent = h.time_utc.slice(11, 16); svg.append(label);
  });
  const rain = svgEl("text", { x: W - R + 6, y: H - B, "text-anchor": "start" }); rain.textContent = mm(rainMax); svg.append(rain);
  return el("div", {}, svg, el("div", { class: "legend" },
    el("span", {}, el("span", { class: "swatch", style: "background: var(--e-hard)" }), t("temperature")),
    el("span", {}, el("span", { class: "swatch", style: "background: var(--s-unknown)" }), t("precipitation per hour")),
    el("span", {}, el("span", { class: "swatch", style: "background: var(--area)" }), t("the activity")),
    el("span", {}, t("times in UTC"))));
}
