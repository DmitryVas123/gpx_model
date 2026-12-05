// What to check in the data, and what would help the personal models most
// (Phase 13.5). The values come from GET /data-check and GET /baseline; the
// page only counts what is still missing against the stated requirements.

import { api, state } from "./api.js";
import { conditionLabel, equipmentLabel } from "./context.js";
import { activities, el, showError } from "./dom.js";
import { t } from "./i18n.js";
import { issueLabel, noteText } from "./notes.js";

const noteLabel = (note) => {
  const [kind, value] = note.split(":");
  return kind === "condition" ? conditionLabel(value) : equipmentLabel(value);
};

// "What would help": the shortest way to more personal results.
export function helpPanel(report, check) {
  const items = [];
  const m1 = report.models.multiplier, m2 = report.models.split;
  if (m1.status !== "fitted") {
    items.push(t("{n} more routes with normal effort (or no effort set), each at least 30 min: then your speed factor "
      + "is fitted.", { n: Math.max(1, m1.min_routes - report.n_routes) }));
  }
  if (m2.status !== "fitted") {
    items.push(report.n_routes < m2.min_routes
      ? t("{n} more routes for separate flat and climbing speeds; a steep one and a flat one help most.",
        { n: m2.min_routes - report.n_routes })
      : t("Routes that differ more in steepness (a steep one and a flat one) for separate flat and climbing speeds."));
  }
  const c = report.context_factors;
  for (const f of c?.factors || []) {
    if (f.factor != null) continue;
    if (f.overlaps_with.length) {
      items.push(t("{note}: also note activities where {others} applied without it, or the other way round.",
        { note: noteLabel(f.note), others: f.overlaps_with.map(noteLabel).join(", ") }));
      continue;
    }
    const need = c.requirements;
    const more = Math.max(0, need.min_with - f.n_with);
    const moreRoutes = Math.max(0, need.min_with_routes - f.n_with_routes);
    const without = Math.max(0, need.min_without_routes - f.n_without_routes);
    const parts = [];
    const acts = Math.max(more, moreRoutes);
    if (acts) {
      parts.push((acts === 1 ? t("1 more activity with it") : t("{n} more activities with it", { n: acts }))
        + (moreRoutes === 1 ? t(", on at least 1 more route")
          : moreRoutes > 1 ? t(", on at least {n} more routes", { n: moreRoutes }) : ""));
    }
    if (without) {
      parts.push(without === 1 ? t("1 more route without it") : t("{n} more routes without it", { n: without }));
    }
    if (parts.length) items.push(`${noteLabel(f.note)}: ${parts.join("; ")}.`);
  }
  if (check?.unnoted_activity_ids.length) {
    items.push(el("span", {}, t("{acts} without an effort or notes: mark them all at once in the list's Edit mode "
      + "(filter “not noted yet”).", { acts: activities(check.unnoted_activity_ids.length) })));
  }
  // A likely duplicate is fitted like any activity until one copy is deleted.
  for (const item of check?.items || []) {
    for (const x of item.issues.filter((i) => i.code === "LIKELY_DUPLICATE")) {
      items.push(el("span", {}, t("#{id} looks like a duplicate of #{of} and is counted twice here and in Progress; "
        + "if it is the same hike, delete one: ", { id: item.track_id, of: x.related_track_id }),
      el("a", { href: `#/track/${item.track_id}/overview` }, t("open #{id}", { id: item.track_id }))));
    }
  }
  const toFix = (check?.items || []).filter((i) => i.issues.some((x) => x.to_fix));
  if (toFix.length) {
    items.push(el("span", {}, t("{n} tracks have something to check: ", { n: toFix.length }),
      el("a", { href: "#/check" }, t("Check data"))));
  }
  if (!items.length) return [];
  return [el("h3", {}, t("What would help")),
    el("ul", { class: "notes help" }, ...items.map((x) => el("li", {}, x)))];
}

// The "Check data" page (#/check).
export async function renderCheck(view) {
  const body = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  view.replaceChildren(el("div", { class: "page" }, el("section", { class: "card" },
    el("h2", {}, t("Check data")),
    el("p", { class: "muted" }, t("Things you can correct in the stored tracks. Nothing is changed here: each link "
      + "opens the track.")), body)));
  let c;
  try { c = await api("/data-check"); } catch (e) { showError(body, e); return; }
  const link = (i) => el("a", { href: `#/track/${i.track_id}/overview` }, `#${i.track_id} ${i.name || t("(unnamed)")}`);
  const toFix = c.items.filter((i) => i.issues.some((x) => x.to_fix));
  const notes = c.items.filter((i) => i.issues.some((x) => !x.to_fix));
  const parts = [
    el("h3", {}, t("To check")),
    toFix.length
      ? el("ul", { class: "notes" }, ...toFix.map((i) => el("li", {}, link(i), el("ul", {},
        ...i.issues.filter((x) => x.to_fix).map((x) => el("li", {}, `${issueLabel(x.code)}: ${noteText(x.message)}`))))))
      : el("p", { class: "muted" }, t("Nothing to fix in {n} tracks.", { n: c.tracks_checked })),
  ];
  if (c.unnoted_activity_ids.length) {
    const byId = new Map(state.tracks.map((i) => [i.record.id, i.record]));
    parts.push(el("h3", {}, t("Not noted yet")),
      el("p", { class: "muted" }, t("Activities without an effort, or without any condition or equipment. In the "
        + "track list, choose “not noted yet” and Edit to mark several at once.")),
      el("p", {}, ...c.unnoted_activity_ids.flatMap((id, n) => [n ? ", " : "",
        el("a", { href: `#/track/${id}/overview` }, `#${id} ${byId.get(id)?.name || ""}`.trim())])));
  }
  if (notes.length) {
    parts.push(el("details", {}, el("summary", {}, t("Recording notes ({n} tracks): usual for GPS, the analysis "
      + "handles them", { n: notes.length })),
    el("ul", { class: "notes" }, ...notes.map((i) => el("li", {}, link(i), ": ",
      i.issues.filter((x) => !x.to_fix).map((x) => noteText(x.message)).join(" "))))));
  }
  body.replaceChildren(...parts);
}
