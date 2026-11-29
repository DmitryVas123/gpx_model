// The personal speeds view.

import { api, state } from "./api.js";
import { el, showError } from "./dom.js";
import { explainBlock } from "./explain.js";
import { t } from "./i18n.js";
import { factorLine, routeGates } from "./infographics.js";

export function renderSpeeds(view) {
  const pictures = el("div", {}, el("p", { class: "muted" }, t("Loading…")));
  view.replaceChildren(el("div", { class: "page" },
    el("section", { class: "card" },
      el("h2", {}, t("Personal speeds") + " ", el("span", { class: "tag" }, t("fitted"))),
      el("p", { class: "muted" }, t("Fitted from your normal-effort activities: how much faster or slower than the "
        + "DIN 33466 standard hiker you walk, and how well that predicts a route left out. Set the effort of an "
        + "activity in its details.")),
      pictures,
      el("h3", {}, t("In words")),
      explainBlock("/baseline/explanation", new URLSearchParams({ elevation: state.elevation }),
        t("Refresh"), { autoload: true }))));
  api(`/baseline?${new URLSearchParams({ elevation: state.elevation })}`).then((report) => {
    const line = factorLine(report);
    pictures.replaceChildren(...[
      el("h3", {}, t("Your speed factor") + " ", el("span", { class: "tag" }, t("fitted"))),
      line || el("p", { class: "muted" }, t("No fitted activities yet.")),
      el("h3", {}, t("Routes the models need")),
      routeGates(report),
    ]);
  }).catch((e) => showError(pictures, e));
}
