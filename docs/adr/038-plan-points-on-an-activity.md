# ADR-038: A plan's timeline points on the activity that followed it

**Status:** Accepted
**Date:** 2026-12-06
**Code:** `alpha.domain.overlap` (`first_passes`, `Passage`,
`OverlapParams.point_distance_m`, `min_along_share`),
`alpha.domain.timing` (`cumulative_moving_s`),
`alpha.application.scenarios` (`plan_against_activity`, `PlanPointTime`),
`js/compare.js` (`planPoints`)

## Context

Phase 14.2 put the plan's estimated moving time next to the activity's
recorded one, for the whole hike. Phase 15.10 asks where the time went:
which part of the hike took longer or shorter than estimated.

The plan's timeline (14.1, with the way back of ADR-035) already has the
points worth comparing: the start, the top of each climb, the bottom of
each descent, the highest point, the turnaround, the end. The question is
where the activity was at each of them.

Options considered:

-   **Same distance along both tracks:** simple, but a recording is
    longer than the drawn line (GPS noise, detours), so the activity is
    further back at the same distance, more so as the hike goes on.
-   **Nearest activity point to each plan point:** a round trip starts and
    ends at the same place, and an out-and-back passes every point twice;
    the nearest point can be on the wrong leg.
-   **Ordered first pass (chosen):** the points are searched in order
    along the activity, each from where the previous one was passed.

## Decision

-   **Where:** `positions_at` places each timeline point on the plan
    (ADR-031). `first_passes` searches the activity in order: the first
    run of points within `point_distance_m` (100 m) of the place is the
    pass, and its nearest point is taken; the next search starts there.
-   **Round trips:** between two passes the activity must cover at least
    `min_along_share` (0.5) of the plan's distance between the two points,
    less the 100 m radius. So the end of a loop is not found at its start,
    while two plan points a few metres apart (an end that is also the
    highest point) can share one activity point. Distance along the
    activity is not counted across source-segment boundaries.
-   **Not passed:** a point without a pass is listed as "not passed"
    (no recorded time); the search for the next point goes on from the
    last pass. If the activity does not pass the plan's start, recorded
    times count from the activity's own start, and the report says so
    (`start_passed: false`).
-   **Times:** per point, the baseline estimated moving time from the
    plan's start for each estimate (DIN standard, personal speeds if
    fitted), and the recorded moving time (`cumulative_moving_s`, the same
    moving rule as `time_metrics`) and elapsed time between the two
    passes. The page shows "recorded minus estimated" in minutes beside
    each estimate; how it changes from one point to the next is the
    stretch in between.
-   **What leaves the backend:** distances along the plan, times, and the
    offset in metres; never a place.

## Consequences

-   Report format 34: `plan_against_activity.points[]`, `start_passed`,
    and `points_note`.
-   A different route between the same places still "passes" the points:
    the offset and "not passed" rows show how closely the activity
    followed the plan, and the overall note says the activity may have
    taken another line. Nothing is judged.
-   Both tunables live in `OverlapParams`; they do not change analyses, so
    `ALGORITHM_VERSION` is unchanged.
