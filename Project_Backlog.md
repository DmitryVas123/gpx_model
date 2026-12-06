# Project Backlog

Updated 2026-12-06. Ideas not yet scheduled, plus what is already planned.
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

### Phase 15 --- Round trips and winter conditions

- [x] **15.1 Same way back** for a one-way plan (stored on the plan)
- [x] **15.2 Another plan as the way back** (chosen by the user)
- [x] **15.3 Winter conditions (snow or ice) as a descriptive context factor** (ADR-030 gates)
- [x] **15.4 Start time:** estimated clock times and the end of the hike
- [x] **15.5 Daylight on the plan:** sunrise and sunset for the plan's start point and a chosen date, shown next to the estimated end ("end about 16:20, sunset 16:45"). Can be also marked in timeline.
- [x] **15.6 Plans against activities**: Plan against activity, per section.
- [ ] **15.7 Elevation along the way for clothing and water planning**: The highest point, the time spent above, say, 2,000 m, and long stretches without much descent. This only uses existing data.
- [ ] **15.8 UX-Session**: Test for planning section of site. Check for overloading of GUI. Then confirmation of end of phase 15 after fixes.

## High Priority

- [ ] **Segment-Level Pacing Analysis**
  - **Summary:** Speed and pacing breakdown along an activity (climbs,
    descents, flat parts, first against last third).
  - **Possible now:** time per 50 m profile bin is already calculated.
- [ ] **Activities that follow a plan, on the plan's page**
  - **Summary:** On a planned route, list the activities that seem to
    follow it (13.3 does this from the activity's side), with "Link".
  - **From:** UX review 2.
- [ ] **Automatic Repeated Route Detection**
  - **Summary:** Group activities that follow the same line, with or
    without a plan.
  - **Possible now:** builds on the line overlap from 13.3. Today repeated
    routes need a linked plan.

## Medium Priority

- [ ] **Climb Performance Analysis**
  - **Summary:** Time and ascent rate per climb, and the same climb across
    different hikes.
  - **Partly there:** time and m/h per climb section (UX review 2) and the
    fastest climb. Recognising the same climb needs the overlap on sections.
- [ ] **Matched Activity Comparison**
  - **Summary:** Side-by-side performance of activities on the same route.
  - **Partly there:** Compare and the repeated-routes table.
  - **Depends on:** Automatic Repeated Route Detection.
- [ ] **Exportable Activity Reports**
  - **Summary:** One page per activity to print or save as PDF.
  - **Do together with:** the printable plan sheet (Phase 14).
- [ ] **FIT File Import**
  - **Summary:** Import `.fit` files (position, elevation, time). Most
    Garmin export files are FIT.
  - **Needs first:** a decision record (new parser library). Sensor data
    (heart rate, cadence, power) is not part of this item.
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
