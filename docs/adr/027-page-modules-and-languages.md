# ADR-027: The page as plain ES modules, with English and German texts

**Status:** Accepted
**Date:** 2026-11-29
**Code:** `api/static/index.html`, `app.css`, `js/*.js`, `map.js`,
`alpha.api.app` (caching of page files)

## Context

Phase 11 rebuilt the local page. The owner found too much scrolling and
things hard to find, and asked for a list + detail layout, a progress
view, English and German, and more pictures of the numbers. The old page
was one 900-line `index.html` with inline JavaScript.

The page's rules stayed: data inserted as text only, nothing loaded from
the internet, map libraries vendored and pinned (ADR-022).

## Decision

-   **Plain ES modules, no framework, no build step.**
    -   `index.html` is a shell; `app.css` holds styles and colour tokens
        for light and dark mode; 16 modules in `js/` each own one part
        (router, state, list, details, charts, translations, …).
    -   The browser loads them as they are; there is no npm, bundler, or
        compile step, and nothing to update outside ALPHA's own files.
-   **An address per view:** `#/track/ID/TAB`, `#/compare/A/B`,
    `#/progress`, `#/speeds`. Reload, back, and bookmarks work without a
    server-side router.
-   **Texts:** every text goes through `t(english, {placeholders})`; the
    English text is the key.
    -   German lives in `js/i18n-de.js`. A test extracts every key the
        page uses (literal calls, an explicit list of keys passed through
        variables, and `data-i18n` texts) and requires a German entry
        with the same placeholders, and no stale entries.
    -   Numbers go through `num()`: decimal commas in German, never
        thousands separators.
    -   The choice is kept in the browser; `?lang=de` sets it.
    -   ALPHA's own notes, warnings, and caveats come from the server and
        stay English. Explanations ask the local model for the page
        language; templates stay English (they are what is validated).
-   **Pictures, not new numbers:** charts are SVG drawn from values the
    reports already contain; the page computes only widths (value /
    total) and positions.
-   **Caching:** the server sends `Cache-Control: no-cache` for the page
    and its own files, so an update never runs stale modules; vendored
    files keep normal caching.

## Alternatives considered

-   **A small framework, vendored** (Preact, Lit). Nicer components, but
    one more dependency to audit and pin for a page of this size.
-   **A framework with a build step** (Svelte or React with Vite). The
    most comfortable for large UIs, but it adds a Node toolchain to the
    project and CI, and a compiled bundle that is harder to audit for the
    page's rules.
-   **Translation keys as identifiers** (`detail.overview.title`). Stable
    across English rewordings, but the code becomes harder to read, and
    the test above already catches a changed English text without a
    German one.
-   **Translating server texts now.** It touches every report; deferred
    until the owner asks.

## Consequences

-   Checks for the page, all without a browser: Node parses every module;
    every relative import and imported name exists; every colour token is
    defined in both themes; nothing is loaded from outside; German is
    complete.
-   Behaviour (clicks, drag and drop, keys) is checked by the owner in
    the browser, and by headless Edge screenshots during development.
-   Adding a text means adding its German entry, or the tests fail.
