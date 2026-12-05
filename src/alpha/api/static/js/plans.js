// Routes side by side (Phase 14.3): two to four tracks, usually alternative
// plans, in one table. Values come from GET /alternatives; nothing is ranked.

import { api, elevationQuery, state } from "./api.js";
import { button, el, hm, km, metres, showError, table, trackName } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

const PATH_KEYS = [["path", "footpath"], ["track", "track"], ["road", "road"]];

export function renderPlans(view, ids) {
  const chosen = new Set(ids);
  // Planned routes first (they are what one chooses between), then the rest.
  const items = [...state.tracks].sort((a, b) =>
    (a.record.kind.value === "planned" ? 0 : 1) - (b.record.kind.value === "planned" ? 0 : 1) || a.record.id - b.record.id);
  const note = el("span", { class: "muted", role: "status" });
  const boxes = items.map((i) => {
    const box = el("input", { type: "checkbox", value: String(i.record.id) });
    box.checked = chosen.has(i.record.id);
    box.addEventListener("change", () => {
      if (box.checked) chosen.add(i.record.id); else chosen.delete(i.record.id);
    });
    return el("label", { class: "pick" }, box, " ", trackName(i.record),
      el("span", { class: "muted" }, ` · ${t(i.record.kind.value)}`));
  });
  const show = button(t("Show side by side"), () => {
    if (chosen.size < 2 || chosen.size > 4) { note.textContent = t("Choose 2 to 4 tracks."); return; }
    location.hash = `#/plans/${[...chosen].join(",")}`;
  }, { class: "primary" }, "compare");
  const out = el("div", {});
  view.replaceChildren(el("div", { class: "page" }, el("section", { class: "card" },
    el("h2", {}, t("Routes side by side")),
    el("p", { class: "muted" }, t("Two to four routes, e.g. alternative plans for one day, with size, steepness, "
      + "estimated time, and path types. Nothing is ranked.")),
    el("details", { open: ids.length < 2 }, el("summary", {}, t("Choose routes")),
      el("div", { class: "picks" }, ...boxes)),
    el("div", { class: "row" }, show, note),
    out)));
  if (ids.length >= 2) load(out, ids);
}

async function load(out, ids) {
  out.replaceChildren(el("p", { class: "muted" }, t("Loading…")));
  let r;
  try { r = await api(`/alternatives?ids=${ids.join(",")}&${elevationQuery()}`); } catch (e) { showError(out, e); return; }
  const cols = r.items;
  const row = (label, cell, tag) => el("tr", {}, el("th", { scope: "row" }, label, tag ? " " : "",
    tag ? el("span", { class: `tag ${tag}` }, t(tag)) : ""), ...cols.map((a) => el("td", { class: "num" }, cell(a))));
  const est = (source) => (a) => {
    const e = a.estimates.find((x) => x.source === source);
    return e ? `${hm(e.moving_s)} (${hm(e.range_s[0])}–${hm(e.range_s[1])})` : "–";
  };
  const share = (key) => (a) => (a.paths ? `${Math.round(100 * (a.paths.by_category[key] || 0))} %` : "–");
  const rows = [
    row(t("Kind"), (a) => t(a.kind)),
    row(t("Distance"), (a) => km(a.distance_m), "calculated"),
    row(t("Ascent / descent"), (a) => `${metres(a.ascent_m)} / ${metres(a.descent_m)}`),
    row(t("Highest point"), (a) => metres(a.max_elevation_m)),
    row(t("Steeper than 25 %"), (a) => km(a.steep_m)),
    row(t("Climbs (largest)"), (a) => `${a.climbs} (${metres(a.largest_climb_m)})`),
    row(t("Moving time, DIN 33466 standard"), est("preset"), "estimated"),
  ];
  if (cols.some((a) => a.estimates.some((x) => x.source === "fitted"))) {
    rows.push(row(t("Moving time, your speeds"), est("fitted"), "estimated"));
  }
  if (r.osm_available) {
    for (const [key, label] of PATH_KEYS) rows.push(row(t("{type} (as mapped)", { type: t(label) }), share(key)));
  }
  const head = [[""], ...cols.map((a) => [el("a", { href: `#/track/${a.track.id}/scenarios` },
    `#${a.track.id} ${a.name || t("(unnamed)")}`), true])];
  out.replaceChildren(...[
    el("div", { class: "scroll" }, table(head, rows)),
    el("p", { class: "muted" }, noteText(r.note)),
    cols.length === 2 ? el("p", {}, el("a", { href: `#/compare/${cols[0].track.id}/${cols[1].track.id}` },
      t("Compare these two in detail"))) : null].filter(Boolean));
}
