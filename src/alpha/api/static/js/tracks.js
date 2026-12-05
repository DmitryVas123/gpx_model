// The track list beside the details: search, filter by kind, one link per
// track (so every track has an address, and keyboard and back work).
// "Edit" shows kind and effort on every row, saved as soon as they change
// (Phase 11.5).

import { loadTracks, patchTrack, state } from "./api.js";
import { button, el, hm, km, metres, svgEl } from "./dom.js";
import { conditionLabel, contextPicker, equipmentLabel, seasonLabel } from "./context.js";
import { t } from "./i18n.js";

const filters = { text: "", kind: "", editing: false }; // kept while the page is open
let shownIds = []; // the visible order, for keyboard navigation

// The track before or after `id` in the visible list (step -1 or +1).
export function neighbour(id, step) {
  if (!shownIds.length) return null;
  const at = shownIds.indexOf(id);
  if (at < 0) return shownIds[0];
  return shownIds[Math.min(shownIds.length - 1, Math.max(0, at + step))];
}

export function focusSearch() {
  document.getElementById("track-search")?.focus();
}

// onChanged(): after an edit (the details may show the edited track).
export function renderTrackList(aside, selectedId, tab, onChanged) {
  const search = el("input", { type: "search", id: "track-search", placeholder: t("Search name or #id"),
    "aria-label": t("Search tracks"), value: filters.text, title: t("Shortcut: /") });
  const kind = el("select", { "aria-label": t("Kind") }, el("option", { value: "" }, t("all kinds")),
    ...["activity", "planned", "unknown"].map((k) => el("option", { value: k }, t(k))));
  kind.value = filters.kind;
  // Icon only (the list is narrow); the name is the tooltip and the label.
  const editLabel = filters.editing ? t("Done") : t("Edit");
  const edit = button("", () => {
    filters.editing = !filters.editing;
    renderTrackList(aside, selectedId, tab, onChanged);
  }, { "aria-pressed": String(filters.editing), "aria-label": editLabel,
    title: `${editLabel}: ${t("Set kind and effort in the list")}` },
  filters.editing ? "check" : "edit");
  const list = el("ul", { class: "track-list" + (filters.editing ? " editing" : "") });
  const foot = el("div", { class: "list-foot" });
  const fill = () => {
    const text = filters.text.trim().toLowerCase();
    const shown = state.tracks.filter((i) => {
      const r = i.record;
      if (filters.kind && r.kind.value !== filters.kind) return false;
      if (!text) return true;
      return `#${r.id} ${r.name || ""} ${r.source_filename}`.toLowerCase().includes(text);
    });
    // Newest first; planned routes (no date) after the dated activities.
    shown.sort((a, b) => (b.record.started_at_utc || "").localeCompare(a.record.started_at_utc || "")
      || b.record.id - a.record.id);
    shownIds = shown.map((i) => i.record.id);
    list.replaceChildren(...shown.map((i) => (filters.editing ? editItem(i, onChanged) : item(i, selectedId, tab))));
    if (!shown.length) {
      list.append(el("li", { class: "list-foot" },
        state.tracks.length ? t("No track matches.") : t("No tracks yet. Import GPX files with the button at the top.")));
    }
    const guessed = state.tracks.some((i) => i.record.kind.inferred_by === "heuristic");
    foot.textContent = t("{shown} of {all} tracks", { shown: shown.length, all: state.tracks.length })
      + (guessed ? t(" · ? = kind guessed from the data") : "")
      + (filters.editing ? "" : t(" · ↑ ↓ to move"));
  };
  search.addEventListener("input", () => { filters.text = search.value; fill(); });
  kind.addEventListener("change", () => { filters.kind = kind.value; fill(); });
  aside.replaceChildren(el("div", { class: "list-tools" }, search, kind, edit), list, foot);
  fill();
  list.querySelector("a.selected")?.scrollIntoView({ block: "nearest" });
}

function summaryLine(r, s) {
  const date = r.started_at_utc ? r.started_at_utc.slice(0, 10) : null;
  const guessed = r.kind.inferred_by === "heuristic" ? "?" : "";
  // Most rows are activities: say the kind only when it is not, or guessed.
  const kind = r.kind.value === "activity" && !guessed ? null : t(r.kind.value) + guessed;
  return [
    date, r.season ? seasonLabel(r.season) : null, kind, r.effort ? t(r.effort) : null,
    [...(r.conditions || []).map(conditionLabel), ...(r.equipment || []).map(equipmentLabel)].join(", ") || null,
    km(s.distance_m.value), s.ascent_m.value == null ? null : "↑ " + metres(s.ascent_m.value),
    s.moving_time_s.value == null ? null : hm(s.moving_time_s.value),
  ].filter(Boolean).join(" · ");
}

// The hike's shape: elevation at evenly spaced distances. At least 300 m of
// height range, so a flat walk looks flat instead of stretched into hills.
const MIN_RANGE_M = 300;

