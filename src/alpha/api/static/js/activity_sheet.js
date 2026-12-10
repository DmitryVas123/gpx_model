// Printable activity sheet (Phase 17.5): one recorded hike on paper, with its
// notes, values, profile, climbs and their other walks, pacing, the plan it
// followed, and the stored weather. Built from the same endpoints as the
// detail tabs; nothing new is calculated here, and nothing is looked up.

import { api, elevationQuery } from "./api.js";
import { button, el, hm, km, metres, metric, seriesNote, showError, trackName } from "./dom.js";
import { t } from "./i18n.js";
import { climbWalks, loadClimbs, otherWalks } from "./climbs.js";
import { planBlock } from "./compare.js";
import { contextText, seasonLabel } from "./context.js";
import { pacingBlock } from "./pacing.js";
import { climbTable, loadPaths } from "./paths.js";
import { renderProfile } from "./profile.js";
import { routeNote } from "./route.js";
import { storedWeather } from "./weather.js";

export async function renderActivitySheet(view, item) {
  const record = item.record;
  const sheet = el("article", { class: "sheet" }, el("p", { class: "muted" }, t("Loading…")));
  view.replaceChildren(el("div", { class: "page" },
    el("div", { class: "row no-print sheet-tools" },
      el("a", { href: `#/track/${record.id}/overview` }, t("Back to the track")),
      button(t("Print or save as PDF"), () => window.print(), { class: "primary" }),
      el("span", { class: "muted" }, t("The browser's print dialog can save the sheet as a PDF."))),
    sheet));

  let analysis;
  try { analysis = await api(`/tracks/${record.id}?${elevationQuery()}`); } catch (e) { showError(sheet, e); return; }
  const [paths, climbs, weather, plan] = await Promise.all([
    loadPaths(record.id).then((x) => x.report),
    loadClimbs(record.id),
    record.has_timestamps ? storedWeather(record.id) : null,
    planAgainst(record),
  ]);
  const s = analysis.summary;
  const chart = el("div", {});
  const legend = el("div", { class: "legend" });
  const date = record.started_at_utc ? record.started_at_utc.slice(0, 10) : null;
  const notes = contextText({ ...record, season: null });
  const parts = [
    el("h2", {}, trackName(record)),
    el("p", { class: "muted" }, [t("activity"), date, record.season ? seasonLabel(record.season) : null,
      t("from {file}", { file: analysis.stored.source_filename }),
      t("printed {date}", { date: new Date().toISOString().slice(0, 10) })].filter(Boolean).join(" · ")),
    el("p", {}, [
      record.effort ? t("{effort} effort", { effort: t(record.effort) }) : t("Effort not stated"),
      notes || null,
    ].filter(Boolean).join(" · ")),
    el("div", { class: "metrics" },
      metric(t("Distance"), km(s.distance_m.value)),
      metric(t("Ascent / descent"), `${metres(s.ascent_m.value)} / ${metres(s.descent_m.value)}`, s.ascent_m.value == null),
      metric(t("Elevation range"), `${metres(s.min_elevation_m.value)} – ${metres(s.max_elevation_m.value)}`,
        s.min_elevation_m.value == null),
      metric(t("Elapsed time"), hm(s.elapsed_time_s.value), s.elapsed_time_s.value == null),
      metric(t("Moving time"), hm(s.moving_time_s.value), s.moving_time_s.value == null),
      metric(t("Stopped time"), hm(s.stopped_time_s.value), s.stopped_time_s.value == null),
      // Elapsed = moving + stopped + gaps in the recording: shown so it adds up.
      s.recording_gap_s?.value > 0 ? metric(t("Recording gaps"), hm(s.recording_gap_s.value)) : null),
    ...routeNote(analysis.route),
    el("p", { class: "muted" }, t("All values calculated from the imported file.")),
    chart, legend,
    el("h3", {}, t("Climb sections")),
    climbTable(analysis.climb_sections, paths, climbs && !climbs.error ? otherWalks(climbs) : null),
    climbWalks(climbs, { open: true, brief: true }),
    record.has_timestamps ? pacingBlock(record.id, { brief: true }) : null,
    plan,
    weather,
    el("p", { class: "muted" }, t("Measured values describe this walk, not why it went as it did; ALPHA explains them on the track's tabs.")),
    el("h3", {}, t("Your notes")),
    el("div", { class: "sheet-notes", "aria-label": t("Space for your own notes") }),
    el("p", { class: "muted" }, t("ALPHA is not a navigation aid and does not assess conditions, difficulty, or safety.")),
    seriesNote(analysis.elevation_series),
  ];
  sheet.replaceChildren(...parts.filter((x) => x != null));
  renderProfile(chart, legend, analysis, () => {});
}

// The plan the activity followed, against what was walked; null without a
// linked plan or when the comparison cannot be made (the sheet stays usable).
async function planAgainst(record) {
  if (!record.planned_track_id) return null;
  try {
    const c = await api(`/comparisons?a=${record.planned_track_id}&b=${record.id}&${elevationQuery()}`);
    return c.plan_against_activity ? planBlock(c.plan_against_activity, { open: true }) : null;
  } catch { return null; }
}
