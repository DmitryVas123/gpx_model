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

### Phase 15 --- Repeated routes, pacing, round trips, and planning (done)

- [x] **15.1 Same line, by shape** (Automatic Repeated Route Detection, ADR-032)
- [x] **15.2 Pacing by terrain and along the way** (Segment-Level Pacing Analysis, ADR-033)
- [x] **15.5 Same way back** for a one-way plan (stored on the plan)
- [x] **15.6 Another plan as the way back** (chosen by the user)
- [x] **15.7 Winter conditions (snow or ice) as a descriptive context factor** (ADR-030 gates)
- [x] **15.8 Start time:** estimated clock times and the end of the hike
- [x] **15.9 Daylight on the plan:** sunrise and sunset for the plan's start point and a chosen date, shown next to the estimated end ("end about 16:20, sunset 16:45"). Can be also marked in timeline.
- [x] **15.10 Plans against activities**: Plan against activity, per section.
- [x] **15.11 Elevation along the way for clothing and water planning**: The highest point, the time spent above, say, 2,000 m, and long stretches without much descent. This only uses existing data.
- [x] **15.12 UX-Session**: Test for planning section of site. Check for overloading of GUI. Then confirmation of end of phase 15 after fixes.

### Phase 16 --- Page fixes, climb performance, FIT import (done)

- [x] **16.1 Page fixes from the reviews:** phone layout (details first, list as a drawer), German map and screen-reader labels, Compare's hint with time differences, where a walk started on the line, shorter sheet notes
- [x] **16.2 The same climb, by shape** (any activity, ADR-040)
- [x] **16.3 Climb performance:** every attempt of a climb, on Map & profile and Progress
- [x] **16.4 FIT import** (synthetic fixtures first, ADR-041)
- [x] **16.5 UX review** of the changed views, then close the phase

### Phase 17 --- Release, data export, multi-day trips, activity sheet (planned)

- [x] **17.1 Release 0.3.0** of Phases 13–16: version, CHANGELOG, clean-clone install, upgrade rehearsal, tag
- [x] **17.2 Data export:** CSV of every track's metrics and notes, plus the JSON reports; no coordinates
- [x] **17.3 Trips** (ADR-042): ordered days, one file per day; per-day and total values, clock times, daylight, plan against activity
- [x] **17.4 Trips on the page:** Trips view, day table, printable trip sheet
- [x] **17.5 Activity report sheet:** one printable page per activity
- [x] **17.6 UX review** of the new views, then close the phase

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

- [x] **Climb Performance Analysis** (Phase 16.2, 16.3, ADR-040)
  - **Summary:** Time and ascent rate per climb, and the same climb across
    different hikes.
  - **Done:** `alpha climbs`, "Other walks" in the climb table of Map &
    profile, and "Climbs walked more than once" on Progress.
- [x] **Matched Activity Comparison** (Phase 15.3, ADR-034)
  - **Summary:** Side-by-side performance of activities on the same route.
  - **Done:** `alpha same-line` and "Walks of this line" on an activity's
    Overview; stretch by stretch, descriptive only.
- [x] **Exportable Activity Reports** (Phase 17.5)
  - **Summary:** One page per activity to print or save as PDF.
  - **Done:** "Printable sheet" in an activity's header (`#/sheet/ID`).
- [x] **FIT File Import** (Phase 16.4, ADR-041)
  - **Summary:** Import `.fit` files (position, elevation, time). Most
    Garmin export files are FIT.
  - **Done:** ALPHA's own reader, no library. Still open: a check with real
    FIT files (`fit_a`); FIT courses as plans; sensor data stays out.
- [x] **Where a walk started on the line** (Phase 15 UX review; done: 16.1)
  - **Summary:** In the walk comparison, say when a walk began elsewhere on
    a loop ("started at km 4.5 of this line"); mark start and end on the
    Compare map. Both reviewers could only infer it from the profile.
  - **Needs:** a new report field (the reference distance of the walk's
    first matched bin).
- [x] **Compare: "no large difference" with a large time difference** (done: 16.1)
  (Phase 15 UX review)
  - **Summary:** Compare of two walks of one loop 17 min apart in moving
    time said "Kein großer Unterschied in den verglichenen Werten". Check
    which values the hint looks at and include the moving time.
- [x] **Untranslated map and screen-reader labels** (Phase 15 UX review; done: 16.1)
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
