# Project Backlog

Updated 2026-12-09. Ideas not yet scheduled, plus what is already planned.
Phases and exit criteria are in [MVP_ROADMAP.md](MVP_ROADMAP.md).

## Planned

### Phase 13 --- Easier data, clearer feedback (done)

- [x] **13.1 Folder import and duplicate warning**
- [x] **13.2 Strava / Garmin export archives (GPX)**
- [x] **13.3 Suggested plan for an activity**
- [x] **13.4 Annotate many activities at once**, with a "not noted yet" filter
- [x] **13.5 "What is still missing" panel** and a data-quality list
- [x] **13.6 Local model (Ollama) health message**
- [x] **13.7 Repeat the independent UX review**

### Phase 14 --- Planning a hike (done)

- [x] **14.1 Timeline for a planned route** (estimated times per climb section)
- [x] **14.2 Plan against activity in Compare** (estimated next to recorded time)
- [x] **14.3 Alternative plans side by side**
- [x] **14.4 Printable plan sheet**
- [x] **14.5 Export a plan with estimated times as GPX waypoints**

### Phase 15 --- Repeated routes and pacing (done)

- [x] **15.1 Same line, by shape** (Automatic Repeated Route Detection, ADR-032)
- [x] **15.2 Pacing by terrain and along the way** (Segment-Level Pacing Analysis, ADR-033)

## High Priority

- [x] **Segment-Level Pacing Analysis** (Phase 15.2, ADR-033)
  - **Summary:** Speed and pacing breakdown along an activity (climbs,
    descents, flat parts, first against last third).
  - **Done:** `alpha pacing` and the Overview; descriptive only.
- [x] **Activities that follow a plan, on the plan's page** (Phase 15.4)
  - **Summary:** On a planned route, list the activities that seem to
    follow it (13.3 does this from the activity's side), with "Link".
  - **Done:** `alpha suggest-activities` and the plan's header on the page.
- [x] **Automatic Repeated Route Detection** (Phase 15.1, ADR-032)
  - **Summary:** Group activities that follow the same line, with or
    without a plan.
  - **Done:** "Same line, by shape" on Progress; descriptive only.

## Medium Priority

- [ ] **Climb Performance Analysis**
  - **Summary:** Time and ascent rate per climb, and the same climb across
    different hikes.
  - **Partly there:** time and m/h per climb section (UX review 2) and the
    fastest climb. Recognising the same climb needs the overlap on sections.
- [x] **Matched Activity Comparison** (Phase 15.3, ADR-034)
  - **Summary:** Side-by-side performance of activities on the same route.
  - **Done:** `alpha same-line` and "Walks of this line" on an activity's
    Overview; stretch by stretch, descriptive only.
- [ ] **Exportable Activity Reports**
  - **Summary:** One page per activity to print or save as PDF.
  - **Do together with:** the printable plan sheet (Phase 14).
- [ ] **FIT File Import**
  - **Summary:** Import `.fit` files (position, elevation, time). Most
    Garmin export files are FIT.
  - **Needs first:** a decision record (new parser library). Sensor data
    (heart rate, cadence, power) is not part of this item.
- [ ] **Where a walk started on the line** (Phase 15 UX review)
  - **Summary:** In the walk comparison, say when a walk began elsewhere on
    a loop ("started at km 4.5 of this line"); mark start and end on the
    Compare map. Both reviewers could only infer it from the profile.
  - **Needs:** a new report field (the reference distance of the walk's
    first matched bin).
- [ ] **Compare: "no large difference" with a large time difference**
  (Phase 15 UX review)
  - **Summary:** Compare of two walks of one loop 17 min apart in moving
    time said "Kein großer Unterschied in den verglichenen Werten". Check
    which values the hint looks at and include the moving time.
- [ ] **Untranslated map and screen-reader labels** (Phase 15 UX review)
  - **Summary:** On the German page, the map's "Zoom in" / "Zoom out" and
    the aria-labels "Elevation series", "Local profile", "Tracks" are
    English.
- [ ] **Backpack Weight Tracking**
  - **Summary:** Note the carried weight per activity (your value, never
    guessed).
  - **Later:** a fitted weight factor only once enough activities with
    different weights support it, as for context factors (ADR-030).

## Dropped (not feasible for now)

- **Weather Along the Route:** the weather archive has a grid of about
  11 km, too coarse to show differences along a hike, and every extra
  point would send more of the route's location to the service. The
  weather per activity (12.3) stays.
- **Training Load Overview:** "intensity" needs heart-rate or power data,
  which ALPHA does not read. The volume part (distance, ascent, time per
  month and year) is already on the Progress page.
