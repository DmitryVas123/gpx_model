# ADR-024: Personal speed models under model misspecification

**Status:** Accepted; proposals 1 and 2 implemented (2026-11-28)
**Date:** 2026-11-28
**Code:** `scripts/simulate_misspecification.py`
**Issue:** #2

## Context

The first simulation study (ADR-021) generated moving times with DIN
33466 itself, the model that ALPHA fits. It showed parameter recovery and
interval coverage under ideal conditions. Issue #2 pointed out that this
overstates how well the models generalise: real hiking need not follow
DIN 33466. The goal is to find the conditions under which the personal
speeds become unreliable, not to make the models look better.

## Decision

A second study fits ALPHA's unchanged models 1 and 2 (ADR-016, ADR-017)
to hikers whose true moving times come from *other* time models:

| Scenario | True moving time |
|---|---|
| `din` | DIN 33466 × 1/1.45 (control) |
| `tobler` | Tobler's hiking function, 6·exp(−3.5·\|g + 0.05\|) km/h, per section |
| `naismith` | 5 km/h on the distance **plus** 600 m/h of ascent (additive, no max/min rule) |
| `langmuir` | Naismith; per 300 m of descent −10 min on 5–12° slopes, +10 min on steeper ones |
| `fatigue` | DIN, 5 % slower per hour beyond 3 h |
| `asymmetric` | DIN with separate factors: flat ×1.3, up ×1.7, down ×1.0 (model 2 shares one vertical factor) |
| `heavy-tail` | DIN; Student-t (3 df) day-to-day noise and 5 % of days 30 % slower |

**Set-up:**

-   **Routes:** variants of the owner's 5 fitted route shapes, each with
    a synthetic profile of 1–3 climbs and descents at 8–35 % gradient and
    flat remainder.
-   **Day-to-day spread:** the owner's σ = 0.087.
-   **Grid:** 8, 12, or 20 routes, mixed "similar" or "+2 steep", with
    200 hikers per row.
-   **Test routes:** new typical, steep, flat, and long (×2) routes.

**Measured per row:**

-   recovery against the *pseudo-true* DIN factors (the best DIN fit to
    300 noise-free routes of that hiker);
-   prediction error and bias on the test routes, for the model a
    scenario would choose;
-   coverage of the 95 % range for a new hike;
-   leave-one-route-out (LOO) error against the real error on new noisy
    hikes;
-   how often model 2 is fitted, not identifiable, or chosen;
-   a residual trend check: Spearman |ρ| > 1.96/√(n−1) between each hike's
    implied factor and either the vertical/horizontal mix or the route
    length ("rejection").

## Evidence (200 hikers per row; selected rows)

| Scenario | Routes, mix | Typical | Steep | Long | Bias steep / long | Coverage | LOO / real | Flag mix / length |
|---|---|---|---|---|---|---|---|---|
| din (control) | 8 similar | 2.3 % | 2.7 % | 2.3 % | +0.3 / +0.1 % | 94 % | 6.2 / 6.5 % | 4 / 4 % |
| din | 20 similar | 1.5 % | 1.8 % | 1.5 % | +0.1 / +0.2 % | 94 % | 5.6 / 6.2 % | 4 / 7 % |
| tobler | 8 similar | 4.9 % | 11.1 % | 4.2 % | +0.8 / −0.6 % | 90 % | 6.8 / 8.8 % | 27 / 10 % |
| tobler | 20 +2 steep | 3.1 % | 6.6 % | 3.3 % | +0.1 / −2.2 % | 93 % | 6.7 / 7.4 % | 92 / 29 % |
| naismith | 8 similar | 3.9 % | **19.4 %** | 3.9 % | **+18.8** / −0.8 % | 85 % | 6.6 / 9.0 % | 20 / 7 % |
| naismith | 8 +2 steep | 4.6 % | 9.3 % | 4.5 % | +5.6 / −1.7 % | 92 % | 7.7 / 8.3 % | 49 / 10 % |
| langmuir | 8 similar | 6.9 % | 17.9 % | 6.5 % | +15.4 / −2.3 % | 87 % | 7.6 / 10.3 % | 16 / 4 % |
| fatigue | 8 similar | 5.5 % | 6.6 % | **16.0 %** | −0.4 / **−16.0** % | 87 % | 7.2 / 8.1 % | 4 / 18 % |
| fatigue | 20 similar | 5.1 % | 5.8 % | 13.6 % | −0.5 / −13.6 % | 87 % | 7.0 / 7.8 % | 12 / 72 % |
| asymmetric | 8 similar | 2.5 % | 3.5 % | 2.5 % | +0.6 / −0.1 % | 93 % | 6.1 / 6.6 % | 4 / 2 % |
| heavy-tail | 8 similar | 2.6 % | 2.9 % | 2.6 % | +1.3 / +1.4 % | 92 % | 5.0 / 5.1 % | 4 / 4 % |

