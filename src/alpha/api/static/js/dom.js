// Building blocks for the page. Every value from the server is inserted as
// text (textContent): track names come from GPX files and are untrusted.

import { currentLanguage, t } from "./i18n.js";
import { icon } from "./icons.js";

export const $ = (id) => document.getElementById(id);

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v; else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

export function svgEl(tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}

export function button(text, onClick, attrs = {}, iconName = null) {
  const b = el("button", { type: "button", ...attrs }, iconName ? icon(iconName) : null, text);
  b.addEventListener("click", onClick);
  return b;
}

// A terminal command to copy (downloads stay opt-in, so the page names them).
export function command(text) {
  const copy = el("button", { type: "button", class: "copy", title: t("Copy") }, t("Copy"));
  copy.addEventListener("click", () => {
    navigator.clipboard?.writeText(text).then(() => { copy.textContent = "✓"; }, () => {});
  });
  return el("span", { class: "cmd" }, el("code", {}, text), copy);
}

export function showError(container, error) {
  container.replaceChildren(el("p", { class: "error" }, String(error?.message || error)));
}

export const loading = () => el("p", { class: "muted" }, t("Loading…"));

// --- numbers -------------------------------------------------------------------------
// Decimal comma in German; never thousands separators (they read as decimals).
export function num(v, digits, minDigits = digits) {
  return new Intl.NumberFormat(currentLanguage() === "de" ? "de-DE" : "en-GB", {
    minimumFractionDigits: minDigits, maximumFractionDigits: digits, useGrouping: false,
  }).format(v).replace(/^-/, "−"); // the minus sign, as everywhere else on the page
}
// "1 activity" / "3 activities", "1 route" / "3 routes" (both languages).
export const activities = (n) => (n === 1 ? t("1 activity") : t("{n} activities", { n }));
export const routes = (n) => (n === 1 ? t("1 route") : t("{n} routes", { n }));
// Units never wrap away from their numbers (non-breaking spaces).
export const km = (m) => (m == null ? t("unknown") : num((m / 1000), 2) + " km");
export const metres = (m) => (m == null ? t("unknown") : num(Math.round(m), 0) + " m");
export function hm(s) {
  if (s == null) return t("unknown");
  const min = Math.round(s / 60);
  return Math.floor(min / 60) + ":" + String(min % 60).padStart(2, "0") + " h"; // "h" never alone on a line
}
// Seconds after midnight of the start day -> "HH:MM" ("+1 d" on the next day).
export function clock(s) {
  if (s == null) return t("unknown");
  const min = Math.round(s / 60), days = Math.floor(min / 1440), m = min % 1440;
  const text = String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  return days ? `${text} ${t("+{n} d", { n: days })}` : text;
}
export const signed = (v, fmt) => (v == null ? "–" : (v >= 0 ? "+" : "−") + fmt(Math.abs(v)));
export const pct = (m, total) => (total > 0 ? `${Math.round((100 * m) / total)} %` : "–");
export const trackName = (r) => `#${r.id} ${r.name || t("(unnamed)")}`;

export function metric(label, value, unknown = false) {
  return el("div", { class: "metric" }, el("div", { class: "label" }, label),
    el("div", { class: "value" + (unknown ? " unknown" : "") }, value));
}

export function table(headers, rows) {
  const head = el("tr", {}, ...headers.map(([text, num]) => el("th", num ? { class: "num", scope: "col" } : { scope: "col" }, text)));
  return el("table", {}, head, ...rows);
}

// DEM-derived values are always shown with the dataset's attribution.
export function seriesNote(series) {
  if (!series || series.source !== "dem") {
    return el("p", { class: "muted" }, t("Elevation: recorded (from the file)."));
  }
  return el("p", { class: "muted" }, t(
    "Elevation: DEM {name} ({resolution} m {surface} model, {datum}), sampled every {spacing} m. ",
    { name: series.dataset_name, resolution: series.resolution_m, surface: series.surface,
      datum: series.vertical_datum, spacing: series.sample_spacing_m },
  ) + series.attribution);
}
