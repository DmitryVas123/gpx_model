// Trips of several days (Phase 17.4, ADR-042): the list, one trip with its days
// and totals, and a printable trip sheet. Every value comes from /trips; the
// page only shows and edits the days.
//   #/trips            the list and "New trip"
//   #/trips/ID         one trip
//   #/trip-sheet/ID    the printable sheet

import { api, elevationQuery, state } from "./api.js";
import { button, clock, el, hm, km, metres, metric, seriesNote, showError, table, trackName } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

// Kept while the page is open: which speeds every day is estimated with.
const view = { assumptions: "standard" };
const days = (n) => (n === 1 ? t("1 day") : t("{n} days", { n }));
const LIGHT = { dawn: "before sunrise", dusk: "after sunset", dark: "dark" };

const send = (path, method, body) => api(path, {
  method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
});
const tracksOf = (kind) => state.tracks.map((i) => i.record).filter((r) => r.kind.value === kind);
// In the day table the select already names the track: a short link opens it.
const openLink = (ref, tab, label) => (ref ? el("a", { href: `#/track/${ref.track_id}/${tab}`,
  "aria-label": label }, `#${ref.track_id}`) : null);
const dateOf = (r) => (r.started_at_utc ? r.started_at_utc.slice(0, 10) : null);

// Activities by date, with the date in the option, so the day's walk is easy
// to find; plans by id.
function trackSelect(kind, value, label) {
  const list = tracksOf(kind);
  if (kind === "activity") list.sort((a, b) => (dateOf(a) || "").localeCompare(dateOf(b) || "") || a.id - b.id);
  const select = el("select", { "aria-label": label },
    el("option", { value: "" }, kind === "planned" ? t("— no planned route —") : t("— no activity —")),
    ...list.map((r) => el("option", { value: String(r.id) },
      kind === "activity" && dateOf(r) ? `${dateOf(r)} · ${trackName(r)}` : trackName(r))));
  select.value = value == null ? "" : String(value);
  return select;
}

// --- the list ---------------------------------------------------------------------------
export async function renderTrips(container, id) {
  if (id != null) { renderTrip(container, id); return; }
  const body = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const name = el("input", { type: "text", maxlength: "200", placeholder: t("Name"), "aria-label": t("Trip name") });
  const first = el("input", { type: "date", "aria-label": t("First day") });
  const error = el("p", { class: "error", hidden: true });
  const create = button(t("New trip"), async () => {
    error.hidden = true;
    if (!name.value.trim()) { error.textContent = t("A trip needs a name."); error.hidden = false; name.focus(); return; }
    try {
      const trip = await send("/trips", "POST", { name: name.value, first_date: first.value || null });
      location.hash = `#/trips/${trip.id}`;
    } catch (e) { error.textContent = e.message; error.hidden = false; }
  }, { class: "primary" });
  container.replaceChildren(el("div", { class: "page" }, el("section", { class: "card" },
    el("h2", {}, t("Trips")),
    el("p", { class: "muted" }, t("A hike of several days: one planned route per day and, afterwards, the activity of each day.")),
    body,
    el("h3", {}, t("New trip")),
    el("div", { class: "row" }, name, el("label", {}, t("First day") + " ", first), create),
    error)));
  let r;
  try { r = await api("/trips"); } catch (e) { showError(body, e); return; }
  body.replaceChildren(r.trips.length
    ? el("ul", { class: "trip-list" }, ...r.trips.map((trip) => el("li", {},
      el("a", { href: `#/trips/${trip.id}` }, trip.name), " ",
      el("span", { class: "muted" }, [
        days(trip.days),
        trip.first_date ? t("from {date}", { date: trip.first_date }) : null,
      ].filter(Boolean).join(" · ")))))
    : el("p", { class: "empty" }, t("No trips yet.")));
}

// --- one trip -------------------------------------------------------------------------
async function loadTrip(id) {
  const q = new URLSearchParams(elevationQuery());
  q.set("assumptions", view.assumptions);
  return api(`/trips/${id}?${q}`);
}

