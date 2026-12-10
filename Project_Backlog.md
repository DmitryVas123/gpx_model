# Project Backlog

Updated 2026-12-10. Ideas that are not scheduled yet, each with why and
what it needs. When an idea is scheduled, it moves to the next phase in
[MVP_ROADMAP.md](MVP_ROADMAP.md) and leaves this list; what was delivered
is in [CHANGELOG.md](CHANGELOG.md).

## Ideas

- **Backpack weight**
  - **Why:** carried weight changes pace, and it is easy to note.
  - **First step:** note the weight per activity (your value, never
    guessed), shown and filterable like the other notes.
  - **Later:** a fitted weight factor only once enough activities with
    different weights support it, as for context factors (ADR-030).
- **FIT courses as plans**
  - **Why:** routes planned in Garmin Connect arrive as FIT course files,
    not GPX.
  - **Needs:** reading the course messages in ALPHA's own FIT reader
    (ADR-041); a real course file to test with.
- **Map hillshade**
  - **Why:** relief on the offline map from the terrain tiles already
    stored (Phase 9, optional).
  - **Needs:** a browser check of the rendering and its size.

## Dropped (not feasible for now)

- **Weather Along the Route:** the weather archive has a grid of about
  11 km, too coarse to show differences along a hike, and every extra
  point would send more of the route's location to the service. The
  weather per activity (12.3) stays.
- **Training Load Overview:** "intensity" needs heart-rate or power data,
  which ALPHA does not read. The volume part (distance, ascent, time per
  month and year) is already on the Progress page.
