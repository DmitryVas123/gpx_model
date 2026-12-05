// Notes the server writes in English (scenarios, comparison, progress, weather,
// the explanation boundary), shown in the page language (UX review F2). Fixed
// notes are keys of the dictionary (INDIRECT_KEYS); notes with values are
// matched by the patterns below. A note that matches nothing stays English.

import { num } from "./dom.js";
import { currentLanguage, t } from "./i18n.js";

const decimal = (v) => num(Number(v), String(v).split(".")[1]?.length || 0);

const PATTERNS = [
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
      { label: m[1] })],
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
