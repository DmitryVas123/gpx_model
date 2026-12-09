# ADR-032: Repeated routes by shape, descriptive only

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.domain.route_groups`, `alpha.domain.overlap`
(`same_direction`, `sample_positions`), `alpha.application.progress`,
`alpha progress`, `GET /progress`, `js/progress.js` (`sameLine`),
`scripts/eval_route_groups.py`

## Context

Repeated routes on the Progress page come only from activities linked to
the same planned route (ADR-026). Most recorded hikes have no plan, so a
route walked five times shows up as five unrelated activities. ADR-026
deferred grouping by shape because it needs its own thresholds and
validation, and because the progress view and the personal models must
not disagree on what a route is.

Phase 13.3 added `domain.overlap`: the share of one line within 50 m of
another, both ways, ignoring direction. Plan suggestions use it with a
minimum share of 0.6.

## Decision

-   **Match:** two activities follow the same line when each follows the
    other by at least `RouteGroupParams.min_share` = **0.8** (the smaller of
    the two `overlap` shares). Reach and sample spacing are the same as for
    plan suggestions (50 m, 25 m).
-   **Groups: complete linkage.** Every member matches every other member.
    Groups grow by merging the pair whose weakest match is the strongest,
    with ties going to the lower track IDs, until no pair reaches
    `min_share`. A chain A ~ B ~ C never joins A and C on its own. The
    result does not depend on the order of the activities.
-   **Direction**, relative to the group's first activity by date:
    -   Each shared sample takes the position of its nearest sample on the
        reference line. If at least `direction_share` = 0.7 of the steps
        between those positions go one way (and there are at least 4
        steps), the walk is `same` or `reversed`; otherwise it is `unclear`.
    -   A loop started elsewhere wraps once, which costs one step.
    -   A reference line that runs along itself for more than 30 % of its
        length (an out-and-back) is `unclear`, as either direction fits.
-   **Fast skip:** before the exact overlap, each line's samples are put
    into grid cells `max_distance_m + sample_spacing_m` wide. The share
    of a's samples whose cell lies within one cell of b's gives an upper
    bound on a's share, and pairs whose bound is below `min_share` are
    skipped. Because the bound never underestimates, the skip changes no
    result (a property test checks this at four latitudes).
-   **Descriptive only.** The groups appear as `same_line_routes` in the
    progress report (format 31), labelled `calculated`. They do **not**
    change the route grouping of the personal models (still the linked
    plan, ADR-016) or the plan-based repeated routes. Nothing is linked
    automatically.
-   `RouteGroupParams` is separate from `AnalysisParams`, as grouping
    compares analyses without changing them (like `ProgressParams`).

## Measurements (synthetic only)

`scripts/eval_route_groups.py` uses invented loops (no personal data) that
all start from the same point, so different loops share their first and
last kilometres. Each loop is walked nine ways, each walk with its own GPS
noise:

-   the same route: original twice, reversed, flatter, and started a
    third of the way in;
-   a different route: stretched by 30 %, shrunk by 15 %, one way up to
    the high point, and a detour with a third of the loop on a parallel
    line 300 m away.

There are 12 loops and 108 walks per seed, over seeds 1 and 2:

| `min_share` | Recall | Detours grouped | Directions wrong | Pairs counted false |
|---|---|---|---|---|
| 0.6 | 1.000 | 12/12, 12/12 | 10, 11 | 72, 73 |
| 0.7 | 1.000 | 0, 0 | 0, 0 | 10, 10 |
| 0.8 | 1.000 | 0, 0 | 0, 0 | 10, 10 |
| 0.9 | 1.000 | 0, 0 | 0, 0 | 5, 5 |

-   Every pair counted false at 0.7 or above is a shrunk or stretched loop
    that traces *another* loop almost exactly: their noise-free lines
    overlap 0.87–1.00. Grouping them is correct by shape. Measured against
    the lines themselves, there was no false match.
-   0.8 is chosen over 0.7 for its margin over the detour: a hike that
    shares two thirds of its line is a different route here. 0.9 risks
    splitting real repeats recorded with worse GPS, which this noise model
    does not test.
-   With grid skipping, the 108 heavily overlapping walks group in 4–6 s on
    a laptop, against 93 s before. Real activities overlap far less, and
    the 16-walk test profile takes about 1 s for the whole progress report.

## Alternatives considered

-   **Connected components** (any chain of matches). Rejected: it chains
    a loop, its variant with a detour, and the detour's own loop into one
    "route".
-   **The plan-suggestion share (0.6).** Rejected: it groups the detour
    with the original on every loop, and 10–11 directions were wrong
    because of those false members.
-   **Fréchet or dynamic time warping distance.** Not needed so far: the
    shares are already measured both ways, are cheap, and give the same
    answer for both directions and for loops started anywhere.
-   **Using the groups in the fit** (as route groups for ADR-016). Rejected
    for now: the fit's route grouping is the user's link. If groups by
    shape prove reliable on real data, a suggestion to link (as in
    Phase 13.3) is the next step, not silent use.

## Consequences

-   Report format 31: `params` gains `same_line_min_share` and
    `same_line_max_distance_m`, and there is a new `same_line_routes[]`
    section. The algorithm version is unchanged.
-   `alpha progress` prints the groups, and the page's Progress view shows
    them with the direction and the plan each activity is linked to.
-   `scripts/synthetic_hikes.py --invented --variants original,reversed,...`
    walks each invented loop several ways, so a synthetic profile has
    repeats to show.
-   The thresholds are **provisional**: they were checked on synthetic
    walks only. Recheck with real repeated hikes, especially routes with
    long out-and-back parts and walks recorded on different devices.
