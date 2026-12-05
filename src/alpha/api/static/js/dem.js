// DEM elevation (ADR-012, ADR-013): one block per dataset, the elevation check
// if a profile is stored, otherwise how to add one. Downloads (OpenTopography)
// need an explicit confirmation; local datasets read tiles from this computer
// and send nothing.

import { api, state, trackItem } from "./api.js";
import { button, command, el, km, metres, seriesNote, table, num } from "./dom.js";
import { explainBlock } from "./explain.js";
import { t } from "./i18n.js";

// onChanged() runs after a DEM profile was added (the track list changed).
export async function renderDem(box, id, onChanged) {
  const item = trackItem(id);
  if (!item) { box.replaceChildren(); return; }
  if (!state.demInfo.datasets.length) {
    box.replaceChildren(el("p", { class: "muted" }, t("No elevation datasets are configured.")));
    return;
  }
  const blocks = [];
  for (const ds of state.demInfo.datasets) {
    const block = el("div", {}, el("h3", {}, `${ds.name} (${ds.resolution_m} m ${ds.surface} ${t("model")})`));
    if (item.dem_datasets.includes(ds.id)) {
      try {
        block.append(...demCheck(await api(`/tracks/${id}/dem/${ds.id}`)),
          explainBlock(`/tracks/${id}/explanation`, new URLSearchParams({ topic: "elevation", dataset: ds.id }),
            t("Explain this check")));
      } catch (e) { block.append(el("p", { class: "error" }, String(e.message || e))); }
    } else if (ds.source === "local") {
      block.append(el("p", { class: "muted" }, t("Not stored yet. Put {what} into data/local/dem/{id}/, then:",
        { what: ds.obtain, id: ds.id })),
      el("div", { class: "row" }, button(t("Sample from local tiles"), () => enrich(id, ds, block, onChanged))));
    } else if (state.demInfo.downloads_available) {
      block.append(el("p", { class: "muted" }, t("Not stored yet.")),
        el("div", { class: "row" }, button(t("Download {name} elevation…", { name: ds.name }),
          () => enrich(id, ds, block, onChanged))));
    } else {
      block.append(el("p", { class: "muted" }, t("Not stored yet. A terrain model gives elevation independent of the "
        + "device. Downloads are off: put OPENTOPOGRAPHY_API_KEY in .env and restart `alpha serve`, or in a terminal:"),
      " ", command(`alpha enrich ${id} --dataset ${ds.id}`)));
    }
    blocks.push(block);
  }
  box.replaceChildren(...blocks);
}

async function enrich(id, ds, block, onChanged) {
  if (ds.source !== "local") {
    const ok = confirm(t("Download {name} elevation from OpenTopography?", { name: ds.name }) + "\n\n"
      + t("Only fixed 0.25° map tiles around the track are requested (and cached on this computer); "
        + "the track itself is never sent. Tiles already cached are not downloaded again."));
    if (!ok) return;
  }
  block.append(el("p", { class: "muted" }, t("Sampling elevation…")));
  try {
    await api(`/tracks/${id}/dem?dataset=${encodeURIComponent(ds.id)}`, { method: "POST" });
    await onChanged();
  } catch (e) { block.append(el("p", { class: "error" }, String(e.message || e))); }
}

function demCheck(d) {
  const c = d.comparison;
  const signedM = (v) => (v == null ? t("unknown") : (v >= 0 ? "+" : "−") + num(Math.abs(v), 1) + " m");
  const at = (m) => (m == null ? "?" : num((m / 1000), 2));
  const values = table([[""], [t("recorded"), true], [t("DEM"), true]], [
    el("tr", {}, el("td", {}, t("Ascent")), el("td", { class: "num" }, metres(c.ascent_recorded_m)),
      el("td", { class: "num" }, metres(c.ascent_dem_m))),
    el("tr", {}, el("td", {}, t("Descent")), el("td", { class: "num" }, metres(c.descent_recorded_m)),
      el("td", { class: "num" }, metres(c.descent_dem_m))),
  ]);
  const diff = el("ul", { class: "notes" },
    el("li", {}, t("median difference (offset): {v}", { v: signedM(c.median_difference_m) })),
    el("li", {}, t("spread (std): {std}; 95 % within ± {p95}",
      { std: metres(c.std_difference_m), p95: metres(c.p95_abs_difference_m) })),
    el("li", {}, t("largest: {v} at km {at}", { v: metres(c.max_abs_difference_m), at: at(c.max_abs_difference_at_m) })),
    el("li", {}, t("{n} points compared, {share} % with DEM",
      { n: c.compared_points, share: num((100 * (c.reference_coverage || 0)), 0) })));
  if (c.drift) {
    const dr = c.drift;
    diff.append(el("li", {}, t("drift (smoothed over {w} m): {start} at start, {end} at end, range {range} "
      + "(min {min} at km {minAt}, max {max} at km {maxAt})", {
      w: dr.window_m, start: signedM(dr.start_m), end: signedM(dr.end_m), range: metres(dr.range_m),
      min: signedM(dr.min_m), minAt: num((dr.min_at_m / 1000), 1),
      max: signedM(dr.max_m), maxAt: num((dr.max_at_m / 1000), 1) })));
  }
  const surfaceNote = d.elevation_series.surface === "surface"
    ? t(" (against a surface model, forest can cause part of this)") : "";
  const warnings = el("ul", { class: "notes" },
    ...d.warnings.map((w) => el("li", { class: "warn" }, `${w.code}: ${w.message}${surfaceNote}`)));
  const tiles = d.tiles.length > 6 ? `${d.tiles.slice(0, 6).join(", ")}, … (${d.tiles.length})` : d.tiles.join(", ");
  return [values,
    el("p", { class: "muted" }, t("Recorded minus DEM (calculated). A surface model can include treetops; neither series is ground truth.")),
    diff, warnings, slopeSection(d),
    el("p", { class: "muted" }, t("Tiles {tiles}, dated {date}. Select this DEM in the header to analyse with its series.",
      { tiles, date: (d.elevation_series.retrieved_at_utc || "").slice(0, 10) })),
    seriesNote(d.elevation_series)];
}

// Terrain slope: steepness of the ground around the track (ADR-015). It is
// not the track gradient and not a hazard rating.
function slopeSection(d) {
  const s = d.terrain_slope;
  if (!s) return el("p", { class: "muted" }, t("Terrain slope: unknown ({why}).", { why: d.terrain_slope_note || t("not stored") }));
  const total = s.bands_m.reduce((a, b) => a + (b.distance_m || 0), 0) + (s.unknown_m || 0);
  const rows = s.bands_m.map((b) => el("tr", {}, el("td", {}, `${b.band_deg}°`), el("td", { class: "num" }, km(b.distance_m)),
    el("td", { class: "num" }, total > 0 ? `${Math.round((100 * b.distance_m) / total)} %` : "–")));
  return el("div", {},
    el("p", { class: "muted" }, t("Terrain slope (calculated over ±{b} m): steepness of the ground around the track, "
      + "not the track gradient and not a hazard rating.", { b: s.baseline_m })),
    table([[t("Terrain slope")], [t("Distance"), true], [t("Share"), true]], rows),
    el("p", { class: "muted" }, s.median_deg == null ? "" : t("median {median}°, 90 % below {p90}°, steepest {max}° at km {at}",
      { median: Math.round(s.median_deg), p90: Math.round(s.p90_deg), max: Math.round(s.max_deg),
        at: num((s.max_at_m / 1000), 2) })
      + (s.unknown_m ? t("; unknown on {d}", { d: km(s.unknown_m) }) : "")));
}