Model 2 was fitted in 98–100 % of runs in every scenario, and "not
identifiable" occurred in at most 2 %. The full table is printed by
`python scripts/simulate_misspecification.py --reps 200` (22 min).

**Findings:**

1.  **The control behaves as designed.**
    -   Coverage is 94 % against a nominal 95 %.
    -   The residual checks flag 4–8 % of runs, close to the nominal 5 %.
    -   LOO is honest: 5.6–6.2 % against 6.2–6.5 % on new hikes.
2.  **The main failure is extrapolating to steep routes.**
    -   When steepness affects time differently from DIN (Naismith,
        Langmuir, Tobler) and the fitted routes are all similar, steep
        routes are mispredicted by 11–19 %.
    -   Under the additive models this is a systematic bias of +15 to
        +19 %: predictions are too slow.
    -   The owner's routes are dominated by distance (DIN vertical /
        horizontal 0.02–1.19), so this is their realistic risk.
    -   Two steep routes among 8 halve it, to 9 % (Naismith). That
        confirms ADR-021's advice: record steep routes.
3.  **Fatigue is invisible to both models.**
    -   Routes twice as long are predicted 13–16 % too fast.
    -   More routes do not help, because neither model has a term for
        duration.
    -   It is the only scenario whose bias does not shrink with data.
4.  **The 95 % range is too narrow under misspecification:** 85–90 %
    with similar routes, 91–94 % with steep ones in the fit.
    -   The range reflects day-to-day variation only. Model error comes
        on top.
5.  **LOO is mildly optimistic under misspecification:** 0.5–2.7
    percentage points below the real error. It stays a usable warning:
    the scenarios where it is most optimistic are those with the largest
    real errors.
6.  **Separate up and down factors and heavy tails cost little here.**
    -   On loops, ascent ≈ descent, so one shared vertical factor absorbs
        the asymmetry. This would show on one-way routes, which the test
        set does not cover.
    -   Heavy tails cost about 1.5 % of bias (slow days pull the fit) and
        a few points of coverage.
7.  **The residual checks detect misspecification, but late.**
    -   The mix check catches the steepness models in 16–49 % of runs at
        8 routes and 56–92 % at 20.
    -   The length check catches fatigue in 18 % at 8 routes and 72 % at
        20.
    -   At the current gate (8 routes for model 2) most misspecification
        goes unflagged.

## Consequences

-   The models are not changed by this study. Its job was to locate the
    failure conditions. The gates (ADR-016, ADR-017) stay.
-   **Proposals:**
    1.  **Implemented.** The residual trend checks are in the baseline
        report as a descriptive diagnostic: `diagnostics.trends`, the
        `alpha baseline` text, and an explanation caveat when flagged.
        They cost nothing and run at about 5 % false alarms
        (`BaselineParams.trend_z = 1.96`).
    2.  **Implemented.** Personal scenarios flag a route that is steeper
        than every fitted route, or more than 1.5× longer
        (`extrapolation_length_factor`):
        -   `personal.extrapolation` in the JSON;
        -   an uncertainty note;
        -   an explanation caveat.

        Estimates themselves are unchanged.
    3.  **Open.** Consider a duration (fatigue) term only if real long
        hikes show a length trend. It needs long normal-effort hikes,
        validated like ADR-017.
-   **On the owner's data (2026-11-28):**
    -   With 5 routes, the trend checks flag only above |ρ| = 0.98. The
        observed ρ is +0.60 for both steepness and length, so there is no
        clear trend yet. Five routes are too few to tell.
    -   Activities A and B are steeper than every fitted route (climbing
        share 1.22 and 2.22 against at most 1.19), so their personal
        estimates now carry the extrapolation note. They are hard efforts
        and not in the fit themselves.
-   ADR-021's advice is confirmed and sharpened. Steep routes at normal
    effort are the most useful recordings, and long ones are the second
    most useful, because they are the only way to see fatigue.
-   Limits of the study: the test routes are loops, so up/down asymmetry
    on one-way routes is not tested. The section profiles are synthetic.
    GPS and moving-time detection are not simulated here (ADR-021 covers
    them).
