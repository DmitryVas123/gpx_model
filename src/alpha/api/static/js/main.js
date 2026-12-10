// The page (Phase 11.1): header controls and the router. Addresses:
//   #/tracks                  the list (opens the newest track)
//   #/track/ID/TAB            a track; TAB = overview|map|paths|elevation|scenarios
//   #/compare[/A/B]           B against A
//   #/progress, #/speeds, #/check (what to check in the data, Phase 13.5)
//   #/plans[/1,2,3]           routes side by side (Phase 14.3)
//   #/sheet/ID                printable sheet: a plan (Phase 14.4) or an activity (17.5)
//   #/trips[/ID]              trips of several days (Phase 17.4)
//   #/trip-sheet/ID           printable trip sheet

import { api, loadDemInfo, loadPreviews, loadTracks, state } from "./api.js";
import { $, el } from "./dom.js";
import { renderCompare } from "./compare.js";
import { invalidateDetail, renderDetail } from "./detail.js";
import { LANGUAGE_NAMES, currentLanguage, languages, setLanguage, t } from "./i18n.js";
import { icon } from "./icons.js";
import { fillSparklines, focusSearch, neighbour, renderTrackList } from "./tracks.js";
import { renderProgress } from "./progress.js";
import { renderSpeeds } from "./views.js";
import { renderCheck } from "./check.js";
import { renderPlans } from "./plans.js";
import { renderSheet } from "./sheet.js";
import { renderTripSheet, renderTrips } from "./trips.js";

const VIEWS = ["tracks", "compare", "progress", "speeds", "check", "plans", "sheet", "trips", "tripsheet"];

function parse() {
  const [head, ...rest] = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const num = (s) => (/^\d+$/.test(s || "") ? Number(s) : null);
  if (head === "track") return { view: "tracks", id: num(rest[0]), tab: rest[1] || "overview" };
  if (head === "compare") return { view: "compare", a: num(rest[0]), b: num(rest[1]) };
  if (head === "sheet") return { view: "sheet", id: num(rest[0]) };
  if (head === "trips") return { view: "trips", id: num(rest[0]) };
  if (head === "trip-sheet") return { view: "tripsheet", id: num(rest[0]) };
  if (head === "plans") return { view: "plans", ids: (rest[0] || "").split(",").map(num).filter((x) => x != null) };
  return { view: VIEWS.includes(head) ? head : "tracks", id: null, tab: "overview" };
}

function newestTrack() {
  const dated = [...state.tracks].sort((a, b) =>
    (b.record.started_at_utc || "").localeCompare(a.record.started_at_utc || "") || b.record.id - a.record.id);
  return dated[0]?.record.id ?? null;
}

async function render() {
  const route = parse();
  if (route.view === "tracks" && route.id == null && state.tracks.length) {
    location.replace(`#/track/${newestTrack()}/overview`); // fires hashchange
    return;
  }
  for (const view of VIEWS) $(`view-${view}`).hidden = view !== route.view;
  for (const link of document.querySelectorAll("nav.views a")) {
    link.classList.toggle("active", link.dataset.view === (route.view === "plans" ? "compare" : route.view === "sheet" ? "tracks" : route.view === "tripsheet" ? "trips" : route.view));
  }
  $("main").classList.toggle("fill", route.view === "tracks");
  if (route.view === "tracks") {
    // No track to show (an empty profile): the list is all there is.
    $("view-tracks").classList.toggle("list-open", route.id == null);
    $("list-toggle").setAttribute("aria-expanded", String(route.id == null));
    renderTrackList($("track-list"), route.id, route.tab, (edited) => {
      if (edited === route.id) { invalidateDetail(); renderDetail($("detail"), route.id, route.tab, render); }
    });
    await renderDetail($("detail"), route.id, route.tab, render);
  } else if (route.view === "compare") {
    renderCompare($("view-compare"), route.a, route.b);
  } else if (route.view === "progress") {
    renderProgress($("view-progress"));
  } else if (route.view === "check") {
    renderCheck($("view-check"));
  } else if (route.view === "sheet") {
    renderSheet($("view-sheet"), route.id);
  } else if (route.view === "trips") {
    renderTrips($("view-trips"), route.id);
  } else if (route.view === "tripsheet") {
    renderTripSheet($("view-tripsheet"), route.id);
  } else if (route.view === "plans") {
    renderPlans($("view-plans"), route.ids);
  } else {
    renderSpeeds($("view-speeds"));
  }
}

// notice: a result to read (import summary), with a close button. text may be
// a string or a list of strings and nodes (links to the new tracks).
let openDuplicates = []; // shown until the notice is closed (UX review 2, F7)
function status(text, warn = false, notice = false) {
  const bar = $("status");
  const parts = Array.isArray(text) ? text : [text];
  bar.replaceChildren(el("span", {}, ...parts));
  if (notice && parts.length) {
    const close = el("button", { type: "button", class: "icon-button", title: t("Close"), "aria-label": t("Close") }, "×");
    close.addEventListener("click", () => { bar.hidden = true; openDuplicates = []; });
    bar.append(close);
  }
  bar.classList.toggle("warn", warn);
  bar.classList.toggle("notice", notice);
  bar.hidden = !parts.some((p) => p !== "");
}

