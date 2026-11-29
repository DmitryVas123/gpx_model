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

export function showError(container, error) {
  container.replaceChildren(el("p", { class: "error" }, String(error?.message || error)));
}

export const loading = () => el("p", { class: "muted" }, t("Loading…"));

// --- numbers -------------------------------------------------------------------------
// Decimal comma in German; never thousands separators (they read as decimals).
export function num(v, digits, minDigits = digits) {
  return new Intl.NumberFormat(currentLanguage() === "de" ? "de-DE" : "en-GB", {
    minimumFractionDigits: minDigits, maximumFractionDigits: digits, useGrouping: false,
  }).format(v);
}
export const km = (m) => (m == null ? t("unknown") : num((m / 1000), 2) + " km");
export const metres = (m) => (m == null ? t("unknown") : Math.round(m) + " m");
export function hm(s) {
  if (s == null) return t("unknown");
  const min = Math.round(s / 60);
  return Math.floor(min / 60) + ":" + String(min % 60).padStart(2, "0") + " h";
}
export const signed = (v, fmt) => (v == null ? "–" : (v >= 0 ? "+" : "−") + fmt(Math.abs(v)));
export const pct = (m, total) => (total > 0 ? `${Math.round((100 * m) / total)} %` : "–");
export const trackName = (r) => `#${r.id} ${r.name || t("(unnamed)")}`;

export function metric(label, value, unknown = false) {
  return el("div", { class: "metric" }, el("div", { class: "label" }, label),
    el("div", { class: "value" + (unknown ? " unknown" : "") }, value));
}

export function table(headers, rows) {
  const head = el("tr", {}, ...headers.map(([text, num]) => el("th", num ? { class: "num" } : {}, text)));
  return el("table", {}, head, ...rows);
}

// DEM-derived values are always shown with the dataset's attribution.
export function seriesNote(series) {
  if (!series || series.source !== "dem") {
    return el("p", { class: "muted" }, t("Elevation: recorded (from the GPX file)."));
  }
  return el("p", { class: "muted" }, t(
    "Elevation: DEM {name} ({resolution} m {surface} model, {datum}), sampled every {spacing} m. ",
    { name: series.dataset_name, resolution: series.resolution_m, surface: series.surface,
      datum: series.vertical_datum, spacing: series.sample_spacing_m },
  ) + series.attribution);
}
