"""Time on a climb section (UX review 2): the sum of its bins' times."""

from alpha.domain.climbs import ClimbSection, Direction, climb_elapsed_s
from alpha.domain.profile import ProfileBin


def bins(times: list[float | None]) -> tuple[ProfileBin, ...]:
    return tuple(
        ProfileBin(
            i, i * 50.0, (i + 1) * 50.0, 500.0 + 10 * i, 510.0 + 10 * i, 10.0, 20.0, t
        )
        for i, t in enumerate(times)
    )


CLIMB = ClimbSection(Direction.UP, 50.0, 150.0, 20.0, 20.0, 20.0, 1, 2)


def test_time_is_the_sum_of_the_climbs_bins() -> None:
    assert climb_elapsed_s(bins([60.0, 90.0, 120.0, 30.0]), CLIMB) == 210.0


def test_a_bin_without_time_makes_it_unknown() -> None:
    assert climb_elapsed_s(bins([60.0, None, 120.0]), CLIMB) is None
    assert climb_elapsed_s(bins([None, None, None]), CLIMB) is None  # a plan
    assert climb_elapsed_s(bins([0.0, 0.0, 0.0]), CLIMB) is None  # no time spent
