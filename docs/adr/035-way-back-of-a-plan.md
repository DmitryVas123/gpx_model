# ADR-035: The way back of a planned route

**Status:** Accepted
**Date:** 2026-12-06
**Code:** `alpha.domain.route` (`there_and_back`, `with_way_back`),
`alpha.application.tracks` (`track_for_analysis`, `route_info`,
`edit_track`), `plan_returns` table, `alpha edit --return`,
`PATCH /tracks/{id}`, `js/route.js`

## Context

Many planned routes go one way only: up to a summit or a hut. The hike
ends back at the start, so an estimate of the plan alone covers about half
of it. Users asked for the way back to be included.

Options considered:

-   **ALPHA routes a way back** on the OpenStreetMap paths (15.x idea):
    rejected. Choosing a way is navigation (PROJECT_VISION.md), and a
    computed way would suggest that it is passable, while ALPHA
    deliberately stores no difficulty tags (ADR-025). It would also be a
    large feature on data ALPHA only reads for path types.
-   **A switch per view** (scenarios, sheet, export): the plan stays one
    way everywhere else, so Compare with a recorded round trip and the
    overview would disagree with the estimate.
-   **A new combined plan** (a copy of the points): duplicates stored
    points and leaves two plans to keep in step.
-   **A setting stored on the plan** (chosen): the same way reversed, or
    another planned route the user chose; switchable off.

## Decision

-   **What the user sets:** `ReturnWay` `same` or `plan` (with the second
    plan's id), in `plan_returns` (schema 7, an additive upgrade). Only for
    planned routes; the second plan must be planned too.
-   **One seam:** `track_for_analysis` returns the route followed by its way
    back, with the analysis's elevation series for both legs (no fallback:
    a DEM series needs a DEM profile of both). Everything built on the
    analysis (summary, profile, climb sections, paths, scenarios and their
    timeline, Compare, alternatives, the sheet, the GPX export, the map's
    geometry) covers the whole hike without code of its own.
-   **Joining:**
    -   same way: the reversed points follow without repeating the
        turnaround, and the last source segment continues through it, so
        the elevation hysteresis does not restart at the top. Reversing
        swaps ascent and descent (a tested invariant), so the round trip
        is exact, not an approximation;
    -   another plan: its points follow as new source segments, so the gap
        between the plans is never counted as distance or elevation change
        (CLAUDE.md §5). It is reversed when its end lies nearer the
        route's end than its start, and the page says so. A gap above
        1000 m is refused when the setting is made: the estimate would
        leave out part of the hike.
-   **Visible:** the overview shows the round trip, with each leg's own
    values on a line below; the timeline has `turnaround` and, when the end
    lies within 200 m of the start, `back` ("Back at the start"); a
    one-way plan whose end is more than 500 m from its start gets a hint
    to choose a way back.
-   **Caches:** analyses of the plan are dropped when the setting changes,
    and with those of the second plan (e.g. a new elevation source). A
    track that stops being a plan loses its way back, and so do plans
    coming back by it; deleting the second plan's file removes the way
    back (cascade) and the plan's cached analyses.

## Consequences

-   The stored points of both plans are never changed; switching the way
    back off gives the one-way values again.
-   Report format 31 (`return_way`, `return_track_id`, `route`, the new
    timeline kinds); schema 7. The algorithm is unchanged, so the golden
    outputs differ only in `format_version`.
-   The track list's distance and ascent of a plan with a way back are the
    round trip's, as on its page.
-   Plan suggestions for an activity (Phase 13.3) still compare the
    activity with the stored line of each plan.
-   Season and conditions do not enter the estimate; a descriptive winter
    conditions factor is Phase 15.7 (ADR-030 gates).