function sparkline(preview) {
  const values = preview?.elevation_m;
  if (!values || values.every((v) => v == null)) return null;
  const known = values.filter((v) => v != null);
  const lo = Math.min(...known), range = Math.max(Math.max(...known) - lo, MIN_RANGE_M);
  const x = (i) => (100 * i) / (values.length - 1);
  const y = (v) => 19 - ((v - lo) / range) * 17;
  const svg = svgEl("svg", { viewBox: "0 0 100 20", preserveAspectRatio: "none", class: "spark", "aria-hidden": "true" });
  // One filled shape per run of known values (unknown elevation leaves a gap).
  let run = [];
  const flush = () => {
    if (run.length > 1) {
      const top = run.map(([i, v]) => `${x(i).toFixed(2)},${y(v).toFixed(2)}`).join(" ");
      svg.append(svgEl("polygon", { points: `${x(run[0][0]).toFixed(2)},20 ${top} ${x(run[run.length - 1][0]).toFixed(2)},20`,
        class: "spark-area" }), svgEl("polyline", { points: top, class: "spark-line" }));
    }
    run = [];
  };
  values.forEach((v, i) => { if (v == null) flush(); else run.push([i, v]); });
  flush();
  return svg;
}

// Fill the placeholders once the previews have arrived.
export function fillSparklines() {
  for (const slot of document.querySelectorAll(".spark-slot")) {
    const line = sparkline(state.previews.get(Number(slot.dataset.track)));
    slot.replaceChildren(...(line ? [line] : []));
  }
}

function item(i, selectedId, tab) {
  const r = i.record;
  const slot = el("div", { class: "spark-slot", "data-track": String(r.id) });
  const line = sparkline(state.previews.get(r.id));
  if (line) slot.append(line);
  return el("li", {}, el("a", {
    href: `#/track/${r.id}/${tab || "overview"}`,
    class: r.id === selectedId ? "selected" : null,
    "aria-current": r.id === selectedId ? "true" : null,
  },
  el("div", { class: "track-name" }, `#${r.id} ${r.name || t("(unnamed)")}`),
  el("div", { class: "track-sub" }, summaryLine(r, i.summary)), slot));
}

// Edit mode: kind and (for activities) effort, saved on change.
function editItem(i, onChanged) {
  const r = i.record;
  const note = el("span", { class: "muted", role: "status" });
  const sub = el("div", { class: "track-sub" }, summaryLine(r, i.summary));
  let row = null;
  const save = async (body, control) => {
    control.disabled = true;
    note.textContent = t("Saving…");
    try {
      await patchTrack(r.id, body);
      await loadTracks();
      const fresh = state.tracks.find((x) => x.record.id === r.id);
      if (fresh && "kind" in body) {
        const next = editItem(fresh, onChanged); // effort appears or goes
        row.replaceWith(next);
        next.querySelector("[role=status]").textContent = t("saved");
      } else {
        if (fresh) sub.textContent = summaryLine(fresh.record, fresh.summary);
        note.textContent = t("saved");
      }
      onChanged(r.id);
    } catch (e) {
      note.textContent = String(e.message || e);
      note.className = "error";
    } finally { control.disabled = false; }
  };
  const kind = el("select", { "aria-label": t("Kind of #{id}", { id: r.id }) },
    ...["planned", "activity", "unknown"].map((k) => el("option", { value: k }, t(k))));
  kind.value = r.kind.value;
  kind.addEventListener("change", () => save({ kind: kind.value }, kind));
  const controls = [kind];
  if (r.kind.value === "activity") {
    const effort = el("select", { "aria-label": t("Effort of #{id}", { id: r.id }) },
      el("option", { value: "" }, t("not stated")),
      ...["easy", "normal", "hard"].map((e) => el("option", { value: e }, t(e))));
    effort.value = r.effort || "";
    effort.addEventListener("change", () => save(effort.value ? { effort: effort.value } : { clear_effort: true }, effort));
    controls.push(effort);
  }
  // Conditions and equipment: saved without redrawing the row (keeps focus).
  const saveContext = async (body) => {
    note.textContent = t("Saving…");
    try {
      await patchTrack(r.id, body);
      await loadTracks();
      const fresh = state.tracks.find((x) => x.record.id === r.id);
      if (fresh) sub.textContent = summaryLine(fresh.record, fresh.summary);
      note.textContent = t("saved");
      onChanged(r.id);
    } catch (e) {
      note.textContent = String(e.message || e);
      note.className = "error";
    }
  };
  row = el("li", {}, el("div", { class: "edit-row" },
    el("div", { class: "track-name" }, `#${r.id} ${r.name || t("(unnamed)")}`),
    sub,
    el("div", { class: "row" }, ...controls, note),
    r.kind.value === "activity" ? contextPicker(r, saveContext, { compact: true }) : null));
  return row;
}
