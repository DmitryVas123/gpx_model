// The track list beside the details: search, filter by kind, one link per
// track (so every track has an address, and keyboard and back work).
// "Edit" shows kind and effort on every row, saved as soon as they change
// (Phase 11.5).

import { loadTracks, patchTrack, state } from "./api.js";
import { button, el, hm, km, metres, svgEl } from "./dom.js";
import { CONDITIONS, EQUIPMENT, conditionLabel, contextPicker, equipmentLabel, seasonLabel } from "./context.js";
import { t } from "./i18n.js";

// Kept while the page is open. kind: "" | a kind | "unnoted" (activities
// without effort, or without any condition or equipment; Phase 13.4).
const filters = { text: "", kind: "", editing: false, selected: new Set() };

const unnoted = (r) => r.kind.value === "activity"
  && (!r.effort || !((r.conditions || []).length || (r.equipment || []).length));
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
  const search = el("input", { type: "search", id: "track-search", placeholder: t("Name or #ID"),
    "aria-label": t("Search tracks"), value: filters.text, title: t("Shortcut: /") });
  const kind = el("select", { "aria-label": t("Kind") }, el("option", { value: "" }, t("all kinds")),
    ...["activity", "planned", "unknown"].map((k) => el("option", { value: k }, t(k))),
    el("option", { value: "unnoted", title: t("Activities without effort, or without any condition or equipment") },
      t("not noted yet")));
  kind.value = filters.kind;
  // Icon only (the list is narrow); the name is the tooltip and the label.
  const editLabel = filters.editing ? t("Done") : t("Edit");
  const edit = button(filters.editing ? t("Done") : t("Edit"), () => {
    filters.editing = !filters.editing;
    renderTrackList(aside, selectedId, tab, onChanged);
  }, { "aria-pressed": String(filters.editing), "aria-label": editLabel,
    title: t("Kind, effort, and notes in the list; several at once") },
  filters.editing ? "check" : "edit");
  const list = el("ul", { class: "track-list" + (filters.editing ? " editing" : "") });
  const foot = el("div", { class: "list-foot" });
  const fill = () => {
    const text = filters.text.trim().toLowerCase();
    const shown = state.tracks.filter((i) => {
      const r = i.record;
      if (filters.kind === "unnoted" ? !unnoted(r) : filters.kind && r.kind.value !== filters.kind) return false;
      if (!text) return true;
      return `#${r.id} ${r.name || ""} ${r.source_filename}`.toLowerCase().includes(text);
    });
    // Newest first; planned routes (no date) after the dated activities.
    shown.sort((a, b) => (b.record.started_at_utc || "").localeCompare(a.record.started_at_utc || "")
      || b.record.id - a.record.id);
    shownIds = shown.map((i) => i.record.id);
    list.replaceChildren(...shown.map((i) => (filters.editing ? editItem(i, onChanged, bar.update) : item(i, selectedId, tab))));
    bar.shown = shownIds;
    bar.update();
    if (!shown.length) {
      list.append(el("li", { class: "list-foot" },
        state.tracks.length ? t("No track matches.") : t("No tracks yet. Import GPX or FIT files with the button at the top.")));
    }
    const guessed = state.tracks.some((i) => i.record.kind.inferred_by === "heuristic");
    foot.replaceChildren(t("{shown} of {all} tracks", { shown: shown.length, all: state.tracks.length })
      + (guessed ? t(" · ? = kind guessed from the data") : "")
      + (filters.editing ? "" : t(" · ↑ ↓ to move")) + " · ", el("a", { href: "#/check" }, t("Check data")));
  };
  search.addEventListener("input", () => { filters.text = search.value; fill(); });
  kind.addEventListener("change", () => { filters.kind = kind.value; fill(); });
  if (!filters.editing) filters.selected.clear();
  const bar = bulkBar(() => renderTrackList(aside, selectedId, tab, onChanged), onChanged);
  aside.replaceChildren(...[el("div", { class: "list-tools" }, search, kind, edit),
    filters.editing ? bar.element : null, list, foot].filter(Boolean));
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

