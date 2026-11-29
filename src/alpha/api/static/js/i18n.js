// Every text on the page goes through t() (Phase 11). The English text is the
// key; a language dictionary maps it to its translation, and anything missing
// stays English. {name} placeholders are filled from `vars`.
//
// German follows in step 11.2: add a dictionary here and a switch in the
// header. ALPHA's own notes, warnings, and caveats come from the server and
// stay English.

const DICTIONARIES = {
  en: {},
};

const STORAGE_KEY = "alpha.language";
let language = "en";
try {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved && saved in DICTIONARIES) language = saved;
} catch { /* storage blocked: English */ }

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
  try { localStorage.setItem(STORAGE_KEY, code); } catch { /* not kept */ }
}

// The language name the explanation API accepts (alpha.explain.LANGUAGES).
export function explanationLanguage() {
  return { en: "English", de: "German" }[language] || "English";
}
