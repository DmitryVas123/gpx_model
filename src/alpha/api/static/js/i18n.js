// Every text on the page goes through t() (Phase 11). The English text is the
// key; a language dictionary maps it to its translation, and anything missing
// stays English. {name} placeholders are filled from `vars`.
//
// ALPHA's own notes, warnings, and caveats come from the server and stay
// English; explanations follow the page language (explanationLanguage).

import de from "./i18n-de.js";

const DICTIONARIES = { en: {}, de };
export const LANGUAGE_NAMES = { en: "English", de: "Deutsch" };

// Keys passed to t() through variables (tab names, kinds, efforts, categories,
// labels). Listed so the test can check that every language has them.
export const INDIRECT_KEYS = [
  // the trip notes (report.TRIP_NOTES)
  "Each day is estimated on its own, with the same assumptions: tiredness or recovery from earlier days is not in the estimate.",
  "Day n is on the trip's first date plus n - 1 days; without a first date there are no dates and no daylight.",
  "Totals add up the days that have the value and say how many days they cover.",
  "Estimates are not schedules: daylight, weather, and conditions are yours to check.",
  "Overview", "Map & profile", "Paths", "Elevation", "Scenarios",
  "planned", "activity", "unknown", "easy", "normal", "hard", "all", "not stated",
  "up", "down", "same way", "other way round", "unclear",
  "footpath", "track", "road", "steps", "cycle way", "other way",
  "unpaved", "paved", "no surface mapped", "no mapped way near", "outside the OpenStreetMap data",
  "Distance", "Distance 3D", "Ascent", "Descent", "Lowest point", "Highest point",
  "Elapsed time", "Moving time",
  "Longest", "Most ascent", "Longest moving time", "Fastest climb",
  "not enough data", "not identifiable",
  "Colours: automatic", "Colours: light", "Colours: dark",
  "dry", "wet", "mud", "snow", "ice", "hot", "cold", "windy",
  "poles", "heavy boots", "trail shoes", "microspikes / crampons", "winter gear", "snow or ice",
  "winter", "spring", "summer", "autumn", "Season", "undated",
  "Add conditions", "Add equipment",
  "Side by side, not ranked: steep distance is steeper than 25 % up or down; estimated moving times exclude breaks; path types are as mapped in OpenStreetMap. Which route suits the day is your decision.",
  "Estimated moving time of the plan (no breaks) next to the recorded moving time. The activity may have taken a different line or conditions than planned; the difference is what happened, not a judgement.",
  "start", "top of a climb", "bottom of a descent", "highest point", "end", "turnaround", "back at the start", "before sunrise", "after sunset", "dark", "civil dawn", "sunrise", "sunset", "civil dusk", "Sunrise and sunset at the route's start for this date, in this computer's time zone, for a sea-level horizon: mountains can hide the sun earlier, and a summit sees it longer. Civil dusk: about when it gets too dark to see without a lamp in open terrain; earlier in a forest or a valley.", "Clock times: the start time you gave plus the estimated time; breaks and delay are spread in proportion to the moving time, so the end includes them all. An estimate, not a schedule; daylight and conditions are yours to check.", "Moving time from the start, by the same method and speeds as the scenarios, applied to the route up to each point. Breaks and delay are not placed along the route; add your own. Times are estimates, not a schedule to keep.",
  "Elevation source guessed", "Recording gap", "GPS jumps", "Elevation spikes", "Repeated points", "Gap between parts", "Very steep bins", "DIN 33466 standard",
  "Kind guessed", "No times", "Likely duplicate", "Missing elevation", "Missing times", "Too few points", "Invalid coordinates", "Times out of order", "Elevation drift", "No tracks",
  // texts the server writes (notes.js, scenarios)
  "Speed factor (observed): the DIN 33466 moving time at the standard speeds divided by your recorded moving time; above 1 is faster than the standard hiker. It compares activities on different routes, so terrain explains part of the differences.",
  "The band is your fitted personal factor and the 95 % range for one new hike (alpha baseline). ALPHA shows the points; it does not claim a trend over time.",
  "Fastest climb: net ascent over the time spent on the climb section, stops included.",
  "Months are calendar months of the start time in UTC.",
  "Seasons are meteorological (whole months; winter is December to February in the northern hemisphere, June to August in the southern one). Conditions and equipment are your own notes; ALPHA does not judge them.",
  "Repeated routes come from activities linked to the same planned route (Followed plan); none has two or more yet.",
  "Same line: activities that each follow the other's line for at least the share shown, recognised by their shape (provisional thresholds). Calculated, not linked: your personal speeds still group routes by the linked plan.",
  "Pacing is calculated from your recording: moving time for every 50 m of the way, with stops and recording gaps counted apart as not moving.",
  "The speed factor of a part is the time a standard hiker (DIN 33466) needs for its distance, ascent, and descent, divided by your moving time there: above 1 is faster than the standard hiker. Last against first compares the two for their terrain; it does not say why one was slower (tiredness, path surface, weather, or a short stop not recognised as one all look the same).",
  "On generated hikes without any slowdown, last against first ranged from about 0.82 to 1.07 in three parts: a single hike in that range shows no difference ALPHA can tell apart from chance.",
  "Each walk is matched to this activity's line every 50 m; its moving and not-moving time go to the stretch of the line it was on. Time more than 50 m from the line counts as outside the line.",
  "The speed factor of a stretch is the time a standard hiker (DIN 33466) needs for the stretch in the walk's direction, divided by the walk's moving time there; unknown where the walk covered less than 80 % of the stretch. The minutes compare a walk the same way round with this activity. It shows where a walk took longer, not why.",
  "On generated repeats by the same hiker, a stretch's moving time against this activity's ranged from about 0.90 to 1.12 times in five stretches (0.92 to 1.08 in three, 0.85 to 1.16 in ten): a difference in that range is not distinguishable from chance. Differences outside it are marked.",
  "no timestamps",
  "Climb at km {from}–{to}, +{gain}: walked up on 1 occasion",
  "Climb at km {from}–{to}, +{gain}: walked up on {n} occasions",
  "The same climb is found by shape: an uphill climb section of another activity that runs within 50 m of this one for at least 80 % of both. A walk that joined the climb partway, or went on climbing beyond it, has a different climb section and is not listed.",
  "Moving time leaves out stops on the climb; elapsed time includes them. The rate is the climb's net gain per moving hour. The speed factor is the time a standard hiker (DIN 33466) needs for the climb, divided by the moving time: above 1 is faster than the standard.",
  "On generated repeats by the same hiker, the moving time on one climb ranged from about 0.91 to 1.10 times another walk's: a difference in that range is not distinguishable from day-to-day pace. Differences outside it are marked. It shows how long a walk took, not why.",
  "Repeated climbs: uphill climb sections of different activities that run within 50 m of each other for at least 80 % of both; times on the climb only. Between walks by the same hiker, about 0.91 to 1.10 times is day-to-day pace.",
  "Climb at km {from}–{to}, +{gain}: walked up on 1 other occasion",
  "Climb at km {from}–{to}, +{gain}: walked up on {n} other occasions",
  "Reanalysis: modelled weather for a grid cell of about 11 km around the track, at the cell's own elevation. Weather on the trail can differ, most of all in the mountains.",
  "ALPHA shows the weather of a past activity only. It gives no forecast and does not judge conditions; the values are not used in any other calculation.",
  "ALPHA explains its own calculations only. Real hiking time also depends on things ALPHA does not know, such as the conditions on the day, and ALPHA does not judge whether a route is safe.",
  "Differences describe the tracks only; they say nothing about conditions, technical difficulty, or safety.",
  "Estimates follow from the stated assumptions only. Real time also depends on terrain, weather, snow, load, fitness, route-finding, and breaks.",
  "No breaks are included (break time 0).",
  "Fitted on generated test hikes (synthetic profile): these speeds describe no real person.",
  "The faster/slower range is your own variation between hikes (95 %, one new hike), not a fixed percentage.",
  "This activity is part of the fit, so its observed time is not an independent check of the estimate.",
  "faster",
  "baseline",
  "slower",
  "same track",
  "linked activity",
  "preset",
  "fitted",
  "user",
  "planned route",
  "no complete timestamps",
  "GPS",
  "barometer",
  "the route planner's terrain model",
  "a terrain model",
  "not stated in the file",
];

const STORAGE_KEY = "alpha.language";
let language = "en";
try {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved && saved in DICTIONARIES) language = saved;
} catch { /* storage blocked: English */ }
// ?lang=de in the address wins (bookmarks) and is remembered.
const asked = new URLSearchParams(location.search).get("lang");
if (asked && asked in DICTIONARIES) {
  language = asked;
  try { localStorage.setItem(STORAGE_KEY, asked); } catch { /* not kept */ }
}
document.documentElement.lang = language;

export function t(text, vars = {}) {
  const template = DICTIONARIES[language][text] ?? text;
  return template.replace(/\{(\w+)\}/g, (all, name) => (name in vars ? String(vars[name]) : all));
}

export function currentLanguage() {
  return language;
}

export function languages() {
  return Object.keys(DICTIONARIES);
}

export function setLanguage(code) {
  if (!(code in DICTIONARIES)) return;
  language = code;
  document.documentElement.lang = code;
  try { localStorage.setItem(STORAGE_KEY, code); } catch { /* not kept */ }
}

// The language name the explanation API accepts (alpha.explain.LANGUAGES).
export function explanationLanguage() {
  return { en: "English", de: "German" }[language] || "English";
}
