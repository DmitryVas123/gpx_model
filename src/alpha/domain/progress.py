"""Progress over many activities (Phase 11.3, ADR-026): pure summaries of
already analysed activities. Descriptive only: no trend is claimed here.

-   ``climb_rates``: ascent rate on each uphill climb section, from the time
    spent in its profile bins (stops on the climb included).
-   ``monthly_volume`` / ``yearly_volume``: distance, ascent, and moving
    time per calendar month or year (UTC).
-   ``personal_bests``: longest, most ascent, highest point, longest moving
    time, and the fastest climb above a minimum gain.
-   ``repeated_routes``: activities on the same route (the route grouping of
    the personal speed models: the linked plan, ADR-016).

Unknown values stay ``None``; sums use the known values and say how many
activities had them.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from alpha.domain.climbs import ClimbSection, Direction
from alpha.domain.profile import ProfileBin
from alpha.domain.track import Condition, Effort, Equipment, Season


@dataclass(frozen=True)
class ProgressParams:
    """Not part of AnalysisParams: progress summarises analyses, it does not
    change them."""

    # A climb needs this much ascent before its rate can be a "best": short
    # climbs (and elevation spikes) give extreme rates.
    min_climb_gain_m: float = 100.0

    def __post_init__(self) -> None:
        if not self.min_climb_gain_m > 0:
            raise ValueError("min_climb_gain_m must be > 0")


@dataclass(frozen=True)
class ClimbRate:
    start_distance_m: float
    end_distance_m: float
    gain_m: float  # net ascent of the climb section
    elapsed_s: float  # time spent in its bins, stops included

    @property
    def rate_m_h(self) -> float:
        return self.gain_m / self.elapsed_s * 3600


@dataclass(frozen=True)
class ActivityPoint:
    """One activity as progress sees it (calculated from its analysis)."""

    track_id: int
    name: str | None
    started_at_utc: datetime | None
    effort: Effort | None
    route: int  # route group: the linked plan's ID, else the track's own
    distance_m: float
    ascent_m: float | None
    moving_time_s: float | None
    max_elevation_m: float | None
    # Observed: DIN 33466 moving time at the standard speeds / own moving time.
    speed_factor: float | None
    in_fit: bool  # used by the fitted personal speed model
    climbs: tuple[ClimbRate, ...] = ()
    # Context (Phase 12): the season of the start and the user's notes.
    season: Season | None = None
    conditions: tuple[Condition, ...] = ()
    equipment: tuple[Equipment, ...] = ()


@dataclass(frozen=True)
class Volume:
    period: str  # "YYYY-MM" or "YYYY", UTC
    activities: int
    distance_m: float
    ascent_m: float | None  # None: unknown on every activity of the period
    ascent_known: int  # activities with a known ascent
    moving_time_s: float | None
    moving_known: int


@dataclass(frozen=True)
class Best:
    key: str  # longest | most_ascent | highest | longest_moving | fastest_climb
    value: float
    unit: str  # m | s | m/h
    point: ActivityPoint
    climb: ClimbRate | None = None  # for fastest_climb


@dataclass(frozen=True)
class RepeatedRoute:
    route: int
    activities: tuple[ActivityPoint, ...]  # by date, undated last


def _by_date(p: ActivityPoint) -> tuple[bool, float, int]:
    """Dated activities first, in time order; then undated ones by ID."""
    t = p.started_at_utc
    return (t is None, t.timestamp() if t is not None else 0.0, p.track_id)


def climb_rates(
    profile: tuple[ProfileBin, ...] | list[ProfileBin],
    climbs: tuple[ClimbSection, ...] | list[ClimbSection],
) -> tuple[ClimbRate, ...]:
    """Uphill climb sections with a known time in every bin."""
    rates: list[ClimbRate] = []
    for c in climbs:
        if c.direction is not Direction.UP:
            continue
        bins = profile[c.start_bin : c.end_bin + 1]
        times = [b.elapsed_s for b in bins]
        if not bins or any(t is None for t in times):
            continue
        elapsed = sum(t for t in times if t is not None)
        if elapsed <= 0:
            continue
        rates.append(
            ClimbRate(
                c.start_distance_m, c.end_distance_m, c.elevation_change_m, elapsed
            )
        )
    return tuple(rates)


def monthly_volume(points: list[ActivityPoint]) -> tuple[Volume, ...]:
    """Per calendar month (UTC) of the start; undated activities are left out."""
    return _volume(points, "%Y-%m")


def yearly_volume(points: list[ActivityPoint]) -> tuple[Volume, ...]:
    """Per calendar year (UTC) of the start; undated activities are left out."""
    return _volume(points, "%Y")


def _volume(points: list[ActivityPoint], pattern: str) -> tuple[Volume, ...]:
    periods: dict[str, list[ActivityPoint]] = {}
    for p in points:
        if p.started_at_utc is not None:
            periods.setdefault(p.started_at_utc.strftime(pattern), []).append(p)
    out = []
    for period in sorted(periods):
        group = periods[period]
        ascents = [p.ascent_m for p in group if p.ascent_m is not None]
        moving = [p.moving_time_s for p in group if p.moving_time_s is not None]
        out.append(
            Volume(
                period,
                len(group),
                sum(p.distance_m for p in group),
                sum(ascents) if ascents else None,
                len(ascents),
                sum(moving) if moving else None,
                len(moving),
            )
        )
    return tuple(out)


def personal_bests(
    points: list[ActivityPoint], params: ProgressParams
) -> tuple[Best, ...]:
    """Observed extremes; a key is missing when no activity has the value.
    Ties go to the earlier activity (it set the value first)."""

    ordered = sorted(points, key=_by_date)
    bests: list[Best] = []
    measures: tuple[tuple[str, str, Callable[[ActivityPoint], float | None]], ...] = (
        ("longest", "m", lambda p: p.distance_m),
        ("most_ascent", "m", lambda p: p.ascent_m),
        ("highest", "m", lambda p: p.max_elevation_m),
        ("longest_moving", "s", lambda p: p.moving_time_s),
    )
    for key, unit, value in measures:
        known = [(v, p) for p in ordered if (v := value(p)) is not None]
        if known:
            best_value, best = max(known, key=lambda vp: vp[0])  # first max wins
            bests.append(Best(key, float(best_value), unit, best))
    climbs = [
        (c, p) for p in ordered for c in p.climbs if c.gain_m >= params.min_climb_gain_m
    ]
    if climbs:
        c, p = max(climbs, key=lambda cp: cp[0].rate_m_h)
        bests.append(Best("fastest_climb", c.rate_m_h, "m/h", p, c))
    return tuple(bests)


def repeated_routes(points: list[ActivityPoint]) -> tuple[RepeatedRoute, ...]:
    """Routes with at least two activities, each in date order."""
    groups: dict[int, list[ActivityPoint]] = {}
    for p in points:
        groups.setdefault(p.route, []).append(p)
    out = []
    for route in sorted(groups):
        group = groups[route]
        if len(group) < 2:
            continue
        group.sort(key=_by_date)
        out.append(RepeatedRoute(route, tuple(group)))
    return tuple(out)
