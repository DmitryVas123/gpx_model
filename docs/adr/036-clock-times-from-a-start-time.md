# ADR-036: Clock times from a start time

**Status:** Accepted
**Date:** 2026-12-06
**Code:** `alpha.domain.scenarios` (`parse_start_time`, `clock_times`,
`format_clock`), `scenario_report(start_s=)`, `alpha scenarios --start`,
`alpha export-plan --start --break-min`, `?start=HH:MM` on
`GET /tracks/{id}/scenarios` and `GET /tracks/{id}/export.gpx`,
`js/scenarios.js` (`startInput`, `timeCell`, `endLine`), `js/sheet.js`

## Context

The timeline (Phase 14.1) gives moving time from the start. Before a
hike the question is often "if we start at 10:00, when are we at the top,
and when back?" (Phase 15.8). That needs a start time and a decision on
where the breaks go.

Options for breaks:

-   **Leave them out until the end:** points along the route would be
    early, and the end would jump by all the breaks at once.
-   **Breaks at places** (e.g. at the top): ALPHA does not know where you
    rest; asking for each break is much input for little gain.
-   **Spread in proportion to the moving time** (chosen): a stated,
    simple assumption; the end equals the start plus the estimated
    duration exactly, as in the scenario table.

Options for the start time:

-   **Stored on the plan** (like the way back, ADR-035): a schema change
    for a value that changes with every trip.
-   **A request option** (chosen), like the break minutes: `--start HH:MM`
    in the CLI, `start=HH:MM` in the API, and a field on the page shared
    by the Scenarios tab, the printable sheet, and the GPX links while
    the page is open.

## Decision

-   Clock time at a timeline point = start + moving time to the point +
    (breaks + delay) x (moving time to the point / moving time of the
    whole route), per scenario. Seconds after midnight of the start day;
    shown as `HH:MM`, with `+1 d` from the next day on.
-   Wall-clock arithmetic only: no date, no time zone, no daylight saving
    change during the hike. ALPHA computes no sunrise or sunset here and
    says so: daylight and conditions are the user's to check.
-   JSON (report format 32): `timeline.start_time`, `timeline.clock_note`,
    and `points[].clock_s` per scenario label (rounded to the minute);
    null without a start time.
-   The GPX export with a start time names waypoints with the clock time
    ("Top of climb 1, about 12:55", rounded to 5 minutes) and gives the
    range and the moving time in the description.

## Consequences

-   The same estimate as before, presented as times of day; every clock
    time is labelled an estimate, not a schedule.
-   No new stored data; a start time typed on the page is forgotten when
    the page is reloaded.
