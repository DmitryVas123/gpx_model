// The smaller views: personal speeds, and progress (filled in step 11.4).

import { state } from "./api.js";
import { el } from "./dom.js";
import { explainBlock } from "./explain.js";
import { t } from "./i18n.js";

export function renderSpeeds(view) {
  view.replaceChildren(el("div", { class: "page" },
    el("section", { class: "card" },
      el("h2", {}, t("Personal speeds") + " ", el("span", { class: "tag" }, t("fitted"))),
      el("p", { class: "muted" }, t("Fitted from your normal-effort activities: how much faster or slower than the "
        + "DIN 33466 standard hiker you walk, and how well that predicts a route left out. Set the effort of an "
        + "activity in its details.")),
      explainBlock("/baseline/explanation", new URLSearchParams({ elevation: state.elevation }),
        t("Refresh"), { autoload: true }))));
}

export function renderProgress(view) {
  view.replaceChildren(el("div", { class: "page" },
    el("section", { class: "card" },
      el("h2", {}, t("Progress")),
      el("p", { class: "muted" }, t("Coming next: your speed over time, volume per month, repeated routes, and "
        + "personal bests (Phase 11.3 and 11.4).")))));
}
