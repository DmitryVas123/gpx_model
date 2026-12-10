# ADR-042: Trips of several days, as an ordered list of days

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.application.trips`, `alpha.persistence.schema`
(`trips`, `trip_days`), `alpha.report` (`trip_report`),
`alpha.api.routers.trips`, `alpha trip`

## Context

Hut-to-hut hikes are planned and walked over several days. Until Phase 17
ALPHA saw each day alone: a plan's estimate, an activity's values, but no
trip with its totals, the date of each day, or each day's plan beside its
activity.

A multi-day route reaches ALPHA in one of two ways:

-   **One file per day:** a planned route for each stage, and after the
    hike one activity per day (a watch records days separately).
-   **One long route** for the whole trip, which would have to be split
    into days at points the user chooses.

The owner plans one file per day (2026-12-09). Splitting one route needs
an editor on the map and stored split points; it is not built.

## Decision

-   **A trip is a name, an optional first date, and an ordered list of
    days.** Each day has a planned route, an activity, or both, and an
    optional start time. Positions are 1, 2, … without gaps; inserting,
    moving, and removing renumber them.
-   **Storage:** two new tables, `trips` and `trip_days` (schema 8, an
    additive upgrade after a backup, as for schema 7). A day refers to its
    tracks; it never copies them. Deleting a track empties its slot
    (`ON DELETE SET NULL`), and the day stays so the order is kept;
    deleting a trip keeps its tracks.
-   **Checked on entry:** a day's plan has the kind `planned` and its
    activity the kind `activity`; a day needs at least one; a start time
    lies within one day. A track may be in several trips and on several
    days.
-   **One set of assumptions for every day:** the DIN 33466 standard, or
    the fitted personal speeds (the same fit for every day). Without a fit,
    personal speeds are an error, never the standard instead (ADR-019).
-   **Each day is estimated on its own**, exactly as the plan alone
    (`estimate_duration` or `estimate_personal`; a test compares them).
    Tiredness or recovery from earlier days is not modelled: there are no
    data for it (ADR-024 found no length trend yet), and the report says
    so.
-   **Dates and daylight:** day n is on the first date plus n − 1 days.
    Daylight is computed at each day's plan start on that date (ADR-037),
    and the end of each scenario is labelled day, dusk, or dark. Without a
    first date there are no dates and no daylight.
-   **Plan against activity per day:** the activity's recorded values, the
    recorded moving time minus the baseline estimate, and whether the
    activity is linked to the day's plan.
-   **Totals** add up the days that have each value and say how many days
    that is (`{"value": …, "days": n}`); a day without an estimate (no
    usable elevation, or no stored DEM series) names the reason instead of
    being left out silently.

## Consequences

-   `alpha trip list|create|show|edit|delete|add|day|move|remove`;
    `GET/POST /trips`, `GET/PATCH/DELETE /trips/{id}`,
    `POST /trips/{id}/days`, `PATCH/DELETE /trips/{id}/days/{n}`,
    `POST /trips/{id}/days/{n}/move?to=`. Report format 41.
-   The page (17.4) shows trips from the same report.
-   No coordinates in the trip report: only distances, times, and the
    daylight times.

## Not decided here

-   Splitting one long route into days.
-   A fatigue term across days, only if data show one (ADR-024).
-   Huts, accommodation, or water sources: not ALPHA's data.
