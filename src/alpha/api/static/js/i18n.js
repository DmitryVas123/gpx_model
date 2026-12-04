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
  "Overview", "Map & profile", "Paths", "Elevation", "Scenarios",
  "planned", "activity", "unknown", "easy", "normal", "hard", "all", "not stated",
  "up", "down",
  "footpath", "track", "road", "steps", "cycle way", "other way",
  "unpaved", "paved", "no surface mapped", "no mapped way near", "outside the OpenStreetMap data",
  "Distance", "Distance 3D", "Ascent", "Descent", "Lowest point", "Highest point",
  "Elapsed time", "Moving time",
  "Longest", "Most ascent", "Longest moving time", "Fastest climb",
  "not enough data", "not identifiable",
  "Colours: automatic", "Colours: light", "Colours: dark",
  "dry", "wet", "mud", "snow", "ice", "hot", "cold", "windy",
  "poles", "heavy boots", "trail shoes", "microspikes / crampons", "winter gear",
  "winter", "spring", "summer", "autumn", "Season", "undated",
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
