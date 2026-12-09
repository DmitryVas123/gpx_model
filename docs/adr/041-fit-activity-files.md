# ADR-041: FIT activity files, read by ALPHA's own minimal reader

**Status:** Accepted
**Date:** 2026-12-09
**Code:** `alpha.fit.reader`, `alpha.application.tracks` (`read_source`),
`alpha.application.archive`, `alpha.persistence.files`,
`tests/fit_writer.py`

## Context

Watches and many apps record activities as FIT files, Garmin's binary
format. Garmin's own data export contains mostly FIT files, which the
archive import (Phase 13.2) could only count. ALPHA needs from a FIT
activity what it reads from a GPX track: position, elevation and time.

There were three ways to read FIT:

-   **fitdecode**: MIT licence, pure Python, read-only. Releases are slow,
    and the last visible activity was about a year ago.
-   **garmin-fit-sdk**: Garmin's official SDK, updated with every FIT
    profile. Its licence is Garmin's own FIT SDK agreement, not an
    open-source licence.
-   **An own minimal reader**: no new dependency. The FIT protocol is
    public and small for what ALPHA needs: a header, definition messages,
    data messages and checksums.

## Decision

-   **An own reader** (`alpha.fit`), using only the standard library and
    NumPy. An architecture test keeps it that way: no FIT library and no
    I/O.
-   **Only what a GPX track holds:**
    -   `record` messages: timestamp, `position_lat` and `position_long` in
        semicircles, and elevation from `enhanced_altitude`, otherwise
        `altitude` (scale 5, offset 500 m);
    -   `file_id`: only activity files (type 4) are read; the manufacturer
        becomes the creator ("FIT (Garmin)");
    -   `session`: the sport becomes the activity type (hiking, walking,
        running, cycling, mountaineering; otherwise none).

    Heart rate, cadence, power, temperature, device and user data, and
    developer fields are skipped by their declared size and never
    decoded.
-   **Timer pauses become source segments.** After a timer stop, the next
    start begins a new source segment, as a new `<trkseg>` would in GPX.
    Distance and elevation change are never summed across the pause.
    Laps do not split segments: they are the user's marks, not gaps in
    the recording.
-   **Damaged files are refused.** The reader checks the header and file
    checksums (CRC-16/ARC) and that the data is as long as its header
    says. A damaged or truncated file is an `INVALID_FIT` error. It is
    never read in part, so ALPHA never shows half a hike as a whole one.
-   **Missing values:**
    -   A record without a position (indoors, or before a GPS fix) is left
        out and reported as `INVALID_COORDINATE`, with its index in the
        file, as for GPX.
    -   Missing elevation or time is NaN, never 0.
    -   Kind and elevation source are inferred exactly as for GPX.
-   **The protocol options:**
    -   compressed timestamp headers, with their 32-second rollover;
    -   big-endian definitions;
    -   developer fields;
    -   chained FIT files in one file;
    -   a header without its checksum (0).
-   **Told apart by content:** FIT files are recognised by the ".FIT"
    signature in their header, not by the file name. A file named `.fit`
    without that header is an `INVALID_FIT` error, not a confusing GPX
    error.
-   **Stored as they came:** the original goes to `files/<sha256>.fit`,
    deduplicated by hash like GPX. `gpx_element` is `fit`, and
    `parser_name` is `alpha.fit` with version 1. Backups copy `.fit`
    originals too.
-   **Everywhere GPX is imported:**
    -   `alpha import` reads single files and folders (`*.gpx` and
        `*.fit`);
    -   archives read `.fit` and `.fit.gz`;
    -   `alpha inspect` and `alpha analyse` read FIT files;
    -   the page accepts FIT files from the file picker and by drag and
        drop.

## Testing

-   `tests/fit_writer.py` writes synthetic FIT files from plain numbers,
    with the options above. It shares the protocol reading with the
    reader, so two checks are independent of it:
    -   the checksum is tested against the standard CRC-16/ARC check value
        (`0xBB3D` for "123456789");
    -   the FIT epoch is tested against the calendar (31 December 1989).
-   **GPX twin:** the same points as FIT and as GPX give an identical
    analysis: summary, profile and climbs.
-   A real FIT file (`fit_a` in `data/local/references.json`) is read when
    it is present. The test is skipped otherwise. No real FIT file has
    been tested yet.

## Alternatives considered

-   **fitdecode.** Mature and permissively licensed, but it adds a
    dependency for the four message types ALPHA reads, and it decodes far
    more than ALPHA may use. Rejected; it stays the fallback if real files
    show protocol features this reader lacks.
-   **garmin-fit-sdk.** Official and current, but the licence is not
    open-source, and it would need a licence note. Rejected.
-   **Reading what can be read from a damaged file.** Rejected for now:
    a truncated recording would look like a short hike. If real files show
    that watches often leave a bad checksum, a partial read with a
    warning can come later.
-   **Courses (FIT type 6) as planned routes.** Not in this phase: plans
    come as GPX from planners. Courses are refused with a clear message.

## Consequences

-   Report format 39: `gpx_element` can be `fit`. The schema is unchanged,
    as the column is text.
-   The reader is checked against synthetic files only. The first real FIT
    files will show whether devices use protocol features it does not
    cover, such as 64-bit fields, arrays in the fields it reads, or
    timestamps only in compressed form. The unsupported case is a clear
    error, never a wrong value.
