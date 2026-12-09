// A planned route's way back (Phase 15, ADR-035): the same way reversed, or
// another planned route the user chose. ALPHA never chooses a way itself.

import { loadPreviews, state } from "./api.js";
import { el, km, metres, trackName } from "./dom.js";
import { t } from "./i18n.js";
import { fillSparklines } from "./tracks.js";

// The plan's "Way back" control for the header.
export function wayBackPicker(record, save) {
  const others = state.tracks.filter((i) => i.record.kind.value === "planned" && i.record.id !== record.id);
  const pick = el("select", { "aria-label": t("Way back") },
    el("option", { value: "" }, t("— one way —")),
    el("option", { value: "same" }, t("the same way back")),
    ...others.map((i) => el("option", { value: String(i.record.id) },
      t("by plan {name}", { name: trackName(i.record) }))));
  pick.value = record.return_way === "same" ? "same"
    : record.return_way === "plan" ? String(record.return_track_id) : "";
  pick.addEventListener("change", async () => {
    await save(pick.value === "" ? { clear_return: true }
      : pick.value === "same" ? { return_way: "same" }
        : { return_way: "plan", return_track_id: Number(pick.value) });
    loadPreviews().then(fillSparklines); // the list's small profile changes too
  });
  return el("label", { title: t("Your choice: the values and times then cover the way there and back.") },
    t("Way back") + " ", pick);
}

// As the "Ascent / descent" tile: distance, ascent / descent.
function legText(leg) {
  return `${km(leg.distance_m)}, ${metres(leg.ascent_m)} / ${metres(leg.descent_m)}`;
}

// Under the overview's (and the sheet's) values: the legs of a round trip,
// or a hint that a one-way plan ends away from its start. A list (empty:
// nothing to say), to spread into append().
export function routeNote(route) {
  if (!route) return [];
  if (!route.return_way) {
    if (route.end_to_start_m == null || route.end_to_start_m <= 500) return [];
    return [el("p", { class: "muted" }, t("One way: the end is {d} from the start (straight line). "
      + "For the whole hike, choose a way back above.", { d: km(route.end_to_start_m) }))];
  }
  const [out, back] = route.legs;
  const parts = [t("There and back: values and times cover both legs."),
    t("Way there {values}.", { values: legText(out) }),
    route.return_way === "same"
      ? t("Way back the same way.")
      : t("Way back by plan #{id}{reversed}: {values}.", { id: back.track_id, values: legText(back),
        reversed: route.back_reversed ? t(" (walked against its drawn direction)") : "" })];
  if (route.gap_m) parts.push(t("The {d} between the two plans are not counted.", { d: metres(route.gap_m) }));
  return [el("p", { class: "muted" }, parts.join(" "))];
}
