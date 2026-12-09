"""Duration scenarios from explicit assumptions (DATA_MODEL.md §7.2, ADR-005).

A scenario is an **estimate**, never an observation. Every result carries the
method, the assumptions (and where they came from), and a breakdown.

Structure: a *method* (formula, registered by name) is applied to an analysis
with *assumptions* supplied by the caller. Assumptions may be typed in, taken
from a labelled preset, or, later, fitted from personal history by code outside
the domain; the domain only records their source.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from alpha.domain.analysis import Analysis, TrackSummary
from alpha.domain.heights import HeightParams, HeightProfile, height_profile

DEFAULT_SPEED_MULTIPLIERS: tuple[float, ...] = (1.2, 1.0, 0.8)


class AssumptionSource(StrEnum):
    USER = "user"  # typed in by the user
    PRESET = "preset"  # a named, published preset
    FITTED = "fitted"  # derived from personal history (post-MVP, outside domain)


@dataclass(frozen=True)
class DinAssumptions:
    """Inputs of DIN 33466. Speeds in metres per hour, times in seconds."""

    horizontal_speed_m_h: float
    ascent_rate_m_h: float
    descent_rate_m_h: float
    break_s: float = 0.0
    delay_s: float = 0.0
    source: AssumptionSource = AssumptionSource.USER
    label: str | None = None  # e.g. preset name

    def __post_init__(self) -> None:
        for name in ("horizontal_speed_m_h", "ascent_rate_m_h", "descent_rate_m_h"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be > 0")
        for name in ("break_s", "delay_s"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")


# Published reference values of DIN 33466 (also used by the Alpine clubs). They
# describe an average hiker on marked trails, not this user.
DIN_33466_STANDARD = DinAssumptions(
    horizontal_speed_m_h=4000.0,
    ascent_rate_m_h=300.0,
    descent_rate_m_h=500.0,
    source=AssumptionSource.PRESET,
    label="DIN 33466 standard",
)


@dataclass(frozen=True)
class ScenarioBreakdown:
    horizontal_s: float  # distance / horizontal speed
    vertical_s: float  # ascent / ascent rate + descent / descent rate
    moving_s: float  # max(h, v) + min(h, v) / 2
    break_s: float
    delay_s: float

    @property
    def total_s(self) -> float:
        return self.moving_s + self.break_s + self.delay_s


@dataclass(frozen=True)
class DurationScenario:
    label: str  # "faster" | "baseline" | "slower" | "x<multiplier>"
    speed_multiplier: float  # applied to all three speeds
    estimated_duration_s: float  # moving + breaks + delay
    breakdown: ScenarioBreakdown


@dataclass(frozen=True)
class ScenarioInputs:
    """The analysed values the method used (all calculated, never estimated)."""

    distance_m: float
    ascent_m: float
    descent_m: float


@dataclass(frozen=True)
class TimelinePoint:
    """Estimated moving time from the start to a point of the route (Phase
    14.1): the method applied to the route up to here, per scenario."""

    distance_m: float  # along the profile
    elevation_m: float | None
    # "start" | "top" | "bottom" | "highest" | "turnaround" | "end" | "back"
    kind: str
    moving_s: tuple[float, ...]  # one per speed multiplier, as the scenarios


@dataclass(frozen=True)
class ScenarioResult:
    method: str
    method_version: str
    assumptions: DinAssumptions
    algorithm_version: str  # of the analysis the inputs came from
    params_hash: str
    inputs: ScenarioInputs
    scenarios: tuple[DurationScenario, ...]  # ordered as the multipliers given
    uncertainty_notes: tuple[str, ...]
    timeline: tuple[TimelinePoint, ...] = ()  # empty without a usable profile
    # Height bands and climbing stretches, baseline scenario (Phase 15.11);
    # None without a usable profile.
    heights: HeightProfile | None = None


class ScenarioInputError(ValueError):
    """The analysis lacks a value the method needs (e.g. unknown ascent)."""


# --- DIN 33466 ----------------------------------------------------------------------


def din33466_breakdown(
    inputs: ScenarioInputs, a: DinAssumptions, speed_multiplier: float = 1.0
) -> ScenarioBreakdown:
    """Walking time by DIN 33466: horizontal and vertical times are computed
    separately; the larger counts in full, the smaller by half."""
    if not speed_multiplier > 0:
        raise ValueError("speed_multiplier must be > 0")
    horizontal = inputs.distance_m / (a.horizontal_speed_m_h * speed_multiplier) * 3600
    vertical = (
        inputs.ascent_m / (a.ascent_rate_m_h * speed_multiplier)
        + inputs.descent_m / (a.descent_rate_m_h * speed_multiplier)
    ) * 3600
    moving = max(horizontal, vertical) + min(horizontal, vertical) / 2
    return ScenarioBreakdown(horizontal, vertical, moving, a.break_s, a.delay_s)


@dataclass(frozen=True)
class ScenarioMethod:
    name: str
    version: str
    description: str
    breakdown: Callable[[ScenarioInputs, DinAssumptions, float], ScenarioBreakdown]


# Registry of methods by name. A new method (e.g. pace per gradient band) is a new
# entry; where its parameters come from is not the method's concern.
SCENARIO_METHODS: dict[str, ScenarioMethod] = {
    "din33466": ScenarioMethod(
        name="din33466",
        version="1",
        description="DIN 33466 hiking time: max(h, v) + min(h, v) / 2",
        breakdown=din33466_breakdown,
    ),
}


def scenario_inputs(summary: TrackSummary) -> ScenarioInputs:
    if summary.ascent_m is None or summary.descent_m is None:
        raise ScenarioInputError(
            "ascent and descent are unknown (incomplete elevation); "
            "DIN 33466 needs both"
        )
    return ScenarioInputs(summary.distance_m, summary.ascent_m, summary.descent_m)


def _label(multiplier: float, multipliers: tuple[float, ...]) -> str:
    if multiplier == 1.0:
        return "baseline"
    if len(multipliers) == 3 and 1.0 in multipliers:
        return "faster" if multiplier > 1.0 else "slower"
    return f"x{multiplier:g}"


def run_scenarios(
    analysis: Analysis,
    assumptions: DinAssumptions,
    speed_multipliers: tuple[float, ...] = DEFAULT_SPEED_MULTIPLIERS,
    method: str = "din33466",
    extra_notes: tuple[str, ...] = (),
    timeline_marks: tuple[tuple[float, str], ...] = (),
    height_params: HeightParams | None = None,
) -> ScenarioResult:
    """Apply a registered method to an analysis, once per speed multiplier.

    A multiplier scales all speeds (1.2 = 20 % faster); breaks and delay are
    added unchanged. The range shows sensitivity to pace only.
    """
    if not speed_multipliers:
        raise ValueError("at least one speed multiplier is needed")
    if method not in SCENARIO_METHODS:
        raise ValueError(f"unknown scenario method {method!r}")
    spec = SCENARIO_METHODS[method]
    inputs = scenario_inputs(analysis.summary)
    scenarios = tuple(
        DurationScenario(
            label=_label(k, speed_multipliers),
            speed_multiplier=k,
            estimated_duration_s=(b := spec.breakdown(inputs, assumptions, k)).total_s,
            breakdown=b,
        )
        for k in speed_multipliers
    )
    return ScenarioResult(
        method=spec.name,
        method_version=spec.version,
        assumptions=assumptions,
        algorithm_version=analysis.algorithm_version,
        params_hash=analysis.params_hash,
        inputs=inputs,
        scenarios=scenarios,
        uncertainty_notes=_notes(analysis, assumptions, speed_multipliers)
        + extra_notes,
        timeline=timeline(
            analysis, assumptions, speed_multipliers, spec.breakdown, timeline_marks
        ),
        heights=heights(
            analysis,
            assumptions,
            1.0 if 1.0 in speed_multipliers else speed_multipliers[0],
            spec.breakdown,
            height_params,
        ),
    )


def timeline(
    analysis: Analysis,
    assumptions: DinAssumptions,
    speed_multipliers: tuple[float, ...],
    breakdown: Callable[..., ScenarioBreakdown] | None = None,
    marks: tuple[tuple[float, str], ...] = (),
) -> tuple[TimelinePoint, ...]:
    """Moving time from the start to the top of each climb, the bottom of
    each descent, the highest point, and the end (Phase 14.1).

    The method is applied to the route up to each point. Distance, ascent,
    and descent up to a point come from the 50 m profile bins, scaled so that
    their totals equal the route's (the hysteresis ascent of the analysis):
    the last point therefore equals the scenario's moving time. Breaks and
    delay are not placed along the route. Empty without complete elevation.

    ``marks`` are extra points (distance on the profile, kind), e.g. the
    turnaround of a route with a way back (Phase 15); each goes to the bin
    whose end is nearest and takes the place of a point named there.
    """
    calc = breakdown or din33466_breakdown
    bins = analysis.profile
    scaled = _scales(analysis)
    if scaled is None:
        return ()
    ups, downs, (scale_d, scale_up, scale_down) = scaled

    # Points at bin ends: index -> kind (the first named wins).
    kinds: dict[int, str] = {}
    for c in analysis.climbs:
        kinds.setdefault(c.end_bin, "top" if str(c.direction) == "up" else "bottom")
    known = [(b.ele_end_m, i) for i, b in enumerate(bins) if b.ele_end_m is not None]
    if known:
        kinds.setdefault(max(known)[1], "highest")
    kinds.setdefault(len(bins) - 1, "end")
    ends = [b.end_distance_m for b in bins]
    for distance, kind in marks:
        kinds[min(range(len(ends)), key=lambda i: abs(ends[i] - distance))] = kind

    def point(
        distance: float, up: float, down: float, ele: float | None, kind: str
    ) -> TimelinePoint:
        inputs = ScenarioInputs(distance * scale_d, up * scale_up, down * scale_down)
        return TimelinePoint(
            distance,
            ele,
            kind,
            tuple(calc(inputs, assumptions, k).moving_s for k in speed_multipliers),
        )

    points = [point(0.0, 0.0, 0.0, bins[0].ele_start_m, "start")]
    up = down = 0.0
    for i, b in enumerate(bins):
        up += ups[i]
        down += downs[i]
        if i in kinds:
            points.append(point(b.end_distance_m, up, down, b.ele_end_m, kinds[i]))
    return tuple(points)


def _scales(
    analysis: Analysis,
) -> tuple[list[float], list[float], tuple[float, float, float]] | None:
    """Per bin ascent and descent, and the scales (distance, up, down) that
    make the bins' totals equal the route's. None without complete
    elevation."""
    bins = analysis.profile
    s = analysis.summary
    if not bins or s.ascent_m is None or s.descent_m is None:
        return None
    changes = [b.ele_change_m for b in bins]
    if any(c is None for c in changes):
        return None
    ups = [max(c, 0.0) for c in changes if c is not None]
    downs = [max(-c, 0.0) for c in changes if c is not None]
    total_d = bins[-1].end_distance_m
    sum_up, sum_down = sum(ups), sum(downs)
    return (
        ups,
        downs,
        (
            s.distance_m / total_d if total_d > 0 else 0.0,
            s.ascent_m / sum_up if sum_up > 0 else 0.0,
            s.descent_m / sum_down if sum_down > 0 else 0.0,
        ),
    )


def heights(
    analysis: Analysis,
    assumptions: DinAssumptions,
    speed_multiplier: float = 1.0,
    breakdown: Callable[..., ScenarioBreakdown] | None = None,
    params: HeightParams | None = None,
) -> HeightProfile | None:
    """Height bands and climbing stretches (Phase 15.11) with the method's
    moving time up to each bin boundary, as in the timeline."""
    calc = breakdown or din33466_breakdown
    scaled = _scales(analysis)
    if scaled is None:
        return None
    ups, downs, (scale_d, scale_up, scale_down) = scaled
    moving = [0.0]
    up = down = 0.0
    for b, u, d in zip(analysis.profile, ups, downs, strict=True):
        up += u
        down += d
        inputs = ScenarioInputs(
            b.end_distance_m * scale_d, up * scale_up, down * scale_down
        )
        moving.append(calc(inputs, assumptions, speed_multiplier).moving_s)
    return height_profile(
        analysis.profile, scale_d, (scale_up, scale_down), moving, params
    )


def implied_speed_multiplier(
    inputs: ScenarioInputs, assumptions: DinAssumptions, observed_moving_s: float
) -> float | None:
    """The speed multiplier at which the method's moving time equals an observed
    moving time. DIN moving time scales exactly with 1 / multiplier, so this is
    a ratio, not a fit. One observation is a reference point, not a personal
    model. ``None`` if either time is zero."""
    baseline = din33466_breakdown(inputs, assumptions).moving_s
    if observed_moving_s <= 0 or baseline <= 0:
        return None
    return baseline / observed_moving_s


def _notes(
    analysis: Analysis, a: DinAssumptions, multipliers: tuple[float, ...]
) -> tuple[str, ...]:
    notes = [
        "Estimates follow from the stated assumptions only. Real time also "
        "depends on terrain, weather, snow, load, fitness, route-finding, and "
        "breaks.",
    ]
    if a.source is AssumptionSource.PRESET:
        notes.append(
            f"'{a.label}' are published reference values for an average hiker on "
            "marked trails, not personal values."
        )
    if a.source is AssumptionSource.FITTED:
        notes.append(
            f"'{a.label}' are fitted from your own recorded activities; they "
            "describe how you walked then, under those conditions and efforts."
        )
    # Fitted assumptions explain their own range (the caller adds the note).
    if len(multipliers) > 1 and a.source is not AssumptionSource.FITTED:
        notes.append(
            f"The range ({min(multipliers):.3g}x to {max(multipliers):.3g}x speed) "
            "shows sensitivity to pace only, not to delays or conditions."
        )
    steep_m = sum(
        metres
        for band, metres in analysis.gradient_distribution.items()
        if band in ("< -25", "25..40", ">= 40")
    )
    if steep_m > 0:
        notes.append(
            f"{steep_m / 1000:.2f} km of the route is steeper than 25 %. The method "
            "uses only total distance, ascent, and descent, so steepness beyond that "
            "is not modelled."
        )
    if a.break_s == 0:
        notes.append("No breaks are included (break time 0).")
    return tuple(notes)


def din_assumptions(
    horizontal_speed_m_h: float | None = None,
    ascent_rate_m_h: float | None = None,
    descent_rate_m_h: float | None = None,
    break_s: float = 0.0,
    delay_s: float = 0.0,
) -> DinAssumptions:
    """DIN 33466 standard speeds unless any speed is given; then the assumptions
    are labelled as the user's own. Breaks and delay are always the user's."""
    preset = DIN_33466_STANDARD
    overridden = any(
        v is not None for v in (horizontal_speed_m_h, ascent_rate_m_h, descent_rate_m_h)
    )
    return DinAssumptions(
        horizontal_speed_m_h=(
            preset.horizontal_speed_m_h
            if horizontal_speed_m_h is None
            else horizontal_speed_m_h
        ),
        ascent_rate_m_h=preset.ascent_rate_m_h
        if ascent_rate_m_h is None
        else ascent_rate_m_h,
        descent_rate_m_h=(
            preset.descent_rate_m_h if descent_rate_m_h is None else descent_rate_m_h
        ),
        break_s=break_s,
        delay_s=delay_s,
        source=AssumptionSource.USER if overridden else preset.source,
        label=None if overridden else preset.label,
    )


# --- clock times from a start time (Phase 15.8) -------------------------------------

DAY_S = 86_400.0


def parse_start_time(text: str) -> float:
    """``"HH:MM"`` (24 h) -> seconds after midnight. Raises ``ValueError``."""
    hours, sep, minutes = text.strip().partition(":")
    if (
        not sep
        or not hours.isdigit()
        or not minutes.isdigit()
        or len(minutes) != 2
        or not 0 <= int(hours) <= 23
        or not 0 <= int(minutes) <= 59
    ):
        raise ValueError(f"start time must be HH:MM (00:00 to 23:59), not {text!r}")
    return int(hours) * 3600.0 + int(minutes) * 60.0


def format_clock(seconds: float) -> str:
    """Seconds after midnight of the start day -> ``"HH:MM"``, with ``"+1 d"``
    from the next day on (rounded to the minute)."""
    minutes = round(seconds / 60)
    days, minutes = divmod(minutes, 24 * 60)
    text = f"{minutes // 60:02d}:{minutes % 60:02d}"
    return text if days == 0 else f"{text} +{days} d"


def clock_times(
    result: ScenarioResult, start_s: float
) -> tuple[tuple[float, ...], ...]:
    """Estimated clock time at each timeline point, per scenario, in seconds
    after midnight of the start day (above ``DAY_S`` on the next day).

    Breaks and delay are not tied to places: they are spread in proportion
    to the moving time up to each point, so the end equals the start plus
    the scenario's estimated duration. Wall-clock arithmetic: a change of
    daylight saving time during the hike is not taken into account.
    """
    if not 0 <= start_s < DAY_S:
        raise ValueError("start_s must be within one day")
    out = []
    for p in result.timeline:
        row = []
        for s, moving in zip(result.scenarios, p.moving_s, strict=True):
            b = s.breakdown
            share = moving / b.moving_s if b.moving_s > 0 else 0.0
            row.append(start_s + moving + (b.break_s + b.delay_s) * share)
        out.append(tuple(row))
    return tuple(out)
