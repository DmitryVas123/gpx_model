# ADR-037: Daylight at the start of a plan

**Status:** Accepted
**Date:** 2026-12-06
**Code:** `alpha.domain.daylight` (`daylight`, `on_clock`, `light_at`),
`alpha.application.daylight` (`daylight_at_start`), `daylight` and
`points[].light` in the scenario report, `alpha scenarios --date`,
`date=` on `GET /tracks/{id}/scenarios`, `js/scenarios.js`
(`daylightLine`, `dateInput`), `js/sheet.js`

## Context

With a start time (ADR-036) the timeline says when the hike should end.
Whether that is before dark depends on the date and the place (Phase 15.9).
ALPHA must stay offline and must not judge: it can state when the sun sets,
not whether a plan is "too late".

Options:

-   **A sunrise web service:** a network call with the location; rejected
    (offline by default, location stays local).
-   **A library (astral, skyfield):** a new dependency for a few lines of
    well-known formulas.
-   **The NOAA solar-position approximation** (chosen): equation of time
    and declination from the fractional year, the hour angle for the
    zenith of the event, refined at the event's own time. Within about one
    minute of almanac tables at mid latitudes, which the tests check.

Time zone: the clock times have none (ADR-036). Deriving the zone from
coordinates needs a zone map (a large dependency). The user plans on this
computer, usually in its own zone.

## Decision

-   Events at the route's first point (with a way back, ADR-035, the same
    start): civil dawn, sunrise, sunset, civil dusk; sea-level horizon
    (zenith 90.833 degrees; civil twilight 96 degrees). Midnight sun and
    polar night are reported as such.
-   Converted with this computer's time zone at noon of the chosen date
    (summer time included); the report gives the offset used
    (`utc_offset`). Planning in another time zone is the documented
    limitation.
-   The date defaults to today when a start time is given; a date alone
    gives the daylight without clock times.
-   With a start time each timeline point carries `light` per scenario:
    `day`, `dawn` (civil dawn to sunrise), `dusk` (sunset to civil dusk),
    or `dark`. The page and the CLI show neutral tags ("after sunset",
    "dark"); never a verdict or advice.
-   The start point is read in `alpha.application.daylight` and never leaves
    it; only times are reported (checked by a test).
-   The note says what the numbers are not: mountains can hide the sun
    earlier, a summit sees it longer, and it gets dark earlier in a forest
    or a valley.

## Consequences

-   Report format 33 (`daylight`, `points[].light`).
-   No new dependency, no network, no stored data.
