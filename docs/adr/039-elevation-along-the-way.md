# ADR-039: Elevation along the way: height bands and climbing stretches

**Status:** Accepted
**Date:** 2026-12-06
**Code:** `alpha.domain.heights` (`HeightParams`, `height_profile`),
`alpha.domain.scenarios` (`heights`, `ScenarioResult.heights`),
`alpha.report` (`heights_report`), `js/scenarios.js` (`heightsBlock`),
`js/sheet.js`

## Context

Phase 15.11 helps plan clothing and water: how long the hike stays high,
and where it climbs for a long time without a break downhill. Everything
needed is in the analysis already (the 50 m profile bins) and in the
scenario method (the timeline's moving time up to each point, 14.1).

Options considered for the heights:

-   **Time above one threshold the user types** ("above 2,000 m"): one
    more input on a page that already has several (15.12 checks for
    crowding).
-   **Bands relative to the route** (lowest third, middle, top): the edges
    would be odd numbers that change from route to route.
-   **Fixed 500 m bands** (chosen, the user's choice): the edges are
    whole numbers on every map, and "time above 2,000 m" is the sum of the
    bands above it.

## Decision

-   **Bands:** edges at whole multiples of `band_m` (500 m), highest
    first, only the bands the route enters. Per band the distance (bins
    scaled to the route's distance, as the timeline) and the estimated
    moving time, baseline scenario, no breaks.
-   **Time per bin:** the method's moving time up to the bin's end minus
    up to its start, with the same scaled inputs as the timeline. DIN
    33466 is not additive (max + min / 2), so this difference is the only
    split that adds up to the scenario's moving time.
-   **A bin across a band edge** is split in proportion to its elevation
    change (linear within the 50 m bin); a flat bin on an edge belongs to
    the upper band.
-   **Climbing stretches:** from a low point to a high point of the
    profile, ending where the elevation falls more than `stretch_drop_m`
    (50 m) below the highest point so far ("a real descent"); smaller dips
    stay inside and are reported as the stretch's descent. Listed when the
    net gain is at least `stretch_min_gain_m` (100 m); the
    `stretch_count` (3) longest by estimated moving time, in route order.
    Elevation changes are within-segment: no jump across a
    source-segment boundary counts.
-   **Which speeds:** the scenario's own assumptions (DIN, typed in, or
    fitted). The printed sheet uses your speeds when fitted and says so.
-   **Where:** a `heights` block in the scenario report (format 35); the
    Scenarios tab shows it folded, the sheet open, `alpha scenarios`
    prints it. Distances along the profile and elevations only, never a
    place.

## Consequences

-   The tunables live in `HeightParams`, recorded in the report's
    `params`; they do not change analyses, so `ALGORITHM_VERSION` is
    unchanged.
-   With a way back (ADR-035) the bands cover the whole hike.
-   The note says what this is not: nothing about weather, snow, or
    conditions at that height.
