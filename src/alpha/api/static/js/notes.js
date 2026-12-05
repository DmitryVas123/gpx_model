// Notes the server writes in English (scenarios, comparison, progress, weather,
// the explanation boundary), shown in the page language (UX review F2). Fixed
// notes are keys of the dictionary (INDIRECT_KEYS); notes with values are
// matched by the patterns below. A note that matches nothing stays English.

import { num } from "./dom.js";
import { currentLanguage, t } from "./i18n.js";

const decimal = (v) => num(Number(v), String(v).split(".")[1]?.length || 0);

// Short names for warning and check codes (the message says the details).
export const ISSUE_LABELS = {
  KIND_GUESSED: "Kind guessed", KIND_INFERRED: "Kind guessed", ELEVATION_SOURCE_INFERRED: "Elevation source guessed",
  NO_TIMES: "No times", LIKELY_DUPLICATE: "Likely duplicate", MISSING_ELEVATION: "Missing elevation",
  MISSING_TIMESTAMPS: "Missing times", INSUFFICIENT_POINTS: "Too few points", INVALID_COORDINATE: "Invalid coordinates",
  NON_MONOTONIC_TIME: "Times out of order", ELEVATION_DRIFT: "Elevation drift", NO_TRACKS: "No tracks",
  RECORDING_GAP: "Recording gap", GPS_JUMP_DETECTED: "GPS jumps", ELEVATION_SPIKE_DETECTED: "Elevation spikes",
  DUPLICATE_POINTS: "Repeated points", SOURCE_SEGMENT_GAP: "Gap between parts", GRADIENT_OUTLIER: "Very steep bins",
};
export const issueLabel = (code) => t(ISSUE_LABELS[code] || code);