// focus: the aria-label of the control to focus after the redraw (the page is
// rebuilt after every edit; the old one stays until the new data is there).
async function renderTrip(container, id, focus = null) {
  const again = (label = document.activeElement?.getAttribute("aria-label")) => renderTrip(container, id, label);
  const redraw = container.dataset.trip === String(id) && container.firstChild;
  let r, failure;
  if (redraw) {
    try { r = await loadTrip(id); } catch (e) { failure = e; }
  }
  const speeds = el("select", { "aria-label": t("Speeds for every day") },
    el("option", { value: "standard" }, t("DIN 33466 standard")),
    el("option", { value: "personal" }, t("Your speeds")));
  speeds.value = view.assumptions;
  speeds.addEventListener("change", () => { view.assumptions = speeds.value; again(); });
  const body = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  const sheetLink = el("a", { href: `#/trip-sheet/${id}` }, t("Printable trip sheet"));
  const speedsLabel = el("label", {}, t("Speeds for every day") + " ", speeds);
  container.dataset.trip = String(id);
  container.replaceChildren(el("div", { class: "page wide" }, el("section", { class: "card" },
    el("div", { class: "row no-print" }, el("a", { href: "#/trips" }, t("All trips")), sheetLink, speedsLabel),
    body)));
  if (!redraw) {
    try { r = await loadTrip(id); } catch (e) { failure = e; }
  }
  if (failure) {
    showError(body, failure);
    if (failure.code === "BASELINE_NOT_FITTED") {
      body.append(button(t("Use the DIN 33466 standard"), () => { view.assumptions = "standard"; again(); }));
    } else {
      sheetLink.remove(); speedsLabel.remove(); // no trip: nothing to print or estimate
    }
    return;
  }
  // Each form shows its own error next to it.
  const act = (error) => async (fn, label) => {
    error.hidden = true;
    try { await fn(); again(label); } catch (e) { error.textContent = e.message; error.hidden = false; }
  };
  const tableError = el("p", { class: "error", hidden: true });
  body.replaceChildren(
    header(r, act),
    tableError,
    r.days.length ? dayTable(r, act(tableError)) : el("p", { class: "empty" }, t("No days yet. Add the first day below.")),
    addDay(r, act),
    ...tripNotes(r));
  if (focus) {
    const target = [...container.querySelectorAll("[aria-label]")].find((x) => x.getAttribute("aria-label") === focus);
    (target && !target.disabled ? target : container.querySelector("h2"))?.focus?.();
  }
}

function header(r, makeAct) {
  const trip = r.trip;
  const error = el("p", { class: "error", hidden: true });
  const act = makeAct(error);
  const name = el("input", { type: "text", maxlength: "200", value: trip.name, "aria-label": t("Trip name") });
  const first = el("input", { type: "date", value: trip.first_date || "", "aria-label": t("First day") });
  const save = button(t("Save"), () => {
    if (!name.value.trim()) { error.textContent = t("A trip needs a name."); error.hidden = false; return; }
    act(() => send(`/trips/${trip.id}`, "PATCH",
      first.value ? { name: name.value, first_date: first.value } : { name: name.value, clear_first_date: true }));
  });
  const remove = button(t("Delete trip…"), () => {
    if (!confirm(t("Delete the trip {name}? Its days go; the tracks stay.", { name: trip.name }))) return;
    send(`/trips/${trip.id}`, "DELETE").then(() => { location.hash = "#/trips"; })
      .catch((e) => { error.textContent = e.message; error.hidden = false; });
  }, { class: "danger" });
  return el("div", {},
    el("h2", { tabindex: "-1" }, trip.name),
    el("p", { class: "muted" }, [
      days(trip.days),
      trip.first_date ? t("from {date}", { date: trip.first_date }) : t("no first date: no dates or daylight"),
      speedsText(r, true),
    ].join(" · ")),
    el("div", { class: "row no-print" }, name, el("label", {}, t("First day") + " ", first), save, remove),
    error);
}

// Which speeds; fitted on generated hikes is always said (CLAUDE.md §7).
function speedsText(r, everyDay) {
  const n = r.personal?.n_routes;
  let text;
  if (r.personal) {
    text = everyDay ? t("Times with your speeds ({n} routes) for every day.", { n }) : t("Times with your speeds ({n} routes).", { n });
  } else {
    text = everyDay ? t("Times with the DIN 33466 standard for every day.") : t("Times with the DIN 33466 standard.");
  }
  return r.personal?.synthetic_data ? `${text} ${t("[synthetic data]")}` : text;
}

