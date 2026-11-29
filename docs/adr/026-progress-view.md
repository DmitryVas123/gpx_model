# ADR-026: Progress over many activities, descriptive only

**Status:** Accepted
**Date:** 2026-11-29
**Code:** `alpha.domain.progress`, `alpha.application.progress`,
`alpha progress`, `GET /progress`

## Context

Phase 11 asks what ALPHA shows across activities. The owner's main use is
tracking progress, and the chosen contents are:
-   speed over time;
-   volume per month;
-   repeated routes;
-   personal bests.

The data is small: the owner has 7 activities on 7 routes. Any line drawn
through them would be guesswork, and ALPHA labels values as observed,
calculated, estimated, or fitted.

## Decision

A progress report with observed and calculated values, plus the fitted
personal band, and no trend statement.

-   **Speed over time:** one point per activity of the types the personal
    models use (`hiking`, `walking`; `synthetic-hiking` in synthetic
    profiles).
    -   The point is the observed speed factor: the DIN 33466 moving time
        at the standard speeds divided by the recorded moving time, the
        same ratio as `implied_speed_multiplier` and `alpha baseline`.
    -   Its effort and whether the fit used it are shown with it.
    -   The band is model 1's factor and its 95 % range for one new hike
        (ADR-016), only when the model is fitted.
-   **Volume per month:** distance, ascent, and moving time per calendar
    month of the start (UTC). Unknown ascent or time is left out of the
    sum and counted, never added as 0.
-   **Repeated routes:** activities with the same route group as the
    personal models, i.e. linked to the same planned route. No geometric
    matching: it would need its own thresholds and validation, and it would
    make progress and the fit disagree on what a route is.
-   **Personal bests:** longest distance, most ascent, highest point,
    longest moving time, and the fastest ascent rate on an uphill climb
    section.
    -   The climb rate is net ascent over the time spent in the climb's
        profile bins, stops included, so it is conservative.
    -   Only climbs with at least `ProgressParams.min_climb_gain_m` (100 m)
        count: short climbs and elevation spikes give extreme rates.
    -   Ties go to the earlier activity.
-   `ProgressParams` is separate from `AnalysisParams`: progress summarises
    analyses, it does not change them (like `PathParams`, ADR-025).
-   Activities left out (other types, missing DEM elevation) are listed
    with the reason.

## Alternatives considered

-   **A trend line or "you got faster" statement.** Rejected: with fewer
    than a dozen routes the slope is noise, and route difficulty varies
    more than fitness. The existing trend check (ADR-024) answers the
    narrower question of whether the factor depends on steepness or length.
-   **Moving time on climbs** instead of elapsed time. Rejected for now:
    the bins store elapsed time only; adding moving time per bin changes the
    analysis contract for one number.
-   **Grouping repeated routes by shape.** Deferred, as above. If the owner
    starts linking activities to plans, the existing grouping covers it.

## Consequences

-   Report format 18. CLI `alpha progress [--effort] [--min-climb-gain-m]`,
    API `GET /progress`; the page's Progress view follows in step 11.4.
-   Owner's data (2026-11-29): 7 activities. After the owner set efforts on
    the page, only 2 activities on 2 routes have effort "normal", so the
    personal model is not fitted and the report shows no band, with a note
    saying why. Fastest climb: 520 m/h over 430 m of ascent.
-   Repeated routes stay empty until activities are linked to a plan.
