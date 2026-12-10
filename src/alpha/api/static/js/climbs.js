// Every walk up a climb (Phase 16.3, ADR-040): under the climb table of Map &
// profile, and the climbs walked more than once on Progress. Descriptive: how
// long a walk took on a climb, not why.

import { api, elevationQuery } from "./api.js";
import { el, hm, km, metres, num, showError, table } from "./dom.js";
import { t } from "./i18n.js";
import { noteText } from "./notes.js";

const date = (a) => (a.started_at_utc ? a.started_at_utc.slice(0, 10) : t("undated"));
const factor = (a) => (a.speed_factor == null ? "–" : "×" + num(a.speed_factor, 2));
const rate = (a) => (a.ascent_rate_m_h == null ? "–" : num(a.ascent_rate_m_h, 0));
const walkLink = (a) => el("a", { href: `#/track/${a.track_id}/map` }, `#${a.track_id} ${a.name || t("(unnamed)")}`);

// The climbs report of one track; null when it cannot be loaded (the table
// stays as it is).
export async function loadClimbs(id) {
  try {
    return await api(`/tracks/${id}/climbs?${elevationQuery()}`);
  } catch (e) {
    return { error: e };
  }
}

// How many other walks went up each climb, by its start (for the climb table).
export function otherWalks(report) {
  const counts = new Map();
  for (const c of report?.climbs || []) counts.set(Math.round(c.start_distance_m), c.attempts.length - 1);
  return counts;
}

// The difference to this track's time as shown (whole minutes), so it adds up.
function versus(a, first) {
  if (a.reference || a.vs_reference_s == null || first.moving_time_s == null) return "–";
  const minutes = Math.round(a.moving_time_s / 60) - Math.round(first.moving_time_s / 60);
  const text = minutes === 0 ? t("same time")
    : t(minutes > 0 ? "{n} min slower" : "{n} min faster", { n: Math.abs(minutes) });
  return a.beyond_chance ? el("strong", {}, t("{text} (beyond chance)", { text })) : text;
}

function attemptsTable(climb, plan) {
  const self = plan ? t("this plan") : t("this activity");
  const first = climb.attempts[0];
  return el("div", { class: "scroll" }, table(
    [[t("Activity")], [t("Date")], [t("Moving time"), true], [t("Elapsed"), true], [t("m/h"), true],
      [t("Speed factor"), true], [plan ? t("Against this plan") : t("Against this activity"), true], [t("Effort")]],
    climb.attempts.map((a) => el("tr", {},
      el("td", {}, a.reference ? el("strong", {}, self) : walkLink(a)),
      el("td", {}, a.reference && plan ? "–" : date(a)),
      el("td", { class: "num" }, a.moving_time_s == null ? "–" : hm(a.moving_time_s)),
      el("td", { class: "num" }, a.elapsed_time_s == null ? "–" : hm(a.elapsed_time_s)),
      el("td", { class: "num" }, rate(a)),
      el("td", { class: "num" }, factor(a)),
      el("td", { class: "num" }, versus(a, first)),
      el("td", {}, a.effort ? t(a.effort) : "–")))));
}

// Under the climb table: one folded block per climb walked on other occasions
// (open on a printed sheet, where a folded block would print empty; brief: the
// sheet leaves out the notes, and the block when no other walk went up).
export function climbWalks(report, { open = false, brief = false } = {}) {
  if (!report) return null;
  if (report.error) { const box = el("div", {}); showError(box, report.error); return box; }
  const walked = report.climbs.filter((c) => c.attempts.length > 1);
  if (brief && !walked.length) return null;
  const parts = [el("h3", {}, t("The same climb on other walks") + " ", el("span", { class: "tag" }, t("calculated")))];
  if (!walked.length) {
    parts.push(el("p", { class: "muted" }, report.climbs.length
      ? t("No other activity went up these climbs (checked {n}).", { n: report.activities_compared })
      : t("No uphill climb section.")));
  }
  // A plan was never walked: its climbs are walked up "on N occasions".
  const plan = report.kind === "planned";
  for (const c of walked) {
    const others = c.attempts.length - 1;
    const key = plan
      ? (others === 1 ? "Climb at km {from}–{to}, +{gain}: walked up on 1 occasion"
        : "Climb at km {from}–{to}, +{gain}: walked up on {n} occasions")
      : (others === 1 ? "Climb at km {from}–{to}, +{gain}: walked up on 1 other occasion"
        : "Climb at km {from}–{to}, +{gain}: walked up on {n} other occasions");
    parts.push(el("details", open ? { open: true } : {}, el("summary", {}, t(key,
      { from: num(c.start_distance_m / 1000, 1), to: num(c.end_distance_m / 1000, 1), gain: metres(c.gain_m), n: others })),
    attemptsTable(c, plan)));
  }
  if (report.left_out.length) {
    parts.push(el("h4", {}, t("Not included")), el("ul", { class: "notes" }, ...report.left_out.map((x) =>
      el("li", {}, `#${x.track_id} ${x.name || t("(unnamed)")}: ${noteText(x.reason)}`))));
  }
  if (!brief) parts.push(el("ul", { class: "notes" }, ...report.notes.map((n) => el("li", {}, noteText(n)))));
  return el("div", {}, ...parts);
}

// Progress: the climbs walked more than once, by the date of the first walk.
export function repeatedClimbs(r) {
  const list = r.repeated_climbs;
  const intro = el("p", { class: "muted" }, t("Uphill climb sections that run within 50 m of each other for at least "
    + "{p} % of both, on any activity. Times on the climb only.", { p: num(100 * r.params.same_line_min_share, 0) }));
  if (!list.length) return el("div", {}, intro, el("p", { class: "muted" }, t("None found.")));
  return el("div", {}, intro, ...list.map((c) => {
    const first = c.attempts[0];
    return el("div", {},
      el("p", {}, el("strong", {}, t("Climb of {gain} over {length}", { gain: metres(first.gain_m), length: km(first.length_m) })),
        " · ", t("{n} walks", { n: c.attempts.length }), " · ",
        el("a", { href: `#/track/${first.track_id}/map` }, t("Open the first walk"))),
      el("div", { class: "scroll" }, table(
        [[t("Activity")], [t("Date")], [t("Moving time"), true], [t("m/h"), true], [t("Speed factor"), true]],
        c.attempts.map((a) => el("tr", {},
          el("td", {}, walkLink(a)), el("td", {}, date(a)),
          el("td", { class: "num" }, hm(a.moving_time_s)),
          el("td", { class: "num" }, rate(a)),
          el("td", { class: "num" }, factor(a)))))));
  }));
}
