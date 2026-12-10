// Trips of several days (Phase 17.4, ADR-042): the list, one trip with its days
// and totals, and a printable trip sheet. Every value comes from /trips; the
// page only shows and edits the days.
//   #/trips            the list and "New trip"
//   #/trips/ID         one trip
//   #/trip-sheet/ID    the printable sheet

import { api, elevationQuery, state } from "./api.js";
import { button, clock, el, hm, km, metres, metric, showError, table, trackName } from "./dom.js";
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
const openLink = (ref, tab) => (ref ? el("a", { href: `#/track/${ref.track_id}/${tab}`, title: t("Open #{id}", { id: ref.track_id }) }, `#${ref.track_id}`) : null);

function trackSelect(kind, value, label) {
  const select = el("select", { "aria-label": label },
    el("option", { value: "" }, kind === "planned" ? t("— no planned route —") : t("— no activity —")),
    ...tracksOf(kind).map((r) => el("option", { value: String(r.id) }, trackName(r))));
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

async function renderTrip(container, id) {
  const again = () => renderTrip(container, id);
  const speeds = el("select", { "aria-label": t("Speeds for every day") },
    el("option", { value: "standard" }, t("DIN 33466 standard")),
    el("option", { value: "personal" }, t("Your speeds")));
  speeds.value = view.assumptions;
  speeds.addEventListener("change", () => { view.assumptions = speeds.value; again(); });
  const body = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  container.replaceChildren(el("div", { class: "page wide" }, el("section", { class: "card" },
    el("div", { class: "row no-print" },
      el("a", { href: "#/trips" }, t("All trips")),
      el("a", { href: `#/trip-sheet/${id}` }, t("Printable trip sheet")),
      el("label", {}, t("Speeds for every day") + " ", speeds)),
    body)));
  let r;
  try { r = await loadTrip(id); } catch (e) {
    showError(body, e);
    if (e.code === "BASELINE_NOT_FITTED") {
      body.append(button(t("Use the DIN 33466 standard"), () => { view.assumptions = "standard"; again(); }));
    }
    return;
  }
  const error = el("p", { class: "error", hidden: true });
  const act = async (fn) => {
    error.hidden = true;
    try { await fn(); again(); } catch (e) { error.textContent = e.message; error.hidden = false; }
  };
  body.replaceChildren(
    header(r, act),
    error,
    r.days.length ? dayTable(r, act) : el("p", { class: "empty" }, t("No days yet. Add the first day below.")),
    addDay(r, act),
    notes(r));
}

function header(r, act) {
  const trip = r.trip;
  const name = el("input", { type: "text", maxlength: "200", value: trip.name, "aria-label": t("Trip name") });
  const first = el("input", { type: "date", value: trip.first_date || "", "aria-label": t("First day") });
  const save = button(t("Save"), () => act(() => send(`/trips/${trip.id}`, "PATCH",
    first.value ? { name: name.value, first_date: first.value } : { name: name.value, clear_first_date: true })));
  const remove = button(t("Delete trip…"), () => {
    if (!confirm(t("Delete the trip {name}? Its days go; the tracks stay.", { name: trip.name }))) return;
    send(`/trips/${trip.id}`, "DELETE").then(() => { location.hash = "#/trips"; });
  }, { class: "danger" });
  const speeds = r.personal
    ? t("Times with your speeds ({n} routes) for every day.", { n: r.personal.n_routes })
    : t("Times with the DIN 33466 standard for every day.");
  return el("div", {},
    el("h2", {}, trip.name),
    el("p", { class: "muted" }, [
      days(trip.days),
      trip.first_date ? t("from {date}", { date: trip.first_date }) : t("no first date: no dates or daylight"),
      speeds,
    ].join(" · ")),
    el("div", { class: "row no-print" }, name, el("label", {}, t("First day") + " ", first), save, remove));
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
      el("td", {}, el("div", { class: "pick" }, plan, openLink(d.plan, "scenarios"))),
      el("td", { class: "num" }, e ? el("span", {}, km(e.distance_m), el("br"), `+${metres(e.ascent_m)} / −${metres(e.descent_m)}`)
        : (d.estimate_problem ? el("span", { class: "warn" }, noteText(d.estimate_problem)) : "–")),
      el("td", { class: "num" }, e ? rangeCell(e.moving_s) : "–"),
      el("td", { class: "num" }, el("span", {}, end == null ? "–" : clock(end),
        light && light !== "day" ? el("span", { class: "warn" }, ` (${t(LIGHT[light])})`) : null,
        sunset == null ? null : el("br"),
        sunset == null ? null : el("span", { class: "muted" }, t("Sunset {time}", { time: clock(sunset) })))),
      el("td", {}, el("div", { class: "pick" }, activity, openLink(d.activity, "overview")),
        d.activity && d.plan && !d.follows_plan ? el("div", { class: "muted" }, t("not linked to this plan")) : null),
      el("td", { class: "num" }, rec ? el("span", {}, hm(rec.moving_time_s),
        diff == null ? null : el("br"),
        diff == null ? null : el("span", { class: "muted" }, (diff >= 0 ? "+" : "−") + hm(Math.abs(diff))))
        : (d.recorded_problem ? el("span", { class: "warn" }, noteText(d.recorded_problem)) : "–")),
      el("td", { class: "no-print actions" },
        button("↑", () => act(() => send(`${base}/${d.position}/move?to=${d.position - 1}`, "POST")),
          { "aria-label": t("Move day {n} up", { n: d.position }), disabled: d.position === 1 }),
        button("↓", () => act(() => send(`${base}/${d.position}/move?to=${d.position + 1}`, "POST")),
          { "aria-label": t("Move day {n} down", { n: d.position }), disabled: d.position === last }),
        button("×", () => act(() => send(`${base}/${d.position}`, "DELETE")),
          { "aria-label": t("Remove day {n}", { n: d.position }) })));
  });
  rows.push(totalsRow(r.totals));
  return el("div", { class: "scroll" }, table([
    [t("Day")], [t("Date")], [t("Start")], [t("Planned route")], [t("Distance, ascent / descent"), true],
    [t("Moving time (estimated)"), true], [t("End (sunset)"), true],
    [t("Activity")], [t("Recorded (against the estimate)"), true], [""]], rows));
}

