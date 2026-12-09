# ADR-034: Walks of the same line, side by side, aligned bin by bin

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.domain.line_comparison`, `alpha.domain.route_groups.followers`,
`alpha.application.same_line`, `alpha same-line`,
`GET /tracks/{id}/same-line`, `js/same_line.js`,
`scripts/eval_line_comparison.py`

## Context

"Same line, by shape" (ADR-032) lists the activities that follow one line,
and pacing (ADR-033) shows where one activity's time went. Neither shows
*where* one walk of a line took longer than another. Comparing two
activities (`alpha compare`) lines them up by their own distance, which
drifts apart with GPS noise and detours, and fails for a walk the other way
round or one begun elsewhere on a loop.

## Decision

-   **Around one activity.** The comparison starts from an activity, the
    reference. Its members are the stored activities that follow the
    reference's line by at least 80 % both ways, within 50 m: the
    thresholds of ADR-032. Complete linkage is not used, because the
    reference is the anchor. A member of a Progress group therefore always
    appears here, and a walk that matches only the reference does too.
    Members are found on the stored lines; analyses are loaded only for
    the members.
-   **Alignment bin by bin.** Every walk's 50 m profile bins (ADR-009) are
    matched to the reference's bins, at their midpoints, by the path with
    the smallest summed distance (each distance capped at 50 m).
    -   The path never goes back, and it moves on by at most 3 reference
        bins per walk bin, so a shortcut can skip bins.
    -   It may start and end anywhere.
    -   On a loop (the reference's ends within reach of each other) it may
        pass from the last bin to the first, so a loop begun elsewhere
        fits.
    -   After a recording gap in the walk (consecutive bins far apart) it
        may resume anywhere.
-   **Direction.** Each walk is aligned against the reference and against
    the reference reversed. It is taken as reversed only when that fit is
    less than half as far off. An out-and-back fits both ways about equally
    and stays "same", so its outward leg stays on the outward stretches;
    the order in time decides. ADR-032's step-direction check says
    "unclear" for such lines; the alignment does not need it.
-   **Stretches.** The reference is cut into `stretches` equal stretches
    of distance (default 5, 2–20), with bins assigned by their midpoint as
    in ADR-033.
    -   A walk's moving and not-moving time for a bin (the moving clock of
        ADR-033) go to the stretch of its matched reference bin.
    -   Bins more than 50 m from the line go to "outside": a detour, a spur,
        or an approach from elsewhere.
-   **Per walk and stretch:**
    -   moving and not-moving time;
    -   coverage: the share of the stretch's reference bins within 50 m of
        the walk;
    -   the speed factor against the DIN 33466 standard for the stretch's
        distance, ascent, and descent in the walk's direction. For a walk
        the other way round, ascent and descent are swapped;
    -   for walks the same way, the moving time minus the reference's.
    -   Below 80 % coverage the factor and the difference are unknown,
        because a partly walked stretch is not comparable.
-   **A report of its own** (format 33). Its notes say it shows where a
    walk took longer, never why. Only distances along the reference, shares,
    and times leave the backend. Bin positions stay in the domain (ADR-022).
-   **On the page:** a button on the activity's Overview. The report reads
    every stored line, so it is not loaded with the Overview.

## Measurements (synthetic only)

`scripts/eval_line_comparison.py`: 40 invented loops (seed 5). Each loop is
walked by the generator's hiker as:

-   the reference;
-   two repeats;
-   a walk begun a third of the way in;
-   a walk the other way round;
-   a walk slowed linearly to `1 - F` by the end, with the total moving time
    unchanged.

Every walk has its own pace noise, 2–4 stops, GPS noise of about 3 m, and
barometer noise.

-   **Found and aligned:** every walk of every kind was a member, and every
    walk got the right direction. Moving time outside the line: median 0 %.
    Every stretch was covered.
-   **Time in the right stretch:** a walk's moving time per stretch against
    its own true time from the generator's schedule. The median is
    1.00–1.003 and the 10–90 % range about 0.98–1.016, the same for the
    reference, the repeats, the walks the other way round, and the slowed
    walks. The alignment adds about ±2 %.
-   **Noise floor between walks:** a repeat's moving time per stretch
    against the reference's, with no slowdown. This spread is the
    generator's pace noise between walks, not the method:

| Stretches | Median | 10–90 % |
|---|---|---|
| 3 | 1.00 | 0.92–1.08 |
| 5 (default) | 1.00 | 0.90–1.12 |
| 10 | 1.00 | 0.85–1.16 |

-   **Slowed walk:** its measured ratio against the true ratio from the
    slowdown and the terrain has a median of 1.00 and a 10–90 % range of
    0.89–1.12 at 5 stretches. Its last stretch rose above the noise
    floor's 90th percentile in 65 % of loops at F = 0.3 and in 45–52 % at
    F = 0.2. With the total moving time held equal, F = 0.2 makes the last
    of five stretches only about 10 % longer, which is inside the spread.

The default of 5 stretches is a compromise between where a difference sits
and how much of it is noise. Ten stretches locate a difference more finely,
but between walks the spread widens to ±15 %.

## Consequences

-   One stretch's difference is not a finding. The third note gives the
    synthetic noise floor. Real walks may vary more or less from day to
    day, so the floor needs a recheck on real repeats.
-   Out-and-backs and lollipops were not part of the evaluation. The unit
    tests cover an out-and-back. A lollipop walked the other way round may
    stay "same" if its stick dominates; its loop then falls outside the
    line, which the report shows.
-   The comparison is descriptive. It does not feed the personal models,
    which still group routes by the linked plan (ADR-016, ADR-026).

## Alternatives

-   **Nearest reference bin per walk bin, no path.** At crossings and on
    out-and-backs, the nearest bin is often on the wrong leg. The
    monotone path avoids this for the cost of an n × m table (about 200 ×
    200 for a 10 km hike).
-   **Complete-linkage groups of ADR-032 as members.** That ties the
    comparison to the whole set of stored activities, so adding an
    unrelated walk could remove a member. The reference is the natural
    anchor.
-   **Stretches by climb section.** Climb sections are found per walk and
    move with noise. Equal stretches of the reference are the same for
    every walk.
-   **Time differences for walks the other way round.** Climbing and
    descending the same stretch are different work. Only the speed
    factor, for the walk's own direction, compares them.