// A day without an estimate: a short reason, and where to fix it.
function problem(d) {
  const text = d.estimate_problem;
  const m = /has no (\S+) elevation yet/.exec(text || "");
  if (!m || !d.plan) return el("span", { class: "warn", title: text }, noteText(text));
  return el("span", { class: "warn", title: text }, t("No {dataset} elevation yet", { dataset: m[1] }), " ",
    el("a", { href: `#/track/${d.plan.track_id}/elevation` }, t("get it")));
}

// Recorded minus estimated, in words.
function versus(s) {
  if (Math.round(s / 60) === 0) return t("as estimated");
  return s < 0 ? t("{time} faster", { time: hm(-s) }) : t("{time} slower", { time: hm(s) });
}

const range = (values) => (values ? `${hm(values.baseline)} (${hm(values.faster)} – ${hm(values.slower)})` : "–");
const rangeCell = (v) => el("span", {}, hm(v.baseline), el("br"), el("span", { class: "muted" }, `${hm(v.faster)} – ${hm(v.slower)}`));

function dayTable(r, act) {
  const base = `/trips/${r.trip.id}/days`;
  const last = r.days.length;
  const rows = r.days.map((d) => {
    const e = d.estimate;
    const start = el("input", { type: "time", value: d.start_time || "", "aria-label": t("Start time of day {n}", { n: d.position }) });
    start.addEventListener("change", () => act(() => send(`${base}/${d.position}`, "PATCH",
      start.value ? { start_time: start.value } : { clear_start: true })));
    const plan = trackSelect("planned", d.plan?.track_id, t("Planned route of day {n}", { n: d.position }));
    plan.addEventListener("change", () => act(() => send(`${base}/${d.position}`, "PATCH",
      plan.value ? { planned_track_id: Number(plan.value) } : { clear_plan: true })));
    const activity = trackSelect("activity", d.activity?.track_id, t("Activity of day {n}", { n: d.position }));
    const walked = recordedDate(d);
    activity.addEventListener("change", () => act(() => send(`${base}/${d.position}`, "PATCH",
      activity.value ? { activity_track_id: Number(activity.value) } : { clear_activity: true })));
    const end = e?.end_clock_s?.baseline;
    const light = e?.end_light?.baseline;
    const sunset = d.daylight?.sunset_s;
    const rec = d.recorded;
    const diff = d.recorded_minus_estimate_s;
    return el("tr", {},
      el("td", {}, String(d.position)),
      el("td", { class: "nowrap" }, d.date || "–"),
      el("td", {}, start),
      el("td", {}, el("div", { class: "pick" }, plan, openLink(d.plan, "scenarios", t("Open planned route #{id}", { id: d.plan?.track_id })))),
      el("td", { class: "num" }, e ? el("span", {}, km(e.distance_m), el("br"), `+${metres(e.ascent_m)} / −${metres(e.descent_m)}`)
        : (d.estimate_problem ? problem(d) : "–")),
      el("td", { class: "num" }, e ? rangeCell(e.moving_s) : "–"),
      el("td", { class: "num" }, el("span", {}, end != null ? clock(end)
        : (e && !d.start_time ? el("span", { class: "muted" }, t("needs a start time")) : "–"),
        light && light !== "day" ? el("span", { class: "warn" }, ` (${t(LIGHT[light])})`) : null,
        sunset == null ? null : el("br"),
        sunset == null ? null : el("span", { class: "muted" }, t("Sunset {time}", { time: clock(sunset) })))),
      el("td", {}, el("div", { class: "pick" }, activity, openLink(d.activity, "overview", t("Open activity #{id}", { id: d.activity?.track_id }))),
        walked && d.date && walked !== d.date ? el("div", { class: "muted" }, t("recorded on {date}", { date: walked })) : null,
        d.activity && d.plan && !d.follows_plan ? el("div", { class: "muted" }, t("not linked to this plan")) : null),
      el("td", { class: "num" }, rec ? el("span", {}, hm(rec.moving_time_s),
        diff == null ? null : el("br"),
        diff == null ? null : el("span", { class: "muted" }, versus(diff)))
        : (d.recorded_problem ? el("span", { class: "warn" }, noteText(d.recorded_problem)) : "–")),
      el("td", { class: "no-print actions" },
        button("↑", () => act(() => send(`${base}/${d.position}/move?to=${d.position - 1}`, "POST"),
          d.position - 1 === 1 ? t("Move day {n} down", { n: 1 }) : t("Move day {n} up", { n: d.position - 1 })),
          { "aria-label": t("Move day {n} up", { n: d.position }), disabled: d.position === 1 }),
        button("↓", () => act(() => send(`${base}/${d.position}/move?to=${d.position + 1}`, "POST"),
          d.position + 1 === last ? t("Move day {n} up", { n: last }) : t("Move day {n} down", { n: d.position + 1 })),
          { "aria-label": t("Move day {n} down", { n: d.position }), disabled: d.position === last }),
        button("×", () => {
          if (!confirm(t("Remove day {n} from the trip? Its tracks stay.", { n: d.position }))) return;
          act(() => send(`${base}/${d.position}`, "DELETE"));
        },
          { "aria-label": t("Remove day {n}", { n: d.position }) })));
  });
  rows.push(totalsRow(r.totals));
  return el("div", { class: "scroll" }, table([
    [t("Day")], [t("Date")], [t("Start")], [t("Planned route")], [t("Distance, ascent / descent"), true],
    [t("Moving time (estimated)"), true], [t("End (sunset)"), true],
    [t("Activity")], [t("Recorded"), true], [el("span", { class: "sr-only" }, t("Actions"))]], rows));
}