function totalsRow(totals) {
  const e = totals.estimated, rec = totals.recorded;
  return el("tr", { class: "total" },
    el("td", { colspan: "4" }, el("strong", {}, t("Total")), " ",
      el("span", { class: "muted" }, t("{e} of {n} days planned, {r} recorded", { e: e.days, n: totals.days, r: rec.days }))),
    el("td", { class: "num" }, e.days ? el("span", {}, km(e.distance_m.value), el("br"), `+${metres(e.ascent_m.value)} / −${metres(e.descent_m.value)}`) : "–"),
    el("td", { class: "num" }, e.days ? rangeCell(e.moving_s) : "–"),
    el("td", {}), el("td", {}),
    el("td", { class: "num" }, rec.days ? hm(rec.moving_time_s.value) : "–"),
    el("td", { class: "no-print" }));
}

function addDay(r, act) {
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
    el("div", { class: "row" }, plan, activity, el("label", {}, t("Start") + " ", start), add));
}

function notes(r) {
  const own = new Set();
  for (const d of r.days) for (const n of d.estimate?.uncertainty_notes || []) own.add(n);
  const daylight = r.days.find((d) => d.daylight)?.daylight?.note;
  return el("div", {},
    el("h3", {}, t("Notes")),
    el("ul", { class: "notes" },
      ...r.notes.map((n) => el("li", {}, noteText(n))),
      daylight ? el("li", {}, noteText(daylight)) : null,
      ...[...own].map((n) => el("li", {}, noteText(n)))));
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
  const speeds = r.personal ? t("Times with your speeds.") : t("Times with the DIN 33466 standard.");
  sheet.replaceChildren(
    el("h2", {}, r.trip.name),
    el("p", { class: "muted" }, [days(r.trip.days),
      r.trip.first_date ? t("from {date}", { date: r.trip.first_date }) : null,
      t("printed {date}", { date: new Date().toISOString().slice(0, 10) }), speeds].filter(Boolean).join(" · ")),
    el("div", { class: "metrics" },
      metric(t("Distance"), km(e.distance_m.value), e.distance_m.value == null),
      metric(t("Ascent / descent"), `${metres(e.ascent_m.value)} / ${metres(e.descent_m.value)}`, e.ascent_m.value == null),
      metric(t("Moving time (estimated)"), e.days ? range(e.moving_s) : "–", !e.days),
      metric(t("Days planned"), `${e.days} / ${r.totals.days}`)),
    ...r.days.map(sheetDay),
    el("h3", {}, t("Notes")),
    el("ul", { class: "notes" }, ...r.notes.map((n) => el("li", {}, noteText(n)))));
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
    lines.push(el("p", { class: "warn" }, noteText(d.estimate_problem)));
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
