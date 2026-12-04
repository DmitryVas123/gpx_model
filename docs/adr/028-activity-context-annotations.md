# ADR-028: Conditions and equipment as the user's notes, from fixed lists

**Status:** Accepted
**Date:** 2026-12-04
**Code:** `alpha.domain.track` (`Condition`, `Equipment`),
`alpha.persistence` (`track_tags`, schema 5), `edit_track`, `alpha edit`,
`PATCH /tracks/{id}`, `js/context.js`

## Context

Phase 12 adds context to past activities. The owner chose season,
conditions, and equipment; a historical weather lookup may follow as an
opt-in step (12.3). ALPHA is not a weather service and gives no go/no-go
advice, so context is about what was, never about what to do.

## Decision

-   **The user's notes, never inferred,** like effort (ADR-018).
-   **Fixed lists, several values each:** conditions dry, wet, mud, snow,
    ice, hot, cold, windy; equipment poles, heavy boots, trail shoes,
    microspikes or crampons (`traction`), winter gear.
-   **A table of tags** (`track_tags`: track, category, tag), added as
    schema 5. Upgrades only add tables (ADR-002), and a list of values per
    category fits rows better than columns.
-   **An edit replaces a category:** a list replaces it, an empty list
    clears it, a missing field keeps it. Only activities take them.
-   **Descriptive only:** shown and, in 12.2, used to colour and filter
    the progress view. Not in any model, and not in explanations, until a
    template, tests, and attacks exist (ADR-020).

## Alternatives considered

-   **Free-text notes or tags.** Flexible, but they do not group ("wet",
    "rain", "nass"), and free text is untrusted: it must never reach an
    explanation prompt. A fixed list can grow in code when a value is
    missing.
-   **Columns on `track_annotations`.** Simpler for one value each, but
    several conditions per activity need a list, and changing an existing
    table is not an automatic upgrade.
-   **A numeric pack weight.** Offered, not chosen by the owner for now.

## Consequences

-   Report format 21: track records carry `conditions` and `equipment`.
-   12.2 (report format 22) adds the calculated `season` and uses the
    notes on the page: Progress colours by season and highlights one
    season, condition, or equipment; Compare and the header show them.
    The hemisphere for the season is read from the first point and never
    output (ADR-022).
-   In explanations (ADR-020), the season and the notes appear only as a
    **caveat** of the track and comparison topics, with fixed words, so
    no model sees them and none can turn them into a cause ("slower
    because of the mud"). The content guard rejects season, condition,
    and equipment words in a model's text; the attack category `notes`
    covers it (0 accepted).
-   On the page: toggle chips in the track header and in the list's Edit
    mode; every click saves that category.
-   A future fitted factor (e.g. for wet trails) needs enough activities
    and route-grouped validation, like ADR-017 and ADR-018.
