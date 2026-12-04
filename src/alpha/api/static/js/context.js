// Conditions and equipment the user notes for an activity (Phase 12.1): toggle
// chips from fixed lists (alpha.domain.track). Every click saves the whole
// list of its category; nothing is typed, so nothing free-form is stored.

import { el } from "./dom.js";
import { t } from "./i18n.js";

export const CONDITIONS = [
  ["dry", "dry"], ["wet", "wet"], ["mud", "mud"], ["snow", "snow"],
  ["ice", "ice"], ["hot", "hot"], ["cold", "cold"], ["windy", "windy"],
];
export const EQUIPMENT = [
  ["poles", "poles"], ["heavy_boots", "heavy boots"], ["trail_shoes", "trail shoes"],
  ["traction", "microspikes / crampons"], ["winter_gear", "winter gear"],
];

export const SEASONS = [["winter", "winter"], ["spring", "spring"], ["summer", "summer"], ["autumn", "autumn"]];
export const seasonColour = (s) => `var(--season-${s || "none"}, var(--e-none))`;

export const seasonLabel = (value) => t((SEASONS.find(([v]) => v === value) || [, value])[1]);
export const conditionLabel = (value) => t((CONDITIONS.find(([v]) => v === value) || [, value])[1]);
export const equipmentLabel = (value) => t((EQUIPMENT.find(([v]) => v === value) || [, value])[1]);

// The season and the user's notes as one short text ("" when there is none).
export function contextText(record) {
  return [
    record.season ? seasonLabel(record.season) : null,
    ...(record.conditions || []).map(conditionLabel),
    ...(record.equipment || []).map(equipmentLabel),
  ].filter(Boolean).join(" · ");
}

// save(body) -> Promise: sends { conditions: [...] } or { equipment: [...] }.
export function contextPicker(record, save, { compact = false } = {}) {
  const row = (title, field, options, chosen) => {
    const selected = new Set(chosen);
    const chips = options.map(([value, label]) => {
      const chip = el("button", { type: "button", class: "chip", "aria-pressed": String(selected.has(value)) }, t(label));
      chip.addEventListener("click", async () => {
        if (selected.has(value)) selected.delete(value); else selected.add(value);
        chip.setAttribute("aria-pressed", String(selected.has(value)));
        const ordered = options.map(([v]) => v).filter((v) => selected.has(v));
        for (const c of chips) c.disabled = true;
        try { await save({ [field]: ordered }); } finally { for (const c of chips) c.disabled = false; }
      });
      return chip;
    });
    return el("div", { class: "chip-row" }, el("span", { class: "chip-title" }, title), ...chips);
  };
  return el("div", { class: "context" + (compact ? " compact" : "") },
    row(t("Conditions"), "conditions", CONDITIONS, record.conditions || []),
    row(t("Equipment"), "equipment", EQUIPMENT, record.equipment || []));
}
