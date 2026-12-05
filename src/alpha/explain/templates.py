"""Deterministic explanations from ALPHA reports (ADR-020).

Each topic turns one JSON report into a ``FactSet`` and a list of
statements. Every statement names the facts it uses. The text never states
a value that is not a fact, and never says anything about safety, weather,
snow, route conditions, or whether to go. These templates are the complete
explanation without a language model, and the draft and fallback with one.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from alpha.explain.facts import FactSet, Provenance, Unit


@dataclass(frozen=True)
class Statement:
    text: str
    facts: tuple[str, ...]  # keys of the facts the text uses
    # A qualification the reader must not miss (what a number does and does
    # not mean). Never reworded by a model: always shown verbatim.
    caveat: bool = False


Draft = tuple[FactSet, tuple[Statement, ...]]

# Shown after every explanation, outside anything a model writes.
BOUNDARY = (
    "ALPHA explains its own calculations only. Real hiking time also depends "
    "on things ALPHA does not know, such as the conditions on the day, and "
    "ALPHA does not judge whether a route is safe."
)


def _say(text: str, *keys: str | None) -> Statement:
    return Statement(text, tuple(k for k in keys if k))


def _caveat(text: str) -> Statement:
    return Statement(text, (), caveat=True)


# ADR-024: where the personal speeds are least reliable. Fixed text, no
# numbers (the numbers are in the report), never sent to a model.
STEEPER_CAVEAT = (
    "This route is steeper than every route your speeds were fitted on, so "
    "the estimate extrapolates; if steep ground costs you time differently "
    "than DIN 33466 assumes, the error is largest here."
)
LONGER_CAVEAT = (
    "This route is much longer than every route your speeds were fitted on; "
    "a slower pace late in a long hike is not part of the model."
)
TREND_CAVEATS = {
    "steepness": (
        "Across your routes, your speed factor changes with how steep the "
        "route is, so DIN 33466's way of combining distance and climbing may "
        "not describe you; estimates for routes unlike yours are less certain."
    ),
    "length": (
        "Across your routes, your speed factor changes with how long the route "
        "is, which a constant pace cannot describe; estimates for much shorter "
        "or longer routes are less certain."
    ),
}

SYNTHETIC_CAVEAT = (
    "These speeds are fitted on generated test hikes, not on real recorded "
    "activities, so they describe no real person."
)


# --- season and the user's notes (Phase 12) ----------------------------------------

# Fixed words for the fixed values of alpha.domain.track (Season, Condition,
# Equipment). A value not listed here is left out: report text never becomes
# explanation text. The notes are caveats only, so no model ever sees them.
SEASON_WORDS = {
    "winter": "winter",
    "spring": "spring",
    "summer": "summer",
    "autumn": "autumn",
}
CONDITION_WORDS = {
    "dry": "dry",
    "wet": "wet",
    "mud": "mud",
    "snow": "snow",
    "ice": "ice",
    "hot": "hot",
    "cold": "cold",
    "windy": "windy",
}
EQUIPMENT_WORDS = {
    "poles": "poles",
    "heavy_boots": "heavy boots",
    "trail_shoes": "trail shoes",
    "traction": "microspikes or crampons",
    "winter_gear": "winter gear",
}


def _context_parts(context: dict[str, Any] | None) -> list[str]:
    """Parts such as "summer", "conditions wet, mud": known values only."""
    if not context:
        return []
    parts = []
    season = SEASON_WORDS.get(str(context.get("season")))
    if season:
        parts.append(f"{season} (meteorological season of the start date)")
    for label, words, values in (
        ("conditions", CONDITION_WORDS, context.get("conditions")),
        ("equipment", EQUIPMENT_WORDS, context.get("equipment")),
    ):
        known = [words[v] for v in values or () if v in words]
        if known:
            parts.append(f"{label} {', '.join(known)}")
    return parts


def _context_caveat(context: dict[str, Any] | None) -> Statement | None:
    parts = _context_parts(context)
    if not parts:
        return None
    noted = len(parts) > 1 or not parts[0].endswith("start date)")
    return _caveat(
        f"Context: {'; '.join(parts)}. "
        + ("The conditions and equipment are your own notes. " if noted else "")
        + "ALPHA does not use them in the values above."
    )


def _pair_context_caveat(context: dict[str, Any] | None) -> Statement | None:
    if not context:
        return None
    a = _context_parts(context.get("a"))
    b = _context_parts(context.get("b"))
    if not a and not b:
        return None
    return _caveat(
        f"Context of B: {'; '.join(b) or 'no notes'}. "
        f"Context of A: {'; '.join(a) or 'no notes'}. "
        "ALPHA does not use the season or your notes in this comparison, so a "
        "difference in them is not reflected in the values above."
    )


# --- scenarios ---------------------------------------------------------------------


def scenarios(report: dict[str, Any]) -> Draft:
    f = FactSet()
    out: list[Statement] = []
    a, inputs, personal = report["assumptions"], report["inputs"], report["personal"]
    by_label = {s["label"]: s for s in report["scenarios"]}
    base = by_label.get("baseline") or report["scenarios"][0]

    f.add("method", "duration method", "DIN 33466", "text", "label")
    src = f.add(
        "assumptions.source", "where the speeds come from", a["source"], "text", "label"
    )
    h = f.add(
        "speed.horizontal",
        "horizontal speed",
        a["horizontal_speed_m_h"],
        "km/h",
        _prov(a),
    )
    up = f.add("speed.ascent", "ascent rate", a["ascent_rate_m_h"], "m/h", _prov(a))
    down = f.add(
        "speed.descent", "descent rate", a["descent_rate_m_h"], "m/h", _prov(a)
    )
    kind = {
        "preset": "the DIN 33466 standard speeds for an average hiker",
        "user": "the speeds you entered",
        "fitted": "speeds fitted from your own activities",
    }[a["source"]]
    out.append(
        _say(
            f"The estimate uses the DIN 33466 method with {kind}: "
            f"{f.show(h)} on the flat, {f.show(up)} uphill and {f.show(down)} "
            f"downhill."
            if h and up and down
            else "",
            "method",
            src,
            h,
            up,
            down,
        )
    )
    if personal:
        n = f.add(
            "personal.activities",
            "activities in the fit",
            personal["n_activities"],
            "count",
            "fitted",
        )
        r = f.add(
            "personal.routes",
            "routes in the fit",
            personal["n_routes"],
            "count",
            "fitted",
        )
        err = f.add(
            "personal.error",
            "typical prediction error (leave one route out)",
            personal["loo_median_abs_error"],
            "percent",
            "fitted",
        )
        f.add(
            "personal.effort",
            "efforts the fit uses",
            personal["effort"],
            "text",
            "label",
        )
        assert n and r and err
        out.append(
            _say(
                f"These speeds come from {f.show(n)} of your activities on "
                f"{f.show(r)} routes with {personal['effort']} effort; with one "
                f"route left out, the prediction was typically off by "
                f"{f.show(err)}.",
                n,
                r,
                err,
                "personal.effort",
            )
        )
        if personal.get("synthetic_data"):
            out.append(_caveat(SYNTHETIC_CAVEAT))
        extrapolation = personal.get("extrapolation") or {}
        if extrapolation.get("steeper_than_fitted"):
            out.append(_caveat(STEEPER_CAVEAT))
        if extrapolation.get("longer_than_fitted"):
            out.append(_caveat(LONGER_CAVEAT))

    d = f.add("route.distance", "distance", inputs["distance_m"], "km", "calculated")
    asc = f.add("route.ascent", "ascent", inputs["ascent_m"], "m", "calculated")
    desc = f.add("route.descent", "descent", inputs["descent_m"], "m", "calculated")
    if d and asc and desc:
        out.append(
            _say(
                f"The route is {f.show(d)} long with {f.show(asc)} of ascent and "
                f"{f.show(desc)} of descent.",
                d,
                asc,
                desc,
            )
        )

    b = base["breakdown_s"]
    th = f.add(
        "estimate.baseline.horizontal",
        "time for the distance",
        b["horizontal"],
        "duration",
        "estimated",
    )
    tv = f.add(
        "estimate.baseline.vertical",
        "time for ascent and descent",
        b["vertical"],
        "duration",
        "estimated",
    )
    tm = f.add(
        "estimate.baseline.moving", "moving time", b["moving"], "duration", "estimated"
    )
    if th and tv and tm:
        larger = (
            "the climbing and descending part is larger"
            if b["vertical"] >= b["horizontal"]
            else "the distance part is larger"
        )
        out.append(
            _say(
                f"At this pace the distance alone takes {f.show(th)} and the "
                f"ascent and descent {f.show(tv)}. DIN 33466 counts the larger "
                f"part fully and the smaller one by half, which gives "
                f"{f.show(tm)} of moving time; {larger}.",
                th,
                tv,
                tm,
            )
        )
    breaks = b["break"] + b["delay"]
    if breaks > 0:
        tb = f.add("estimate.breaks", "breaks and delay", breaks, "duration", "label")
        tt = f.add(
            "estimate.baseline.total",
            "total time",
            base["estimated_duration_s"],
            "duration",
            "estimated",
        )
        assert tb and tt
        out.append(
            _say(
                f"With {f.show(tb)} of breaks and delay the total is {f.show(tt)}.",
                tb,
                tt,
            )
        )

    fast, slow = by_label.get("faster"), by_label.get("slower")
    if fast and slow:
        tf = f.add(
            "estimate.faster.total",
            "total time, faster scenario",
            fast["estimated_duration_s"],
            "duration",
            "estimated",
        )
        ts = f.add(
            "estimate.slower.total",
            "total time, slower scenario",
            slow["estimated_duration_s"],
            "duration",
            "estimated",
        )
        assert tf and ts
        meaning = (
            "your own variation between hikes (the range a single new hike "
            "fell into in 95 % of cases)"
            if personal
            else "the same speeds made faster or slower by a fixed factor"
        )
        out.append(
            _say(
                f"The range runs from {f.show(tf)} to {f.show(ts)}; it reflects "
                f"{meaning}.",
                tf,
                ts,
            )
        )

    for i, o in enumerate(report["observed"]):
        if o["moving_time_s"] is None:
            continue
        om = f.add(
            f"observed.{i}.moving",
            "recorded moving time",
            o["moving_time_s"],
            "duration",
            "observed",
        )
        k = f.add(
            f"observed.{i}.factor",
            "speed factor that matches the recorded time",
            o["implied_speed_multiplier"],
            "factor",
            "observed",
        )
        who = "This activity" if o["relation"] == "same track" else "A linked activity"
        text = (
            f"{who} was recorded with {f.show(om) if om else 'an unknown'} moving time"
        )
        if k:
            k_val = float(f[k].value)
            pace = (
                "faster than"
                if k_val > 1.02
                else "slower than"
                if k_val < 0.98
                else "about as fast as"
            )
            text += (
                f", which is {pace} these speeds assume: the method matches it at "
                f"a speed factor of {f.show(k)} on its own distance and climb"
            )
        out.append(_say(text + ".", om, k))
    if any("part of the fit" in n for n in report["uncertainty_notes"]):
        out.append(
            _caveat(
                "This activity is itself one of the activities the speeds were "
                "fitted on, so the comparison is not an independent check."
            )
        )
    return f, tuple(s for s in out if s.text)


def _prov(a: dict[str, Any]) -> Any:
    return {"preset": "reference", "user": "label", "fitted": "fitted"}[a["source"]]


# --- elevation check ---------------------------------------------------------------


def elevation(report: dict[str, Any]) -> Draft:
    f = FactSet()
    out: list[Statement] = []
    series, c = report["elevation_series"], report["comparison"]
    name = f.add("dem.name", "elevation model", series["dataset_name"], "text", "label")
    f.add("dem.kind", "model type", series["surface"], "text", "label")
    ar = f.add(
        "ascent.recorded",
        "ascent from your recording",
        c["ascent_recorded_m"],
        "m",
        "calculated",
    )
    ad = f.add(
        "ascent.model",
        "ascent from the elevation model",
        c["ascent_dem_m"],
        "m",
        "calculated",
    )
    if ar and ad:
        diff = float(f[ad].value) - float(f[ar].value)
        dd = f.add(
            "ascent.difference",
            "model minus recorded ascent",
            abs(diff),
            "m",
            "calculated",
        )
        assert dd
        side = "more" if diff > 0 else "less"
        text = (
            f"Your recording gives {f.show(ar)} of ascent, the "
            f"{series['dataset_name']} model {f.show(ad)}: {f.show(dd)} {side}."
        )
        out.append(_say(text, ar, ad, dd, name, "dem.kind"))
        if series["surface"] == "surface" and diff > 0:
            out.append(
                _caveat(
                    "This is a surface model, which follows treetops and roofs, "
                    "so in forest it tends to add ascent that is not on the ground."
                )
            )
    elif ar:
        out.append(
            _say(
                "The model does not cover the whole track, so it gives no ascent "
                f"to compare with your {f.show(ar)}.",
                ar,
            )
        )
    med = f.add(
        "difference.median",
        "typical offset (recorded minus model)",
        c["median_difference_m"],
        "m",
        "calculated",
    )
    sd = f.add(
        "difference.spread",
        "spread of the difference",
        c["std_difference_m"],
        "m",
        "calculated",
    )
    if med and sd:
        out.append(
            _say(
                f"Along the track your recorded height differs from the model by "
                f"{f.show(med)} on median, with a spread of {f.show(sd)}.",
                med,
                sd,
            )
        )
    drift = c.get("drift")
    if drift:
        rng = f.add("drift.range", "drift range", drift["range_m"], "m", "calculated")
        st = f.add(
            "drift.start",
            "difference at the start",
            drift["start_m"],
            "m",
            "calculated",
        )
        en = f.add(
            "drift.end", "difference at the end", drift["end_m"], "m", "calculated"
        )
        assert rng and st and en
        warned = any(w["code"] == "ELEVATION_DRIFT" for w in report["warnings"])
        if warned:
            out.append(
                _say(
                    f"The difference changes along the way: smoothed over a few "
                    f"hundred metres it moves from {f.show(st)} at the start to "
                    f"{f.show(en)} at the end, a range of {f.show(rng)}.",
                    st,
                    en,
                    rng,
                )
            )
            out.append(
                _caveat(
                    "That pattern looks like drift of the recorded (barometric) "
                    "height, so ascent from the recording is affected."
                )
            )
        else:
            out.append(
                _say(
                    f"The smoothed difference stays within a range of "
                    f"{f.show(rng)}, so there is no sign of drift.",
                    rng,
                )
            )
    slope = report.get("terrain_slope")
    if slope and slope["median_deg"] is not None:
        sm = f.add(
            "slope.median",
            "median terrain slope",
            slope["median_deg"],
            "deg",
            "calculated",
        )
        s90 = f.add(
            "slope.p90",
            "terrain slope that 90 % of the distance stays below",
            slope["p90_deg"],
            "deg",
            "calculated",
        )
        sx = f.add(
            "slope.max", "steepest terrain slope", slope["max_deg"], "deg", "calculated"
        )
        assert sm and s90 and sx
        out.append(
            _say(
                f"The ground around the track has a median slope of {f.show(sm)}; "
                f"90 % of the distance is below {f.show(s90)}, and the steepest "
                f"point reaches {f.show(sx)}.",
                sm,
                s90,
                sx,
            )
        )
        out.append(
            _caveat(
                "Terrain slope describes the ground beside the path, not the "
                "steepness of the path itself, and it is not a hazard rating."
            )
        )
    return f, tuple(out)


# --- baseline ---------------------------------------------------------------------


def baseline(report: dict[str, Any]) -> Draft:
    f = FactSet()
    out: list[Statement] = []
    one, two = report["models"]["multiplier"], report["models"]["split"]
    eff = report["effort"]
    # Counts of recorded activities are observed. Generated hikes were never
    # recorded, so a synthetic fit keeps them as labels: "recorded" is then
    # rejected by the provenance guard (ADR-021).
    counted: Provenance = "label" if report.get("synthetic_data") else "observed"
    na = f.add(
        "activities", "activities used", report["n_activities"], "count", counted
    )
    nr = f.add("routes", "distinct routes", report["n_routes"], "count", counted)
    f.add("effort.fitted_on", "efforts fitted", eff["fitted_on"], "text", "label")
    assert na is not None and nr is not None
    # Activities without an effort count as normal (EFFORT_SELECTIONS).
    efforts = {
        "normal": "normal effort or no effort set",
        "all": "any effort",
    }.get(eff["fitted_on"], f"{eff['fitted_on']} effort")
    out.append(
        _say(
            f"Your personal speeds are fitted on {f.show(na)} activities from "
            f"{f.show(nr)} different routes with {efforts}.",
            na,
            nr,
            "effort.fitted_on",
        )
    )
    if report.get("synthetic_data"):
        out.append(_caveat(SYNTHETIC_CAVEAT))
    for trend in (report.get("diagnostics") or {}).get("trends", []):
        if trend["flagged"]:
            out.append(_caveat(TREND_CAVEATS[trend["against"]]))
    need1 = f.add(
        "model1.min_routes", "routes model 1 needs", one["min_routes"], "count", "label"
    )
    if one["speed_multiplier"] is None:
        out.append(
            _say(
                f"That is not enough yet for even the simplest model, which "
                f"needs {f.show(need1 or '')} routes.",
                need1,
            )
        )
    else:
        k = f.add(
            "model1.factor",
            "your speed factor against the DIN standard",
            one["speed_multiplier"],
            "factor",
            "fitted",
        )
        lo, hi = one["single_activity_interval_95"]
        klo = f.add(
            "model1.single.low", "lower end for one new hike", lo, "factor", "fitted"
        )
        khi = f.add(
            "model1.single.high", "upper end for one new hike", hi, "factor", "fitted"
        )
        e1 = f.add(
            "model1.error",
            "typical error with one route left out",
            one["validation"]["median_abs_error"],
            "percent",
            "fitted",
        )
        assert k and klo and khi and e1
        out.append(
            _say(
                f"Model 1 gives you a speed factor of {f.show(k)} against the DIN "
                "standard hiker (x1.00 is the DIN average). "
                f"A single new hike may land anywhere between {f.show(klo)} and "
                f"{f.show(khi)}; with one route left out, the predicted moving "
                f"time was typically off by {f.show(e1)}.",
                k,
                klo,
                khi,
                e1,
            )
        )
    need2 = f.add(
        "model2.min_routes", "routes model 2 needs", two["min_routes"], "count", "label"
    )
    if two["horizontal_factor"] is None:
        out.append(
            _say(
                "Model 2, which separates flat speed from ascent and descent "
                f"speed, is not fitted yet: {two['reason']}.",
                need2,
            )
        )
    else:
        kh = f.add(
            "model2.flat",
            "flat speed factor",
            two["horizontal_factor"],
            "factor",
            "fitted",
        )
        kv = f.add(
            "model2.vertical",
            "ascent and descent speed factor",
            two["vertical_factor"],
            "factor",
            "fitted",
        )
        e2 = f.add(
            "model2.error",
            "typical error with one route left out",
            two["validation"]["median_abs_error"],
            "percent",
            "fitted",
        )
        assert kh and kv and e2
        out.append(
            _say(
                f"Model 2 separates the two: {f.show(kh)} on the flat and "
                f"{f.show(kv)} for ascent and descent, with a typical error of "
                f"{f.show(e2)}.",
                kh,
                kv,
                e2,
            )
        )
    for i, g in enumerate(eff["observed_by_effort"]):
        gk = f.add(
            f"effort.{i}.factor",
            f"observed speed factor, {g['effort']} effort",
            g["mean_implied_multiplier"],
            "factor",
            "observed",
        )
        gn = f.add(
            f"effort.{i}.count",
            f"activities with {g['effort']} effort",
            g["n_activities"],
            "count",
            "observed",
        )
        assert gk and gn
        who = (
            "Activities without an effort note"
            if g["effort"] == "not stated"
            else f"Activities you marked as {g['effort']}"
        )
        out.append(
            _say(
                f"{who} ({f.show(gn)}) averaged a speed factor of {f.show(gk)}.",
                gk,
                gn,
            )
        )
    if eff["observed_by_effort"] and len(eff["observed_by_effort"]) > 1:
        out.append(
            _caveat(
                "These averages compare efforts on different routes, so terrain "
                "may explain part of the difference."
            )
        )
    return f, tuple(out)


# --- comparison --------------------------------------------------------------------

# Gradient bands (DATA_MODEL.md §5.6) in words. Numbers here are the band
# limits, part of the template's own wording.
_BANDS = {
    "< -25": "downhill steeper than 25 %",
    "-25..-15": "downhill between 15 and 25 %",
    "-15..-5": "downhill between 5 and 15 %",
    "-5..5": "nearly level ground (under 5 %)",
    "5..15": "uphill between 5 and 15 %",
    "15..25": "uphill between 15 and 25 %",
    "25..40": "uphill between 25 and 40 %",
    ">= 40": "uphill steeper than 40 %",
}

# metric -> (key, words, unit, (word if B is more, if B is less))
_METRICS: tuple[tuple[str, str, str, Unit, tuple[str, str]], ...] = (
    ("distance_m", "distance", "distance", "km", ("longer", "shorter")),
    ("ascent_m", "ascent", "ascent", "m", ("more", "less")),
    ("descent_m", "descent", "descent", "m", ("more", "less")),
    ("max_elevation_m", "highest", "highest point", "m", ("higher", "lower")),
)


def comparison(report: dict[str, Any]) -> Draft:
    """Track B against track A (``alpha compare A B``). Values stand next to
    their letter ("B 554 m, A 1192 m"), so ``guards.pair_problems`` can tell
    a swap; the direction of each difference is a fact of its own."""
    f = FactSet()
    out: list[Statement] = []
    ta = f.add("a.track", "track A", f"#{report['a']['id']}", "text", "label")
    tb = f.add("b.track", "track B", f"#{report['b']['id']}", "text", "label")
    out.append(
        _say(
            f"This compares track B ({f.show(tb or '')}) against track A "
            f"({f.show(ta or '')}).",
            ta,
            tb,
        )
    )
    metrics = {m["metric"]: m for m in report["metrics"]}
    for metric, key, words, unit, (up, down) in _METRICS:
        m = metrics.get(metric)
        if m is None or m["a"] is None or m["b"] is None:
            continue
        a = f.add(f"a.{key}", f"{words} of track A", m["a"], unit, "calculated")
        b = f.add(f"b.{key}", f"{words} of track B", m["b"], unit, "calculated")
        assert a and b
        delta = float(m["b"]) - float(m["a"])
        if f[a].display() == f[b].display():
            out.append(
                _say(f"Both have the same {words}: B {f.show(b)}, A {f.show(a)}.", a, b)
            )
            continue
        word = up if delta > 0 else down
        d = f.add(
            f"diff.{key}", f"difference in {words}", abs(delta), unit, "calculated"
        )
        w = f.add(f"dir.{key}", f"B against A in {words}", word, "text", "label")
        assert d and w
        if key == "distance":
            text = f"B is {f.show(d)} {word} than A: B {f.show(b)}, A {f.show(a)}."
        elif key == "highest":
            text = (
                f"The highest point of B is {f.show(d)} {word} than that of A: "
                f"B {f.show(b)}, A {f.show(a)}."
            )
        else:
            text = (
                f"B has {f.show(d)} {word} {words} than A: B {f.show(b)} of "
                f"{words}, A {f.show(a)}."
            )
        out.append(_say(text, d, w, b, a))

    moving = metrics.get("moving_time_s")
    if moving and moving["a"] is not None and moving["b"] is not None:
        a = f.add(
            "a.moving", "moving time of track A", moving["a"], "duration", "observed"
        )
        b = f.add(
            "b.moving", "moving time of track B", moving["b"], "duration", "observed"
        )
        assert a and b
        out.append(_say(f"Recorded moving time: B {f.show(b)}, A {f.show(a)}.", b, a))

    bands = [
        g for g in report["gradient_bands_m"] if g["material"] and g["band"] in _BANDS
    ]
    if bands:
        g = max(bands, key=lambda x: abs(x["delta"]))
        label = f.add("band.label", "gradient band", _BANDS[g["band"]], "text", "label")
        a = f.add(
            "a.band", "distance of track A in that band", g["a"], "km", "calculated"
        )
        b = f.add(
            "b.band", "distance of track B in that band", g["b"], "km", "calculated"
        )
        d = f.add(
            "diff.band", "difference in that band", abs(g["delta"]), "km", "calculated"
        )
        word = "more" if g["delta"] > 0 else "less"
        w = f.add("dir.band", "B against A in that band", word, "text", "label")
        assert label and a and b and d and w
        out.append(
            _say(
                f"The largest difference by gradient is on {_BANDS[g['band']]}: "
                f"B has {f.show(d)} {word} of it than A, B {f.show(b)}, "
                f"A {f.show(a)}.",
                label,
                d,
                w,
                b,
                a,
            )
        )

    steep = report.get("steepest_climb") or {}
    if steep.get("a") and steep.get("b"):
        a = f.add(
            "a.steepest",
            "mean gradient of the steepest climb of track A",
            steep["a"]["mean_gradient_percent"] / 100,
            "percent",
            "calculated",
        )
        b = f.add(
            "b.steepest",
            "mean gradient of the steepest climb of track B",
            steep["b"]["mean_gradient_percent"] / 100,
            "percent",
            "calculated",
        )
        assert a and b
        out.append(
            _say(
                f"The steepest climb section averages B {f.show(b)}, A {f.show(a)}.",
                b,
                a,
            )
        )
    if report.get("paths"):
        out += _path_comparison(f, report["paths"])
    # ALPHA's own notes: unknown values, different sources, and that the
    # differences describe the tracks only. Shown verbatim, never reworded.
    out += [_caveat(note) for note in report["notes"]]
    if (noted := _pair_context_caveat(report.get("context"))) is not None:
        out.append(noted)
    return f, tuple(out)


def _path_comparison(f: FactSet, paths: dict[str, Any]) -> list[Statement]:
    """Path type and surface of B against A (ADR-025), as shares of each
    track's whole length. Each share stands after its letter and its word
    ("tracks B 46 %, A 31 %"): guards.pair_problems and term_problems."""
    out: list[Statement] = []
    cov = paths["coverage"]
    on = {
        side: f.add(
            f"{side}.paths.on_ways",
            f"share of track {side.upper()} on mapped ways",
            cov[side]["matched_m"] / cov[side]["total_m"],
            "percent",
            "calculated",
        )
        for side in ("a", "b")
        if cov[side]["total_m"] > 0
    }
    if on.get("a") and on.get("b"):
        out.append(
            _say(
                f"On ways mapped in OpenStreetMap: B {f.show(on['b'] or '')}, "
                f"A {f.show(on['a'] or '')} of the whole length.",
                on["b"],
                on["a"],
            )
        )
    for rows, words, fallback, title, prefix in (
        (paths["by_category"], PATH_WORDS, "other", "By type of way", "type"),
        (paths["by_surface_group"], SURFACE_WORDS, "unknown", "By surface", "surface"),
    ):
        parts: list[str] = []
        keys: list[str] = []
        for r in rows:
            word, term = words.get(r["key"], words[fallback])
            a = f.add(
                f"a.{prefix}.{r['key']}",
                f"share of track A: {word}",
                r["a_share"],
                "percent",
                "calculated",
                term=term,
            )
            b = f.add(
                f"b.{prefix}.{r['key']}",
                f"share of track B: {word}",
                r["b_share"],
                "percent",
                "calculated",
                term=term,
            )
            if a and b:
                parts.append(f"{word} B {f.show(b)}, A {f.show(a)}")
                keys += [b, a]
        if parts:
            out.append(
                _say(
                    f"{title} (share of the whole length): " + "; ".join(parts) + ".",
                    *keys,
                )
            )
    out.append(_caveat(PATHS_CAVEAT))
    return out


# --- path type and surface (ADR-025) -----------------------------------------------

# Category / surface group -> (words in the template, regex of words that name
# it in English and German, for guards.term_problems).
PATH_WORDS: dict[str, tuple[str, str]] = {
    "path": (
        "footpaths",
        r"foot ?paths?|paths?|trails?|Fu(?:ß|ss)wege?n?|Pfade?n?|Wanderwege?n?",
    ),
    # OSM's highway=track. Not the bare word "track": that names the GPX
    # tracks themselves ("track B 12 %"), so it would mislead term_problems.
    "track": (
        "forest roads",
        r"forest roads?|forest tracks?|farm tracks?|Forstwege?n?|Fahrwege?n?|"
        r"Wirtschaftswege?n?|Feldwege?n?|Waldwege?n?|Schotterwege?n?",
    ),
    "road": ("roads", r"roads?|streets?|Stra(?:ß|ss)en?"),
    "steps": ("steps", r"steps|stairs|Stufen|Treppen?"),
    "cycleway": ("cycle ways", r"cycle ?ways?|Radwege?n?"),
    "other": ("other ways", r"other ways?|andere Wege?n?|sonstige Wege?n?"),
}
SURFACE_WORDS: dict[str, tuple[str, str]] = {
    "paved": ("paved", r"paved|befestigt\w*|asphalt\w*"),
    "unpaved": ("unpaved", r"unpaved|unbefestigt\w*"),
    "unknown": (
        "no surface mapped",
        r"no surface(?: mapped)?|unknown|unbekannt\w*|"
        r"(?:ohne|keine) (?:Angabe\w*(?: zur Oberfl(?:ä|ae)che)?|Oberfl(?:ä|ae)che\w*|"
        r"Belag\w*)",
    ),
}
PATHS_CAVEAT = (
    "This is what OpenStreetMap contributors have mapped, which can be "
    "incomplete or out of date. Path type and surface describe the way; they "
    "are not a rating of how hard or how safe it is."
)


def paths(report: dict[str, Any]) -> Draft:
    f = FactSet()
    out: list[Statement] = []
    t = report["total"]
    tot = f.add("paths.total", "length of the track", t["total_m"], "km", "calculated")
    on = f.add(
        "paths.matched", "distance on mapped ways", t["matched_m"], "km", "calculated"
    )
    assert tot and on
    out.append(
        _say(
            f"Of the track's {f.show(tot)}, {f.show(on)} follow ways mapped in "
            "OpenStreetMap.",
            tot,
            on,
        )
    )
    if t["unmatched_m"] > 0:
        off = f.add(
            "paths.unmatched",
            "distance with no mapped way near",
            t["unmatched_m"],
            "km",
            "calculated",
        )
        limit = f.add(
            "paths.limit",
            "matching distance",
            report["params"]["max_distance_m"],
            "m",
            "label",
        )
        assert off and limit
        out.append(
            _say(
                f"For {f.show(off)}, no mapped way lies within {f.show(limit)} of "
                "the track: off-trail, or a way missing from the map.",
                off,
                limit,
            )
        )
    if t["not_covered_m"] > 0:
        outside = f.add(
            "paths.not_covered",
            "distance outside the map data read",
            t["not_covered_m"],
            "km",
            "calculated",
        )
        assert outside
        out.append(
            _say(f"{f.show(outside)} lie outside the map data that was read.", outside)
        )

    types = []
    for category, metres in t["by_category_m"].items():
        word, term = PATH_WORDS.get(category, PATH_WORDS["other"])
        k = f.add(
            f"type.{category}",
            f"distance on {word}",
            metres,
            "km",
            "calculated",
            term=term,
        )
        if k:
            types.append((word, k))
    if types:
        out.append(
            _say(
                "By type of way: "
                + ", ".join(f"{word} {f.show(k)}" for word, k in types)
                + ".",
                *(k for _, k in types),
            )
        )
    surfaces = []
    for group, metres in t["by_surface_group_m"].items():
        word, term = SURFACE_WORDS.get(group, SURFACE_WORDS["unknown"])
        k = f.add(
            f"surface.{group}",
            f"distance {word}",
            metres,
            "km",
            "calculated",
            term=term,
        )
        if k:
            surfaces.append((word, k))
    if surfaces:
        out.append(
            _say(
                "By surface: "
                + ", ".join(f"{word} {f.show(k)}" for word, k in surfaces)
                + ".",
                *(k for _, k in surfaces),
            )
        )

    climbs = [
        c
        for c in report["climb_sections"]
        if c["direction"] == "up" and c["paths"]["by_category_m"]
    ]
    if climbs:
        c = max(climbs, key=lambda x: x["end_distance_m"] - x["start_distance_m"])
        category, metres = next(iter(c["paths"]["by_category_m"].items()))
        word, _ = PATH_WORDS.get(category, PATH_WORDS["other"])
        start = f.add(
            "climb.from",
            "where the longest climb starts",
            c["start_distance_m"],
            "km",
            "calculated",
        )
        end = f.add(
            "climb.to",
            "where the longest climb ends",
            c["end_distance_m"],
            "km",
            "calculated",
        )
        main = f.add(
            "climb.main",
            f"distance on {word} in the longest climb",
            metres,
            "km",
            "calculated",
        )
        assert start and end and main
        out.append(
            _say(
                f"The longest climb, from {f.show(start)} to {f.show(end)} along "
                f"the track, is mostly on {word} ({f.show(main)}).",
                start,
                end,
                main,
            )
        )
    out.append(_caveat(PATHS_CAVEAT))
    return f, tuple(out)


# --- one track's analysis (alpha show ID) ---------------------------------------

_KIND_NOUN = {"planned": "planned route", "activity": "activity"}
STEEP_PERCENT = 25  # template wording: "steeper than 25 %", a band limit (§5.6)


def track(report: dict[str, Any]) -> Draft:
    """One stored track: size, times, gradient, and the largest climb. The
    GPX name is not used: it is untrusted text and never enters a prompt.
    Values that could be swapped stand next to their own words
    (guards.anchor_problems: ascent/descent, moving/stopped, ...)."""
    f = FactSet()
    out: list[Statement] = []
    s = {k: v["value"] for k, v in report["summary"].items()}
    kind = report["track"]["kind"]["value"]
    noun = _KIND_NOUN.get(kind, "track")
    ref = f.add("track.id", "the track", f"#{report['stored']['id']}", "text", "label")
    dist = f.add("route.distance", "distance", s["distance_m"], "km", "calculated")
    assert ref and dist
    out.append(_say(f"This {noun} ({f.show(ref)}) is {f.show(dist)} long.", ref, dist))

    up = f.add("route.ascent", "ascent", s["ascent_m"], "m", "calculated")
    down = f.add("route.descent", "descent", s["descent_m"], "m", "calculated")
    low = f.add("track.lowest", "lowest point", s["min_elevation_m"], "m", "calculated")
    high = f.add(
        "track.highest", "highest point", s["max_elevation_m"], "m", "calculated"
    )
    if up and down:
        out.append(
            _say(
                f"It has {f.show(up)} of ascent and {f.show(down)} of descent.",
                up,
                down,
            )
        )
    else:
        out.append(
            _say("It has no usable elevation, so ascent and descent are unknown.")
        )
    if low and high:
        out.append(
            _say(
                f"The lowest point is at {f.show(low)}, the highest at {f.show(high)}.",
                low,
                high,
            )
        )

    if kind == "planned":
        out.append(_say("A planned route has no recorded times."))
    elif s["elapsed_time_s"] is not None and s["moving_time_s"] is not None:
        total = f.add(
            "track.elapsed", "elapsed time", s["elapsed_time_s"], "duration", "observed"
        )
        moving = f.add(
            "track.moving", "moving time", s["moving_time_s"], "duration", "observed"
        )
        stopped = f.add(
            "track.stopped", "stopped time", s["stopped_time_s"], "duration", "observed"
        )
        stops = f.add(
            "track.stops", "number of stops", s["stop_count"], "count", "observed"
        )
        assert total and moving
        text = f"Recorded: {f.show(total)} in total, of which {f.show(moving)} moving"
        keys = [total, moving]
        if stopped:
            text += f" and {f.show(stopped)} stopped"
            keys.append(stopped)
            if stops:
                text += f" ({f.show(stops)} stop{'' if s['stop_count'] == 1 else 's'})"
                keys.append(stops)
        out.append(_say(text + ".", *keys))

    bands = report["gradient_distribution_m"]
    known = {b: m for b, m in bands.items() if b in _BANDS and m}
    if known:
        band = max(known, key=lambda b: known[b])
        label = f.add("gradient.label", "gradient band", _BANDS[band], "text", "label")
        most = f.add(
            "gradient.most", "distance in that band", known[band], "km", "calculated"
        )
        assert label and most
        out.append(
            _say(
                f"By gradient, the largest part of the distance is {_BANDS[band]}: "
                f"{f.show(most)}.",
                label,
                most,
            )
        )
        steep_up = sum(bands.get(b, 0.0) for b in ("25..40", ">= 40"))
        steep_down = bands.get("< -25", 0.0)
        if steep_up or steep_down:
            k_up = f.add(
                "gradient.steep_up",
                f"distance uphill steeper than {STEEP_PERCENT} %",
                steep_up,
                "km",
                "calculated",
            )
            k_down = f.add(
                "gradient.steep_down",
                f"distance downhill steeper than {STEEP_PERCENT} %",
                steep_down,
                "km",
                "calculated",
            )
            assert k_up and k_down
            out.append(
                _say(
                    f"Steeper than {STEEP_PERCENT} %: {f.show(k_up)} uphill, "
                    f"{f.show(k_down)} downhill.",
                    k_up,
                    k_down,
                )
            )

    climbs = [c for c in report["climb_sections"] if c["direction"] == "up"]
    if climbs:
        count = f.add(
            "climb.count",
            "number of climb sections",
            len(climbs),
            "count",
            "calculated",
        )
        c = max(climbs, key=lambda x: x["elevation_change_m"])
        start = f.add(
            "climb.from",
            "where the largest climb starts",
            c["start_distance_m"],
            "km",
            "calculated",
        )
        end = f.add(
            "climb.to",
            "where the largest climb ends",
            c["end_distance_m"],
            "km",
            "calculated",
        )
        gain = f.add(
            "climb.gain",
            "ascent of the largest climb",
            c["elevation_change_m"],
            "m",
            "calculated",
        )
        mean = f.add(
            "climb.mean",
            "mean gradient of the largest climb",
            c["mean_gradient_percent"] / 100,
            "percent",
            "calculated",
        )
        steepest = f.add(
            "climb.max",
            "steepest 50 m bin of the largest climb",
            c["max_bin_gradient_percent"] / 100,
            "percent",
            "calculated",
        )
        assert count and start and end and gain and mean and steepest
        out.append(
            _say(
                f"ALPHA finds {f.show(count)} uphill climb section"
                f"{'' if len(climbs) == 1 else 's'}.",
                count,
            )
        )
        out.append(
            _say(
                f"The largest climb runs from {f.show(start)} to {f.show(end)} "
                f"along the track and gains {f.show(gain)}, on average "
                f"{f.show(mean)}, at most {f.show(steepest)} over 50 m.",
                start,
                end,
                gain,
                mean,
                steepest,
            )
        )

    series = report.get("elevation_series") or {}
    if series.get("source") == "dem":
        out.append(
            _caveat(
                f"Elevation from the DEM {series['dataset_name']}. "
                f"{series['attribution']}"
            )
        )
    else:
        out.append(
            _caveat(
                "Elevation as recorded in the GPX file: ascent and descent depend "
                "on the device and on ALPHA's ascent threshold."
            )
        )
    # ALPHA's own warnings about this track, shown verbatim.
    out += [_caveat(w["message"]) for w in report.get("warnings", [])]
    if (
        kind == "activity"
        and (noted := _context_caveat(report.get("context"))) is not None
    ):
        out.append(noted)
    return f, tuple(out)


TOPICS: dict[str, Callable[[dict[str, Any]], Draft]] = {
    "scenarios": scenarios,
    "elevation": elevation,
    "baseline": baseline,
    "comparison": comparison,
    "paths": paths,
    "track": track,
}
