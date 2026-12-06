# ADR-030: Context factors from the user's notes, gated by a simulation study

**Status:** Accepted
**Date:** 2026-12-05
**Code:** `alpha.modelling.context` (`fit_context_factors`,
`ContextParams`), `personal_baseline`, `baseline_report`
(`context_factors`), `scripts/simulate_context.py`,
`scripts/synthetic_hikes.py --note`, `js/views.js`

## Context

Activities carry the user's notes: conditions and equipment (ADR-028).
The owner asked whether ALPHA can learn from them ("how much does mud
slow me down?"), first on the synthetic `dev` profile. Real data is far
from enough (7 activities, two notes). Before showing any such number,
the study had to answer how many noted activities a factor needs, how
often a note without an effect looks like one, and what notes that come
together do.

## Decision

-   **Model** (on top of model 1, ADR-016): `ln k_i = ln k + sum_j b_j
    x_ij + e_i`, where `k_i` is the activity's implied multiplier and
    `x_ij` is 1 when note `j` is set. The **context factor** is
    `exp(b_j)`: the pace with the note over the pace without it, other
    notes held equal (0.85 = 15 % slower).
-   Least squares on the fitted activities (the same effort selection as
    model 1); 95 % intervals **cluster-robust by route** (CR1), Student t
    on routes - 1. Validated by leaving one route out, against the same
    fit without notes.
-   **Gates** (`ContextParams`, from the study below): a note needs at
    least **8 activities on 5 routes**, and **5 routes without it**;
    model 1's minimum of routes applies too. Below that: "not enough
    data", with the counts. Two notes whose indicators correlate above
    **0.7** are "not identifiable" and neither gets a factor.
-   **Descriptive only:** shown in `alpha baseline`, `GET /baseline`
    (`context_factors`), and the Personal speeds page; not used in
    scenarios or explanations. A factor says what went together, not
    what caused it.
-   **Season is not a note in the fit.** It has four levels that cover
    every activity and it overlaps with snow, cold, and winter gear; the
    notes say what was there more directly.
-   **Synthetic first:** `synthetic_hikes.py --note VALUE:SHARE:FACTOR`
    gives generated hikes notes with a known effect, for the `dev`
    profile (ADR-021); everything fitted on them is labelled synthetic.

## Measurements

`scripts/simulate_context.py` (300 simulated hikers per row, seed 30):
route shapes from the owner's 5 fitted routes, day-to-day spread
sigma = 0.087 (the owner's model 1 spread), a lasting route factor
tau = 0.05 beyond DIN, true mud factor 0.85. Columns: noted activities /
routes with the note, median |error| of the factor, 95 % interval holds
the truth, interval excludes 1 ("detected").

| Noted activities / routes | Median error | Coverage | Detected |
|---|---|---|---|
| 2--5 / 2--5 | 4.3--5.3 % | 87--97 % | 33--67 % |
| 7 / 5--7 | 3.3--3.5 % | 95 % | 82--88 % |
| 10 / 7--10 | 2.6--2.9 % | 94--96 % | 95--99 % |
| 15--17 / 12--17 | 1.8--2.6 % | 92--95 % | 99--100 % |
| 28 / 20--28 | 1.7 % | 95 % | 100 % |

-   **No effect** (true 1.00, 8 to 32 noted): flagged as different from
    1 in 3--6 % of runs (the nominal 5 %); validation favoured the note in
    only 35--44 %.
-   **Notes together** (snow 0.75, microspikes 1.00, 12 each, n = 40):
    correlation 0.27 is harmless; at 0.72 coverage drops to 86--87 % and
    microspikes look like an effect in 13 %; at 0.94 coverage is
    61--64 % and microspikes look like an effect in 39 %. Hence the 0.7
    gate.
-   **Noted on only part** of the muddy hikes: 75 % gives 0.868, 50 %
    gives 0.880 (true 0.85), coverage 83 %: the factor is diluted.
-   **Noisier routes** (tau = 0.10): with 10 noted on 7 routes, detection
    falls from 95 % to 82 %; coverage stays 94--96 %.
-   **With the gates**, routes walked about 3 times and 35 % noted: 20
    activities give a factor in 38 % of runs, 30 in 84 %, 50 in all.
-   **End to end** in a synthetic profile (40 invented GPX hikes through
    import, analysis, and moving-time detection; mud on 35 % at 0.85,
    poles on 40 % at 1.00): mud x0.86 (0.82--0.91), poles x1.00
    (0.95--1.06); leave-one-route-out error 6 % with the notes, 9 %
    without.

## Alternatives considered

-   **Per-note averages of `k_i`** (like the effort groups): simple, but
    with several notes per activity each average mixes in the others.
-   **Route fixed effects** (only within-route comparisons): free of
    terrain bias, but needs the same route walked with and without a
    note, which personal data rarely has.
-   **Using factors in scenarios** ("planned with mud"): not before a real
    profile passes the gates and validation shows a gain.
-   **Lower gates** (4 activities on 3 routes): coverage 88--93 % but a
    15 % effect is detected in only 74--81 % and errors reach 10 % (p90).

## Consequences

-   Report format 24 (`context_factors` in the baseline report).
-   The owner's real profile shows "not enough data" for every note until
    about 8 noted activities on 5 routes; notes set consistently (every
    muddy hike marked) matter as much as the count.

## Amendment (Phase 15.3, 2026-12-06): snow or ice as one note

What slows a winter hike is mainly snow or ice underfoot, not the date,
and users note one or the other. In the fit, `condition:snow` and
`condition:ice` become one key, `condition:snow_or_ice` ("snow or ice";
`alpha.application.baseline.record_notes`), so hikes with either count
together towards the gates. The stored notes are unchanged. The
meteorological season stays descriptive only: a factor by calendar would
mostly measure which routes are walked in winter. Gates, the overlap check
(e.g. with microspikes), and "descriptive, not used in scenarios" are
unchanged.