function totalsRow(totals) {
  const e = totals.estimated, rec = totals.recorded;
  return el("tr", { class: "total" },
    el("td", { colspan: "4" }, el("strong", {}, t("Total")), " ",
      el("span", { class: "muted" }, t("estimated over {e} of {n} days, recorded over {r}", { e: e.days, n: totals.days, r: rec.days }))),
    el("td", { class: "num" }, e.days ? el("span", {}, km(e.distance_m.value), el("br"), `+${metres(e.ascent_m.value)} / −${metres(e.descent_m.value)}`) : "–"),
    el("td", { class: "num" }, e.days ? rangeCell(e.moving_s) : "–"),
    el("td", {}), el("td", {}),
    el("td", { class: "num" }, rec.days ? hm(rec.moving_time_s.value) : "–"),
    el("td", { class: "no-print" }));
}

function addDay(r, makeAct) {
  const error = el("p", { class: "error", hidden: true });
  const act = makeAct(error);
  const plan = trackSelect("planned", null, t("Planned route of the new day"));
  const activity = trackSelect("activity", null, t("Activity of the new day"));
  const start = el("input", { type: "time", "aria-label": t("Start time of the new day") });
  const add = button(t("Add day"), () => act(() => send(`/trips/${r.trip.id}/days`, "POST", {
    planned_track_id: plan.value ? Number(plan.value) : null,
    activity_track_id: activity.value ? Number(activity.value) : null,
    start_time: start.value || null,
  })), { class: "primary" });
  return el("div", { class: "no-print" },
    el("h3", {}, t("Add a day")),
    el("div", { class: "row" }, plan, activity, el("label", {}, t("Start") + " ", start), add),
    error);
}

// The trip's notes, the daylight note, and every day's estimate notes (the
// personal model and its synthetic-data label among them), once each; then
// the elevation series. The page and the sheet show the same.
function tripNotes(r) {
  const own = new Set();
  for (const d of r.days) for (const n of d.estimate?.uncertainty_notes || []) own.add(n);
  const daylight = r.days.find((d) => d.daylight)?.daylight?.note;
  const series = r.days.find((d) => d.estimate)?.estimate?.elevation_series;
  return [
    el("h3", {}, t("Notes")),
    el("ul", { class: "notes" },
      ...r.notes.map((n) => el("li", {}, noteText(n))),
      daylight ? el("li", {}, noteText(daylight)) : null,
      ...[...own].map((n) => el("li", {}, noteText(n)))),
    series ? seriesNote(series) : null,
  ];
}

