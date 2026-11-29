// The track list beside the details: search, filter by kind, one link per
// track (so every track has an address, and keyboard and back work).

import { state } from "./api.js";
import { el, hm, km, metres } from "./dom.js";
import { t } from "./i18n.js";

const filters = { text: "", kind: "" }; // kept while the page is open

export function renderTrackList(aside, selectedId, tab) {
  const search = el("input", { type: "search", placeholder: t("Search name or #id"),
    "aria-label": t("Search tracks"), value: filters.text });
  const kind = el("select", { "aria-label": t("Kind") }, el("option", { value: "" }, t("all kinds")),
    ...["activity", "planned", "unknown"].map((k) => el("option", { value: k }, t(k))));
  kind.value = filters.kind;
  const list = el("ul", { class: "track-list" });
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
    list.replaceChildren(...shown.map((i) => item(i, selectedId, tab)));
    if (!shown.length) {
      list.append(el("li", { class: "list-foot" },
        state.tracks.length ? t("No track matches.") : t("No tracks yet. Import GPX files with the button at the top.")));
    }
    const guessed = state.tracks.some((i) => i.record.kind.inferred_by === "heuristic");
    foot.textContent = t("{shown} of {all} tracks", { shown: shown.length, all: state.tracks.length })
      + (guessed ? t(" · ? = kind guessed from the data") : "");
  };
  search.addEventListener("input", () => { filters.text = search.value; fill(); });
  kind.addEventListener("change", () => { filters.kind = kind.value; fill(); });
  aside.replaceChildren(el("div", { class: "list-tools" }, search, kind), list, foot);
  fill();
  list.querySelector("a.selected")?.scrollIntoView({ block: "nearest" });
}

function item(i, selectedId, tab) {
  const r = i.record, s = i.summary;
  const date = r.started_at_utc ? r.started_at_utc.slice(0, 10) : null;
  const guessed = r.kind.inferred_by === "heuristic" ? "?" : "";
  const parts = [
    date, t(r.kind.value) + guessed + (r.effort ? ` (${t(r.effort)})` : ""),
    km(s.distance_m.value), s.ascent_m.value == null ? null : "↑ " + metres(s.ascent_m.value),
    s.moving_time_s.value == null ? null : hm(s.moving_time_s.value),
  ].filter(Boolean);
  return el("li", {}, el("a", {
    href: `#/track/${r.id}/${tab || "overview"}`,
    class: r.id === selectedId ? "selected" : null,
    "aria-current": r.id === selectedId ? "true" : null,
  },
  el("div", { class: "track-name" }, `#${r.id} ${r.name || t("(unnamed)")}`),
  el("div", { class: "track-sub" }, parts.join(" · "))));
}