// --- header: elevation series, profile, import ----------------------------------------
function fillElevation() {
  const select = $("elevation");
  select.replaceChildren(el("option", { value: "recorded" }, t("recorded (from the file)")),
    ...state.demInfo.datasets.map((ds) => el("option", { value: `dem:${ds.id}` }, `DEM: ${ds.name}`)));
  select.value = [...select.options].some((o) => o.value === state.elevation) ? state.elevation : "recorded";
  state.elevation = select.value;
}

async function loadProfiles() {
  const info = await api("/profiles");
  const select = $("profile-select");
  select.replaceChildren(...info.profiles.map((p) =>
    el("option", { value: p.name }, p.name + (p.synthetic_data ? t(" (synthetic)") : ""))));
  select.value = info.active;
  const active = info.profiles.find((p) => p.active);
  $("synthetic-banner").hidden = !(active && active.synthetic_data);
}

// The list's small profiles: fetched after the tracks, drawn when they arrive.
const refreshPreviews = () => loadPreviews().then(fillSparklines);

$("elevation").addEventListener("change", (event) => {
  state.elevation = event.target.value;
  invalidateDetail();
  render();
  refreshPreviews();
});

$("profile-select").addEventListener("change", async (event) => {
  status("");
  try {
    await api("/profile", { method: "PUT", body: JSON.stringify({ name: event.target.value }),
      headers: { "Content-Type": "application/json" } });
  } catch (e) { status(String(e.message || e), true); }
  invalidateDetail();
  await loadProfiles().catch(() => {});
  await loadTracks().catch((e) => status(String(e.message || e), true));
  if (location.hash === "#/tracks") render(); else location.hash = "#/tracks";
  refreshPreviews();
});

// Import (button or drag and drop): one file after the other, with a count,
// then a summary; failures are listed by name.
async function importFiles(files) {
  // GPX and FIT (Phase 16.4); the server tells them apart by their content.
  const gpx = [...files].filter((f) => /\.(gpx|fit)$/i.test(f.name));
  const archives = [...files].filter((f) => /\.zip$/i.test(f.name));
  const skipped = files.length - gpx.length - archives.length;
  // Data exports can be gigabytes (photos): they are read in place by the CLI.
  const archiveNote = archives.map((f) => " " + t("{name} is an archive: import it in a terminal with "
    + "alpha import \"{name}\" (Strava and Garmin exports are read in place).", { name: f.name })).join("");
  if (!gpx.length) {
    status((archives.length ? "" : t("No GPX or FIT files among the dropped files.")) + archiveNote, true, archives.length > 0);
    return;
  }
  let imported = 0, known = 0, firstNew = null;
  const failed = [], added = [], duplicates = [];
  for (const [n, file] of gpx.entries()) {
    status(t("Importing {n} of {all}: {name}", { n: n + 1, all: gpx.length, name: file.name }));
    try {
      const r = await api(`/files?filename=${encodeURIComponent(file.name)}`, {
        method: "POST", body: file,
        headers: { "Content-Type": /\.fit$/i.test(file.name) ? "application/octet-stream" : "application/gpx+xml" },
      });
      if (r.created) imported += 1; else known += 1;
      if (r.created) added.push(...r.tracks);
      duplicates.push(...(r.likely_duplicates || []));
      if (r.created && firstNew == null && r.tracks.length) firstNew = r.tracks[0].id;
    } catch (e) { failed.push(`${file.name} (${e.message})`); }
  }
  openDuplicates.push(...duplicates);
  const link = (id, text) => el("a", { href: `#/track/${id}/overview` }, text);
  const parts = [t("Imported {imported}, already there {known}, failed {failed}.",
    { imported, known, failed: failed.length })];
  if (added.length) {
    parts.push(" " + t("New:") + " ");
    added.slice(0, 5).forEach((x, n) => parts.push(n ? ", " : "", link(x.id, `#${x.id} ${x.name || t("(unnamed)")}`)));
    parts.push(added.length > 5 ? ", …." : ".");
  }
  for (const d of openDuplicates) {
    parts.push(" ", link(d.track_id, `#${d.track_id}`), " " + t("looks like a duplicate of #{of} (same start and length): "
      + "keep both, or delete one (Delete… in its header).", { of: d.of_track_id }));
  }
  if (skipped) parts.push(" " + t("{n} files were not GPX or FIT.", { n: skipped }));
  if (archiveNote) parts.push(archiveNote);
  if (failed.length) parts.push(" " + failed.join(" · "));
  status(parts, failed.length > 0 || openDuplicates.length > 0, true);
  await loadTracks();
  if (firstNew != null) location.hash = `#/track/${firstNew}/overview`; else render();
  refreshPreviews();
}