// Edit mode, several at once (Phase 13.4): tick rows, choose an effort and the
// notes to add, apply. Notes are added to what each activity has; the effort
// replaces it. Every activity is saved through the same PATCH as one by one.
function bulkBar(rerender, onChanged) {
  const added = { conditions: new Set(), equipment: new Set() };
  const count = el("strong", {});
  const effort = el("select", { "aria-label": t("Effort for the selected") },
    el("option", { value: "keep" }, t("effort: keep")),
    ...["easy", "normal", "hard"].map((e) => el("option", { value: e }, t(e))),
    el("option", { value: "clear" }, t("not stated")));
  const chips = (field, options, label) => el("div", { class: "chip-row" },
    el("span", { class: "chip-title" }, t(label)),
    ...options.map(([value, text]) => {
      const chip = el("button", { type: "button", class: "chip", "aria-pressed": "false" }, t(text));
      chip.addEventListener("click", () => {
        const on = !added[field].has(value);
        if (on) added[field].add(value); else added[field].delete(value);
        chip.setAttribute("aria-pressed", String(on));
      });
      return chip;
    }));
  const note = el("span", { class: "muted", role: "status" });
  const apply = button(t("Apply"), async () => {
    const chosen = state.tracks.filter((i) => filters.selected.has(i.record.id));
    const activities = chosen.filter((i) => i.record.kind.value === "activity");
    if (!activities.length) { note.textContent = t("Select activities first."); return; }
    if (effort.value === "keep" && !added.conditions.size && !added.equipment.size) {
      note.textContent = t("Choose an effort or notes to add."); return;
    }
    apply.disabled = true;
    let done = 0;
    for (const { record: r } of activities) {
      const body = {};
      if (effort.value === "clear") body.clear_effort = true;
      else if (effort.value !== "keep") body.effort = effort.value;
      if (added.conditions.size) body.conditions = [...new Set([...(r.conditions || []), ...added.conditions])];
      if (added.equipment.size) body.equipment = [...new Set([...(r.equipment || []), ...added.equipment])];
      note.textContent = t("Saving {n} of {all}…", { n: done + 1, all: activities.length });
      try { await patchTrack(r.id, body); done += 1; } catch (e) {
        note.textContent = String(e.message || e); note.className = "error"; break;
      }
    }
    await loadTracks();
    filters.selected.clear();
    rerender();
    for (const { record: r } of activities) onChanged(r.id); // refreshes the open details if edited
    const skipped = chosen.length - activities.length;
    document.querySelector(".bulk [role=status]")?.replaceChildren(t("Saved {n} activities.", { n: done })
      + (skipped ? " " + t("{n} planned or unknown tracks were left as they were.", { n: skipped }) : ""));
  }, { class: "primary" }, "check");
  const all = button(t("All shown"), () => { for (const id of bar.shown) filters.selected.add(id); rerender(); });
  const none = button(t("None"), () => { filters.selected.clear(); rerender(); });
  // The choices appear once something is ticked, so the list stays visible.
  const choices = el("div", { class: "bulk-choices" },
    el("div", { class: "row" }, effort),
    chips("conditions", CONDITIONS, "Add conditions"), chips("equipment", EQUIPMENT, "Add equipment"),
    el("div", { class: "muted" }, t("Notes are added; what each activity has stays.")),
    el("div", { class: "row" }, apply));
  const bar = {
    shown: [],
    update: () => {
      count.textContent = t("{n} selected", { n: filters.selected.size });
      choices.hidden = filters.selected.size === 0;
    },
    element: el("div", { class: "bulk" },
      el("div", { class: "row" }, count, all, none, el("span", { class: "muted" }, t("Tick activities to edit them together."))),
      choices, note),
  };
  return bar;
}

// Edit mode: kind and (for activities) effort, saved on change.
function editItem(i, onChanged, onSelect) {
  const r = i.record;
  const pick = el("input", { type: "checkbox", "aria-label": t("Select #{id}", { id: r.id }) });
  pick.checked = filters.selected.has(r.id);
  pick.addEventListener("change", () => {
    if (pick.checked) filters.selected.add(r.id); else filters.selected.delete(r.id);
    onSelect();
  });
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
    el("label", { class: "track-name" }, pick, ` #${r.id} ${r.name || t("(unnamed)")}`),
    sub,
    el("div", { class: "row" }, ...controls, note),
    // Folded, so the list stays short while ticking rows (UX review 2, F9).
    r.kind.value === "activity" ? el("details", { class: "row-notes" },
      el("summary", {}, t("Notes") + ((r.conditions || []).length + (r.equipment || []).length
        ? ` (${(r.conditions || []).length + (r.equipment || []).length})` : "")),
      contextPicker(r, saveContext, { compact: true })) : null));
  return row;
}