const PATTERNS = [
  [/^(?:Track )?kind '(\w+)' was guessed from the data; confirm or correct it\.?$/i,
    (m) => t("Kind “{kind}” was guessed from the data; confirm or correct it.", { kind: t(m[1]) })],
  [/^Elevation source '(\w+)' was guessed from the data; confirm or correct it\.$/,
    (m) => t("Elevation source “{source}” was guessed from the data; confirm or correct it.", { source: m[1] })],
  [/^an activity without times: no time values$/, () => t("An activity without times: no time values.")],
  [/^looks like #(\d+): same start time and length$/, (m) => t("Looks like #{id}: same start time and length.", { id: m[1] })],
  [/^looks like #(\d+) \(start (\d+) min apart, length ([\d.]+)% different\)$/,
    (m) => t("Looks like #{id} (start {min} min apart, length {pct} % different).", { id: m[1], min: m[2], pct: decimal(m[3]) })],
  [/^(\d+) step\(s\) longer than ([\d.]+) s \(total (\d+) s\); recording paused or signal lost\.$/,
    (m) => t("{n} pauses longer than {limit} s (together {total} s): recording paused or signal lost.",
      { n: m[1], limit: m[2], total: m[3] })],
  [/^(\d+) step\(s\) faster than ([\d.]+) m\/s, covering (\d+) m; possible GPS jumps or motorised transport\.$/,
    (m) => t("{n} steps faster than {limit} m/s, together {m} m: possible GPS jumps or motorised transport.",
      { n: m[1], limit: decimal(m[2]), m: m[3] })],
  [/^(\d+) step\(s\) change elevation faster than ([\d.]+) m\/s\.$/,
    (m) => t("{n} steps change elevation faster than {limit} m/s.", { n: m[1], limit: decimal(m[2]) })],
  [/^(\d+) point\(s\) repeat the previous point exactly\.$/,
    (m) => t("{n} points repeat the previous point exactly.", { n: m[1] })],
  [/^(\d+) of (\d+) points have no elevation \(coverage (\d+)%\)\.$/,
    (m) => t("{n} of {all} points have no elevation (coverage {pct} %).", { n: m[1], all: m[2], pct: m[3] })],
  [/^(\d+) of (\d+) points have no timestamp; time metrics will be unknown\.$/,
    (m) => t("{n} of {all} points have no timestamp; time values are unknown.", { n: m[1], all: m[2] })],
  [/^(\d+) profile bin\(s\) steeper than ([\d.]+) %; values are kept, check the elevation data\.$/,
    (m) => t("{n} sections of 50 m steeper than {limit} %; values are kept, check the elevation data.",
      { n: m[1], limit: m[2] })],
  [/^([AB]): time metrics are unknown \((planned route|no complete timestamps)\)\.$/,
    (m) => t("{label}: time metrics are unknown ({reason}).", { label: m[1], reason: t(m[2]) })],
  [/^([AB]): elevation metrics are unknown \(incomplete elevation\)\.$/,
    (m) => t("{label}: elevation metrics are unknown (incomplete elevation).", { label: m[1] })],
  [/^Elevation sources differ \((\w+) vs (\w+)\); ascent and gradients may not be directly comparable\.$/,
    (m) => t("Elevation sources differ ({a} vs {b}); ascent and gradients may not be directly comparable.",
      { a: m[1], b: m[2] })],
  [/^Comparing an? (\w+) track with an? (\w+) track; distances follow the recorded or planned line, which may differ from the path actually walked\.$/,
    (m) => t("Comparing a track of kind {a} with one of kind {b}; distances follow the recorded or planned line, "
      + "which may differ from the path actually walked.", { a: t(m[1]), b: t(m[2]) })],
  [/^'(.+)' are published reference values for an average hiker on marked trails, not personal values\.$/,
    (m) => t("'{label}' are published reference values for an average hiker on marked trails, not personal values.",
      { label: t(m[1]) })],
  [/^'(.+)' are fitted from your own recorded activities; they describe how you walked then, under those conditions and efforts\.$/,
    (m) => t("'{label}' are fitted from your own recorded activities; they describe how you walked then, "
      + "under those conditions and efforts.", { label: m[1] })],
  [/^The range \(([\d.]+)x to ([\d.]+)x (your )?speed\) shows sensitivity to pace only, not to delays or conditions\.$/,
    (m) => t("The range (x{lo} to x{hi} speed) shows sensitivity to pace only, not to delays or conditions.",
      { lo: decimal(m[1]), hi: decimal(m[2]) })],
  [/^([\d.]+) km of the route is steeper than 25 %\. The method uses only total distance, ascent, and descent, so steepness beyond that is not modelled\.$/,
    (m) => t("{km} km of the route is steeper than 25 %. The method uses only total distance, ascent, and descent, "
      + "so steepness beyond that is not modelled.", { km: decimal(m[1]) })],
  [/^Personal speeds: model '(.+)', fitted on (\d+) activities on (\d+) routes \(effort '(.+)'\); leave-one-route-out error median (\d+)%\.$/,
    (m) => t("Personal speeds: model '{model}', fitted on {n} activities on {r} routes (effort '{effort}'); "
      + "leave-one-route-out error median {e} %.", { model: m[1], n: m[2], r: m[3], effort: t(m[4]), e: m[5] })],
  [/^(\d+) activities have no start time: not in months\.$/,
    (m) => t("{n} activities have no start time: not in months.", { n: m[1] })],
  [/^No band: the personal model is not fitted \((\d+) of (\d+) routes with effort '(.+)'\)\.$/,
    (m) => t("No band: the personal model is not fitted ({n} of {need} routes with effort '{effort}').",
      { n: m[1], need: m[2], effort: t(m[3]) })],
];

export function noteText(text) {
  if (currentLanguage() === "en") return text;
  const fixed = t(text);
  if (fixed !== text) return fixed;
  for (const [pattern, render] of PATTERNS) {
    const m = pattern.exec(text);
    if (m) return render(m);
  }
  return text;
}