$("files").addEventListener("change", async (event) => {
  const files = [...event.target.files];
  event.target.value = "";
  await importFiles(files);
});

// Drag and drop anywhere on the page.
const dropzone = el("div", { class: "dropzone", hidden: true }, el("span", {}, t("Drop GPX or FIT files to import")));
document.body.append(dropzone);
let dragDepth = 0;
const hasFiles = (event) => [...(event.dataTransfer?.types || [])].includes("Files");
window.addEventListener("dragenter", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth += 1;
  dropzone.hidden = false;
});
window.addEventListener("dragover", (event) => { if (hasFiles(event)) event.preventDefault(); });
window.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dropzone.hidden = true;
});
window.addEventListener("drop", (event) => {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth = 0;
  dropzone.hidden = true;
  importFiles(event.dataTransfer.files);
});

// Keyboard: ↑ / ↓ move through the track list, / jumps to the search.
window.addEventListener("keydown", (event) => {
  const target = event.target;
  const typing = target instanceof HTMLElement
    && (target.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName));
  if (typing || event.altKey || event.ctrlKey || event.metaKey) return;
  const route = parse();
  if (route.view !== "tracks") return;
  if (event.key === "/") { event.preventDefault(); focusSearch(); return; }
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  const next = neighbour(route.id, event.key === "ArrowDown" ? 1 : -1);
  if (next == null || next === route.id) return;
  event.preventDefault();
  location.hash = `#/track/${next}/${route.tab}`;
});

// Language: the page is rebuilt in the new language (a reload keeps the address).
const languageSelect = $("language");
languageSelect.replaceChildren(...languages().map((code) => el("option", { value: code }, LANGUAGE_NAMES[code])));
languageSelect.value = currentLanguage();
languageSelect.addEventListener("change", () => { setLanguage(languageSelect.value); location.reload(); });

// Light / dark: auto (the system's choice), light, or dark; kept in the browser.
const THEMES = ["auto", "light", "dark"];
const THEME_LABELS = { auto: "Colours: automatic", light: "Colours: light", dark: "Colours: dark" };
const THEME_ICONS = { auto: "auto", light: "sun", dark: "moon" };
let theme = "auto";
try { theme = THEMES.includes(localStorage.getItem("alpha.theme")) ? localStorage.getItem("alpha.theme") : "auto"; }
catch { /* storage blocked: automatic */ }
const themeButton = $("theme");
function applyTheme() {
  if (theme === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.dataset.theme = theme;
  themeButton.replaceChildren(icon(THEME_ICONS[theme], 18));
  themeButton.setAttribute("title", t(THEME_LABELS[theme]));
  themeButton.setAttribute("aria-label", t(THEME_LABELS[theme]));
}
applyTheme();
themeButton.addEventListener("click", () => {
  theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  try { localStorage.setItem("alpha.theme", theme); } catch { /* not kept */ }
  applyTheme();
  render(); // the map and charts read the colours when drawn
});

// Static texts of index.html marked data-i18n, and their screen-reader labels.
for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.textContent.trim());
for (const node of document.querySelectorAll("[data-i18n-label]")) {
  node.setAttribute("aria-label", t(node.getAttribute("aria-label")));
}

// Phase 16.1: on a phone (narrow screen) the selected track's details come
// first and the list opens as a drawer; picking a track closes it.
const listToggle = $("list-toggle");
function setListOpen(open) {
  $("view-tracks").classList.toggle("list-open", open);
  listToggle.setAttribute("aria-expanded", String(open));
  if (open) $("track-list").querySelector("input")?.focus();
}
listToggle.addEventListener("click", () => setListOpen(!$("view-tracks").classList.contains("list-open")));
$("track-list").addEventListener("click", (e) => { if (e.target.closest("a[href^='#/track/']")) setListOpen(false); });
// Icons (after the texts: translating replaces an element's content).
for (const link of document.querySelectorAll("nav.views a")) link.prepend(icon(link.dataset.view));
document.querySelector(".import-button").prepend(icon("import"));
const about = document.querySelector(".about summary");
about.append(icon("info", 18));
about.setAttribute("aria-label", t("About ALPHA"));
about.setAttribute("title", t("About ALPHA"));

window.addEventListener("hashchange", () => { render(); });

// A one-line introduction until it is dismissed (kept in this browser only).
const intro = $("intro");
try { intro.hidden = localStorage.getItem("alpha.introSeen") === "1"; } catch { intro.hidden = false; }
$("intro-close").addEventListener("click", () => {
  intro.hidden = true;
  try { localStorage.setItem("alpha.introSeen", "1"); } catch { /* shown again next time */ }
});

(async () => {
  await Promise.all([loadDemInfo().then(fillElevation), loadProfiles().catch(() => {}),
    // Without OSM data the page does not ask for path types (no errors to log).
    api("/health").then((h) => { state.osmData = h.osm_data; }).catch(() => {})]);
  try { await loadTracks(); } catch (e) { status(String(e.message || e), true); }
  render();
  refreshPreviews();
})();
