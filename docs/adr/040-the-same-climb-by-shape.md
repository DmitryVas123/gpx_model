# ADR-040: The same climb on different activities, by shape

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.domain.same_climb`, `alpha.domain.route_groups`
(`pair_scores`, `complete_linkage`), `alpha.domain.climb_performance`,
`alpha.application.climbs`, `alpha.application.progress`
(`repeated_climbs`), `alpha climbs`, `GET /tracks/{id}/climbs`,
`js/climbs.js`, `scripts/eval_same_climb.py`

## Context

Phase 16.3 shows every time a climb was walked up, so ALPHA must
recognise the same climb on different hikes. Same-line groups (ADR-032)
match whole activities. A climb, though, is often part of different
routes: one hike comes up from the valley on one side and leaves the
summit on the other, another comes up the same way and goes back down it.
The whole hikes share only part of their lines, so ADR-032 does not group
them.

Climb sections (DATA_MODEL.md §5.5) already mark where each activity
climbs: a run of profile bins of at least 8 % with a net gain of at least
50 m.

## Decision

-   **A climb line:** every uphill climb section is cut out of its track
    as its own line. The cut runs from the last point at or before the
    section's start to the first point at or after its end, along the
    jitter-filtered distance of the profile. Source segments are kept, so
    nothing is joined across a recording gap. Only uphill sections are
    used; a descent is not a climb walked.
-   **The same climb:** two climb lines match when each follows the other
    by at least **0.8** (the `overlap` of Phase 13.3, both ways, 50 m reach,
    25 m samples: `RouteGroupParams`, as ADR-032). A short climb therefore
    never matches a long climb that it is only part of.
-   **Direction:** a pair is refused only when `same_direction` says the two
    lines are walked opposite ways. Both are uphill sections, so the
    elevation already sets the direction. The check only catches a pair
    whose elevations disagree. "Unclear" is accepted: a climb with tight
    switchbacks runs along itself, which makes its direction unclear.
-   **Groups: complete linkage**, as ADR-032. Every member matches every
    other member. A climb walked twice on one activity (a lap) counts
    twice.
-   **Any activity**, linked to a plan or not. Nothing is stored. The groups
    are computed on demand from the stored tracks and their analyses, so
    they follow the chosen elevation series and analysis parameters.
-   **Only identifiers leave the module:** track IDs, the climb's index in
    the analysis, and shares. Coordinates never do (ADR-022).

## Measurements (synthetic only)

`scripts/eval_same_climb.py` generates winding climbs of 1–2.5 km at
12–30 %, each on its own invented hill (no personal data). Every hike gets
its own GPS noise (~3 m, correlated over ~5 min) and barometer noise, and is
analysed like an activity. All the uphill sections are then grouped
together.

-   **The same climb:** route A twice, and route B, which comes from
    another side and leaves another way.
-   **Not the same climb:**
    -   route A reversed: down the climb, up its descent;
    -   the upper half only;
    -   the lowest 70 %, then off on the flat;
    -   a parallel climb 120 m away;
    -   a steep 500 m side path that joins a quarter of the way up.

There are 12 climbs and 96 hikes per seed, over seeds 1 and 2. Every hike
of the same climb gave exactly one uphill section.

| `min_share` | Recall | Precision | Lowest 70 % grouped | Side path grouped |
|---|---|---|---|---|
| 0.6 | 1.000, 1.000 | 0.500, 0.500 | 3, 2 of 12 | 9, 10 of 12 |
| 0.7 | 1.000, 1.000 | 0.500, 0.522 | 3, 2 of 12 | 9, 9 of 12 |
| 0.8 | 1.000, 1.000 | 1.000, 1.000 | 0, 0 | 0, 0 |
| 0.9 | 1.000, 1.000 | 1.000, 1.000 | 0, 0 | 0, 0 |

-   No threshold grouped the reversed route, the upper half or the
    parallel climb.
-   0.8 is the lowest threshold with no false match. It is also ADR-032's
    value, so "the same line" and "the same climb" mean the same share.
-   **Time:** with 480 climb lines (60 hills), the grouping took 6.2 s at
    first. Most of that went into complete linkage, which compared every
    pair of groups on every merge. Two changes brought it to 0.8 s:
    -   `complete_linkage` now looks only at groups joined by a match. A
        property test with ties checks that the result equals the old one.
    -   `pair_scores` skips pairs whose grid boxes are more than one cell
        apart before the share bound.

    Neither change alters a result: `scripts/eval_route_groups.py` gives
    ADR-032's numbers.

### The noise floor of one climb (Phase 16.3)

The hikes are timed by the DIN 33466 pace of the synthetic hikes (ADR-021),
with its local pace noise, and the same hiker every time. Moving time on
the climb, other walks over route A, 10–90 %:

| Seed (40 climbs) | Median | 10–90 % |
|---|---|---|
| 1 | 0.991 | 0.909–1.081 |
| 2 | 1.016 | 0.934–1.111 |
| 3 | 1.000 | 0.915–1.073 |
| 4 | 0.997 | 0.917–1.087 |

`CLIMB_CHANCE` = (0.91, 1.10) spans these. It is close to the five
stretches of ADR-034 (0.90–1.12), as a climb is about as long as a
stretch. A walk outside the range is marked "beyond chance". It is not a
finding about fitness, as real days vary more than this noise model.

## Limitation

A climb section's start and end depend on the terrain around it. A route
that comes up a steep side path has a climb section that includes the side
path, so it is not the same climb as the full one (the side-path case
above), even though the two share three quarters of the climb. ALPHA
matches whole climb sections; it does not find the shared part of two
sections. This keeps "every time it was walked up" comparable: the same
start, the same end, and the same gain.

## Alternatives considered

-   **Matching within same-line groups only.** Simpler, but it misses the
    common case of one climb on different routes. The user chose shape on
    any activity.
-   **Climbs the user names.** More control, more clicks; left for later if
    matching by shape proves too strict on real data.
-   **The shared part of two climb sections.** Matching a sub-line would
    find the side-path case, but then the climbs compared would have
    different lengths and gains. Times on them could not be compared
    without cutting both again to the shared part. Rejected for now.
-   **0.6 or 0.7.** Rejected: they group the side path and the lowest 70 %
    with the full climb.

## Consequences

-   Phase 16.3 shows every walk up a climb: `alpha climbs ID`, `GET
    /tracks/{id}/climbs` (report format 38), the climb table of Map &
    profile ("Other walks", with the walks folded under it), and "Climbs
    walked more than once" on Progress (`repeated_climbs[]`). Moving time
    on a climb is the pacing clock (ADR-033); the speed factor is DIN
    33466 for the climb's terrain.
-   `complete_linkage` and `pair_scores` are faster for same-line groups
    too, with the same results.
-   The threshold is **provisional**: it was checked on synthetic climbs
    only. Recheck it with real repeated climbs, especially climbs recorded
    with a noisy barometer, where a climb section can split or end early.
