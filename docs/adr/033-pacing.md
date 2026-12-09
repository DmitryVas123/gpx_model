# ADR-033: Pacing by gradient band and along the way, descriptive only

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.domain.pacing`, `alpha.domain.timing.step_states`,
`alpha.application.pacing`, `alpha pacing`, `GET /tracks/{id}/pacing`,
`js/pacing.js`, `scripts/eval_pacing.py`, `scripts/synthetic_hikes.py
--fatigue`

## Context

An activity shows its totals and the elapsed time per 50 m profile bin,
but not where along the way the time went or how the pace held up. The bins
store elapsed time only, stops included (ADR-026), so a lunch break looks
like very slow walking.

The Phase 15 plan put pacing into the activity's analysis report, with a new
algorithm version. Golden files can only be regenerated where the
reference GPX files are, and nothing in the analysis needs to change, so
pacing became a report of its own, like path types (ADR-025).

## Decision

-   **Moving time per profile bin.** The moving steps of ADR-007
    (`step_states`, factored out of `time_metrics` with unchanged results)
    make a "moving clock". It is interpolated along the bins' distance axis
    per source segment, exactly as `build_profile` does with the
    timestamps. Each bin's elapsed time splits into moving and not moving
    (stops and recording gaps). The bins' moving time adds up to the
    activity's, except for points at the very end of a source segment that
    add no distance (at most a step or two).
-   **Bands:** distance, moving and not-moving time, horizontal speed, and
    vertical rate (|elevation change| per moving hour) per gradient band of
    ADR-009. No new thresholds.
-   **Parts:** `PacingParams.parts` (default 3, 2–10) equal stretches of
    distance, with bins assigned by their midpoint.
    -   Each part has its DIN 33466 standard moving time for its own
        distance, ascent, and descent. Ascent and descent come from the
        bins, scaled to the activity's totals as in the timeline
        (Phase 14.1).
    -   The part's speed factor is that time over its recorded moving time,
        the same ratio as the activity's factor (ADR-026).
-   **Last part against the first:** the ratio of their speed factors.
    Labelled descriptive. It never says why, and the word "fatigue" is used
    only to name one possible cause among several.
-   No analysis output changes. The report format is 32 and the algorithm
    version stays 0.3.0. Every value is calculated from the recording,
    carries the elevation series (DEM provenance), and contains no
    coordinates.

## Measurements (synthetic only)

`synthetic_hikes.py` gained `--fatigue F`: speed falls linearly along the
distance to `1 - F` of the start's, with the total moving time unchanged.
`scripts/eval_pacing.py` generates 40 invented loops per level (seed 3) with
local pace changes, 2–4 stops, GPS and barometer noise, and analyses them on
the recorded elevation. Each cell is the median ratio and its 10–90 % range:

| Hiker (flat, climb), threshold | F = 0 (true 1.00) | F = 0.1 (0.93) | F = 0.2 (0.86) | F = 0.3 (0.79) |
|---|---|---|---|---|
| 1.3, 1.6 (generator default), 0.3 m/s | 0.94 (0.82–1.04) | 0.90 (0.77–1.00) | 0.83 (0.76–0.89) | 0.76 (0.71–0.85) |
| 1.6, 1.3, 0.3 m/s | 0.95 (0.86–1.07) | 0.92 (0.81–1.03) | 0.86 (0.78–0.98) | 0.79 (0.73–0.88) |
| 1.0, 1.0 (DIN pace), 0.3 m/s | 0.76 (0.60–1.03) | 0.83 (0.66–1.02) | 0.76 (0.60–0.92) | 0.76 (0.58–0.84) |
| 1.0, 1.0, 0.1 m/s | 0.99 (0.91–1.12) | 0.93 (0.83–1.04) | 0.87 (0.76–0.95) | 0.77 (0.70–0.87) |

-   **Noise floor:** without any slowdown, single hikes range from about
    0.82 to 1.07. A note in the report says that a ratio in that range
    shows nothing ALPHA can tell apart from chance.
-   **A 20 % slowdown by the end** (true 0.86) gives a ratio below 0.95 in
    88–98 % of hikes for the realistic hikers.
-   **Bias of about −0.05** when the hiker's balance of flat to vertical
    speed differs from DIN's. The invented loops climb first and descend
    last, so the two thirds weigh DIN's two terms differently, and one
    standard cannot cancel the terrain. This is the misspecification of
    ADR-024, seen per part.
-   **The moving threshold matters for slow hikers.** At DIN pace on loops
    with up to 18 % mean gradient, steep climbing drops below 0.3 m/s, 16 % of
    the moving time is counted as stopped, and the climbing first third
    looks fast (median 0.76 with no slowdown). At 0.1 m/s the bias is gone.
    The threshold stays (ADR-007): on the owner's real hikes only 0–5 min of
    climbing per hike was in that band, and every part shows its
    not-moving time next to its moving time.

## Alternatives considered

-   **Moving time per bin in the analysis** (`ProfileBin.moving_s`).
    Rejected for now: it changes the analysis contract and the golden files
    for a value only pacing uses. If another feature needs it, it moves
    there with an algorithm version bump.
-   **Elapsed time per part.** Rejected: stops would dominate the
    comparison of first and last.
-   **Personal speeds for the normalisation** (the fitted flat/vertical
    model, ADR-017). This would remove the bias above, but it needs eight
    normal-effort routes, and the report would then depend on the fit.
    It is the next step if the model is fitted on real data.
-   **A "you got tired" statement or a fatigue flag.** Rejected: the
    ratio's noise floor is wide, the causes are not observable, and
    ALPHA describes, it does not judge (CLAUDE.md §1).

## Consequences

-   `alpha pacing ID [--parts N] [--elevation ...] [--json]`,
    `GET /tracks/{id}/pacing?parts=N`. An activity's Overview on the page
    shows pace by gradient and the parts along the way, with a bar per
    part's speed factor. A planned route reports `unknown_reason`.
-   `scripts/synthetic_hikes.py --fatigue F` writes hikes with a known
    slowdown (recorded in `manifest.json`).
-   The noise floor and the bias were measured on generated hikes only.
    Recheck on real activities, ideally on out-and-back routes, where the
    first and last thirds cover the same ground in opposite directions.
