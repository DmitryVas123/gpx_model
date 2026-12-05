// Explanations (Phase 8, ADR-020). The template explanation appears at once.
// "Reword with local model" asks the Ollama model on this computer; ALPHA shows
// its text only if every number matches the report, otherwise the template
// with the reasons.

import { api } from "./api.js";
import { button, el, showError } from "./dom.js";
import { explanationLanguage, t } from "./i18n.js";
import { noteText } from "./notes.js";

export function explainBlock(path, query, label, { autoload = false } = {}) {
  const box = el("div", { class: "explain" });
  const out = el("div", {});
  const load = async (llm) => {
    const q = new URLSearchParams(query);
    q.set("language", explanationLanguage());
    if (llm) q.set("llm", "true");
    // Rewording keeps the template visible until the checked text arrives,
    // and can be cancelled (the first request also loads the model).
    const abort = new AbortController();
    const status = el("p", { class: "muted" },
      llm ? t("Asking the local model; the first request also loads it (up to a minute)…") : t("Loading…"));
    if (llm) {
      const row = out.querySelector(".reword-row");
      row?.remove();
      status.append(" ", button(t("Cancel"), () => abort.abort()));
      out.append(status);
      try { renderExplanation(out, await api(`${path}?${q}`, { signal: abort.signal }), () => load(true)); } catch (e) {
        status.className = abort.signal.aborted ? "muted" : "error";
        status.textContent = abort.signal.aborted ? t("Cancelled: the template text stays.") : String(e.message || e);
        if (row) out.append(row);
      }
      return;
    }
    out.replaceChildren(status);
    try { renderExplanation(out, await api(`${path}?${q}`), () => load(true)); } catch (e) { showError(out, e); }
  };
  box.append(el("div", { class: "row" }, button(label, () => load(false), {}, "explain")), out);
  if (autoload) load(false);
  return box;
}

function renderExplanation(out, x, reword) {
  const parts = x.statements.map((st) => el("p", st.caveat ? { class: "muted" } : {}, st.text));
  parts.push(el("p", { class: "muted" }, x.source === "model"
    ? t("Worded by the local model {model}; every number was checked against ALPHA's report.", { model: x.model })
    : t("Explained by ALPHA's templates.")));
  for (const r of x.fallback_reasons) parts.push(el("p", { class: "warn" }, t("The model's text was not used: ") + r));
  for (const n of x.notes) parts.push(el("p", { class: "muted" }, t("Note: ") + n));
  parts.push(el("p", { class: "muted" }, noteText(x.boundary)));
  if (x.source === "template" && explanationLanguage() !== "English") {
    parts.push(el("p", { class: "muted" }, t("ALPHA's own explanations are in English; “Reword with local model” "
      + "can give them in German, checked against the same numbers.")));
  }
  if (x.source === "template") {
    const status = el("span", { class: "muted", role: "status" });
    parts.push(el("div", { class: "row reword-row" }, button(t("Reword with local model"), reword, {}, "reword"),
      button(t("Check local model"), () => checkModel(status), {}, "info"), status));
  }
  out.replaceChildren(...parts);
}

// Phase 13.6: is Ollama running with the model, on the GPU? Asked only on a click.
async function checkModel(out) {
  out.textContent = t("Asking Ollama…");
  try {
    const m = await api("/llm/status");
    if (!m.reachable || !m.model_installed) { out.textContent = m.problem; out.className = "warn"; return; }
    out.className = "muted";
    out.textContent = !m.model_loaded ? t("Ollama {v} is running; {model} loads on the next request.", { v: m.version, model: m.model })
      : m.on_gpu ? t("Ollama {v} is running; {model} is loaded on the GPU.", { v: m.version, model: m.model })
        : t("{model} is loaded on the CPU only (slower). To use the GPU, restart Ollama or the computer.", { model: m.model });
  } catch (e) { out.textContent = String(e.message || e); out.className = "error"; }
}
