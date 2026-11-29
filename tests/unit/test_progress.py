"""Progress summaries (ADR-026), on hand-made activities."""

from datetime import UTC, datetime

import pytest

from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.profile import ProfileBin
from alpha.domain.progress import (
    ActivityPoint,
    ClimbRate,
    ProgressParams,
    climb_rates,
    monthly_volume,
    personal_bests,
    repeated_routes,
    yearly_volume,
)


def point(
    track_id: int,
    day: str | None,
    distance_m: float = 10000.0,
    *,
    ascent_m: float | None = 500.0,
    moving_s: float | None = 10800.0,
    top_m: float | None = 1500.0,
    route: int | None = None,
    climbs: tuple[ClimbRate, ...] = (),
) -> ActivityPoint:
    started = datetime.fromisoformat(day).replace(tzinfo=UTC) if day else None
    return ActivityPoint(
        track_id, f"t{track_id}", started, None, route or track_id, distance_m,
        ascent_m, moving_s, top_m, 1.2, True, climbs,
    )  # fmt: skip


def bins(times: list[float | None]) -> list[ProfileBin]:
    return [
        ProfileBin(i, 50.0 * i, 50.0 * (i + 1), 0.0, 10.0, 10.0, 20.0, t)
        for i, t in enumerate(times)
    ]


def climb(start: int, end: int, gain: float, up: bool = True) -> ClimbSection:
    return ClimbSection(
        Direction.UP if up else Direction.DOWN,
        50.0 * start,
        50.0 * (end + 1),
        gain,
        20.0,
        20.0,
        start,
        end,
    )


def test_climb_rate_from_bin_times() -> None:
    profile = bins([60.0, 60.0, 60.0, None, 30.0])
    rates = climb_rates(
        profile, [climb(0, 2, 30.0), climb(2, 3, 20.0), climb(4, 4, 10.0, up=False)]
    )
    assert len(rates) == 1  # the second has an unknown bin, the third goes down
    (rate,) = rates
    assert rate.elapsed_s == 180.0
    assert rate.rate_m_h == pytest.approx(600.0)  # 30 m in 3 min


def test_monthly_volume_keeps_unknowns_apart() -> None:
    points = [
        point(1, "2026-07-03", 10000.0, ascent_m=500.0, moving_s=7200.0),
        point(2, "2026-07-20", 5000.0, ascent_m=None, moving_s=3600.0),
        point(3, "2026-08-01", 8000.0, ascent_m=None, moving_s=None),
        point(4, None, 99000.0),  # undated: not in any month
    ]
    july, august = monthly_volume(points)
    assert (july.period, july.activities, july.distance_m) == ("2026-07", 2, 15000.0)
    assert (july.ascent_m, july.ascent_known) == (500.0, 1)
    assert (july.moving_time_s, july.moving_known) == (10800.0, 2)
    assert (august.ascent_m, august.ascent_known) == (None, 0)  # unknown, not 0
    assert august.moving_time_s is None
    (year,) = yearly_volume(points)
    assert (year.period, year.activities, year.distance_m) == ("2026", 3, 23000.0)
    assert (year.ascent_m, year.ascent_known, year.moving_known) == (500.0, 1, 2)


def test_personal_bests_and_ties() -> None:
    fast = ClimbRate(0.0, 1000.0, 150.0, 900.0)  # 600 m/h
    spike = ClimbRate(0.0, 100.0, 40.0, 60.0)  # 2400 m/h, but below 100 m gain
    points = [
        point(
            1, "2026-07-01", 12000.0, ascent_m=900.0, top_m=None, climbs=(fast, spike)
        ),
        point(2, "2026-06-01", 12000.0, ascent_m=300.0, top_m=2100.0, moving_s=None),
        point(3, "2026-08-01", 9000.0, ascent_m=900.0, moving_s=20000.0),
    ]
    bests = {b.key: b for b in personal_bests(points, ProgressParams())}
    assert bests["longest"].point.track_id == 2  # tie at 12 km: earlier wins
    assert bests["most_ascent"].point.track_id == 1  # tie at 900 m: earlier wins
    assert (bests["highest"].value, bests["highest"].point.track_id) == (2100.0, 2)
    assert bests["longest_moving"].point.track_id == 3
    best_climb = bests["fastest_climb"]
    assert best_climb.climb == fast and best_climb.value == pytest.approx(600.0)
    lenient = {
        b.key: b for b in personal_bests(points, ProgressParams(min_climb_gain_m=10))
    }
    assert lenient["fastest_climb"].climb == spike
    assert personal_bests([], ProgressParams()) == ()


def test_repeated_routes_in_date_order() -> None:
    points = [
        point(5, "2026-09-01", route=1),
        point(6, None, route=1),
        point(7, "2026-05-01", route=1),
        point(8, "2026-05-01"),  # alone on its route
    ]
    (route,) = repeated_routes(points)
    assert route.route == 1
    assert [p.track_id for p in route.activities] == [7, 5, 6]


def test_params_are_checked() -> None:
    with pytest.raises(ValueError, match="min_climb_gain_m"):
        ProgressParams(min_climb_gain_m=0)
