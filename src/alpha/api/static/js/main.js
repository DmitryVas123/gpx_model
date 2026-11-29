// The page (Phase 11.1): header controls and the router. Addresses:
//   #/tracks                  the list (opens the newest track)
//   #/track/ID/TAB            a track; TAB = overview|map|paths|elevation|scenarios
//   #/compare[/A/B]           B against A
//   #/progress, #/speeds

import { api, loadDemInfo, loadTracks, state } from "./api.js";
import { $, el } from "./dom.js";
import { renderCompare } from "./compare.js";
import { invalidateDetail, renderDetail } from "./detail.js";
import { LANGUAGE_NAMES, currentLanguage, languages, setLanguage, t } from "./i18n.js";
import { renderTrackList } from "./tracks.js";
import { renderProgress } from "./progress.js";
import { renderSpeeds } from "./views.js";

const VIEWS = ["tracks", "compare", "progress", "speeds"];

function parse() {
  const [head, ...rest] = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const num = (s) => (/^\d+$/.test(s || "") ? Number(s) : null);
  if (head === "track") return { view: "tracks", id: num(rest[0]), tab: rest[1] || "overview" };
  if (head === "compare") return { view: "compare", a: num(rest[0]), b: num(rest[1]) };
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
    link.classList.toggle("active", link.dataset.view === route.view);
  }
  $("main").classList.toggle("fill", route.view === "tracks");
  if (route.view === "tracks") {
    renderTrackList($("track-list"), route.id, route.tab);
    await renderDetail($("detail"), route.id, route.tab, render);
  } else if (route.view === "compare") {
    renderCompare($("view-compare"), route.a, route.b);
  } else if (route.view === "progress") {
    renderProgress($("view-progress"));
  } else {
    renderSpeeds($("view-speeds"));
  }
}

function status(text, warn = false) {
  const bar = $("status");
  bar.textContent = text;
  bar.classList.toggle("warn", warn);
  bar.hidden = !text;
}

// --- header: elevation series, profile, import ----------------------------------------
function fillElevation() {
  const select = $("elevation");
  select.replaceChildren(el("option", { value: "recorded" }, t("recorded (GPX)")),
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

$("elevation").addEventListener("change", (event) => {
  state.elevation = event.target.value;
  invalidateDetail();
  render();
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
});

$("files").addEventListener("change", async (event) => {
  const lines = [];
  let firstNew = null;
  status(t("Importing…"));
  for (const file of event.target.files) {
    try {
      const r = await api(`/files?filename=${encodeURIComponent(file.name)}`, {
        method: "POST", body: file, headers: { "Content-Type": "application/gpx+xml" },
      });
      lines.push(`${file.name}: ${r.created ? t("imported") : t("already imported")}`);
      if (r.created && firstNew == null && r.tracks.length) firstNew = r.tracks[0].id;
    } catch (e) { lines.push(`${file.name}: ${e.message}`); }
  }
  event.target.value = "";
  status(lines.join(" · "));
  await loadTracks();
  if (firstNew != null) location.hash = `#/track/${firstNew}/overview`; else render();
});

// Language: the page is rebuilt in the new language (a reload keeps the address).
const languageSelect = $("language");
languageSelect.replaceChildren(...languages().map((code) => el("option", { value: code }, LANGUAGE_NAMES[code])));
languageSelect.value = currentLanguage();
languageSelect.addEventListener("change", () => { setLanguage(languageSelect.value); location.reload(); });

// Static texts of index.html marked data-i18n.
for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.textContent.trim());

window.addEventListener("hashchange", () => { render(); });

(async () => {
  await Promise.all([loadDemInfo().then(fillElevation), loadProfiles().catch(() => {})]);
  try { await loadTracks(); } catch (e) { status(String(e.message || e), true); }
  render();
})();