function recordedDate(d) {
  return d.recorded?.started_at_utc ? d.recorded.started_at_utc.slice(0, 10) : null;
}

// --- the printable sheet --------------------------------------------------------------
export async function renderTripSheet(container, id) {
  const sheet = el("article", { class: "sheet" }, el("p", { class: "muted" }, t("Loading…")));
  container.replaceChildren(el("div", { class: "page" },
    el("div", { class: "row no-print sheet-tools" },
      el("a", { href: `#/trips/${id}` }, t("Back to the trip")),
      button(t("Print or save as PDF"), () => window.print(), { class: "primary" }),
      el("span", { class: "muted" }, t("The browser's print dialog can save the sheet as a PDF."))),
    sheet));
  let r;
  try { r = await loadTrip(id); } catch (e) { showError(sheet, e); return; }
  const e = r.totals.estimated;
  const speeds = speedsText(r, false);
  sheet.replaceChildren(
    el("h2", {}, r.trip.name),
    el("p", { class: "muted" }, [days(r.trip.days),
      r.trip.first_date ? t("from {date}", { date: r.trip.first_date }) : null,
      t("printed {date}", { date: new Date().toISOString().slice(0, 10) }), speeds].filter(Boolean).join(" · ")),
    el("div", { class: "metrics" },
      metric(t("Distance"), km(e.distance_m.value), e.distance_m.value == null),
      metric(t("Ascent / descent"), `${metres(e.ascent_m.value)} / ${metres(e.descent_m.value)}`, e.ascent_m.value == null),
      metric(t("Moving time (estimated)"), e.days ? range(e.moving_s) : "–", !e.days),
      metric(t("Days estimated"), `${e.days} / ${r.totals.days}`)),
    ...r.days.map(sheetDay),
    ...tripNotes(r).filter(Boolean),
    el("h3", {}, t("Your notes")),
    el("div", { class: "sheet-notes", "aria-label": t("Space for your own notes") }),
    el("p", { class: "muted" }, t("ALPHA is not a navigation aid and does not assess conditions, difficulty, or safety.")));
}

function sheetDay(d) {
  const e = d.estimate;
  const head = [t("Day {n}", { n: d.position }), d.date, d.start_time ? t("start {time}", { time: d.start_time }) : null]
    .filter(Boolean).join(" · ");
  const lines = [];
  if (d.plan) lines.push(el("p", {}, el("strong", {}, `#${d.plan.track_id} ${d.plan.name || t("(unnamed)")}`)));
  if (e) {
    lines.push(el("p", {}, t("{distance}, +{ascent} / −{descent}; moving about {time} ({lo} – {hi})", {
      distance: km(e.distance_m), ascent: metres(e.ascent_m), descent: metres(e.descent_m),
      time: hm(e.moving_s.baseline), lo: hm(e.moving_s.faster), hi: hm(e.moving_s.slower) })));
    const end = e.end_clock_s?.baseline;
    if (end != null) {
      const light = e.end_light?.baseline;
      lines.push(el("p", {}, t("End about {time}", { time: clock(end) }),
        light && light !== "day" ? el("span", { class: "warn" }, ` (${t(LIGHT[light])})`) : null));
    }
  } else if (d.estimate_problem) {
    lines.push(el("p", {}, problem(d)));
  }
  const l = d.daylight;
  if (l) {
    lines.push(el("p", { class: "muted" }, [["sunrise", l.sunrise_s], ["sunset", l.sunset_s], ["civil dusk", l.civil_dusk_s]]
      .filter(([, s]) => s != null).map(([name, s]) => `${t(name)} ${clock(s)}`).join(" · ")));
  }
  if (d.activity && d.recorded) {
    lines.push(el("p", {}, t("Walked: #{id}, {distance}, moving {time}", {
      id: d.activity.track_id, distance: km(d.recorded.distance_m), time: hm(d.recorded.moving_time_s) })));
  }
  return el("section", { class: "sheet-day" }, el("h3", {}, head), ...lines);
}
