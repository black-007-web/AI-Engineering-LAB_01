/* K7X AI: analysis results (CSV tables and charts, image/OCR output) plus saving and reopening them.
   Every number shown here was computed by the backend (Pandas). Nothing is calculated in the browser.
   All text goes through textContent / text nodes, never innerHTML. */
import { api, h, $, msg } from "./api.js";
import { barChart } from "./k7x-charts.js";

const cell = (v) => (v == null ? "–" : typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 6 }) : String(v));

/* the computed result as an accessible table */
export function resultTable(result) {
  const { columns = [], rows = [] } = result;
  const note = result.truncated
    ? `Showing ${rows.length} of ${result.row_count} result rows.`
    : result.filtered_rows != null && result.total_rows != null
      ? `${result.filtered_rows.toLocaleString()} of ${result.total_rows.toLocaleString()} rows used.`
      : "";
  return h("figure", { class: "chart tbl" },
    h("figcaption", {}, result.title || "Result", note ? h("span", { class: "dim" }, note) : null),
    h("div", { class: "tbl-wrap", tabindex: "0", role: "region", "aria-label": result.title || "Result table" },
      h("table", {},
        h("thead", {}, h("tr", {}, ...columns.map((c) => h("th", { scope: "col" }, c)))),
        h("tbody", {}, ...rows.map((r) => h("tr", {}, ...r.map((v, i) => h("td", { class: typeof v === "number" ? "num" : "", "data-col": columns[i] }, cell(v)))))))));
}

function saveButton(payload) {
  const btn = h("button", { class: "fb-btn save", type: "button", "aria-label": "Save this analysis", title: "Save this analysis" }, "Save");
  btn.addEventListener("click", async () => {
    btn.disabled = true; btn.textContent = "Saving…";
    try {
      await api("/api/v1/analysis/saved", { method: "POST", json: payload, track: false });
      btn.textContent = "Saved ✓";
    } catch (x) {
      btn.disabled = false; btn.textContent = x.status === 503 ? "Unavailable" : "Save failed";
      setTimeout(() => (btn.textContent = "Save"), 2500);
    }
  });
  return btn;
}

/* extra UI under a bot answer for the csv / vision / ocr routes; null for normal chat and document answers */
export function renderAnalysis(data, { question, conversationId } = {}) {
  const a = data?.analysis;
  if (!a) return null;
  const title = (question || "Analysis").slice(0, 80);
  const base = { kind: a.kind, title, question: question || null, conversation_id: conversationId || null };

  if (a.kind === "csv" && a.result) {
    const r = a.result;
    const kids = [resultTable(r)];
    if (r.chart?.labels?.length > 1) kids.push(barChart(r.chart.title || r.title, r.chart.labels, r.chart.values, r.chart.value_label));
    const files = (a.datasets || []).map((d) => d.title).filter(Boolean).join(", ");
    return h("div", { class: "analysis csv" },
      files ? h("p", { class: "note" }, "Calculated exactly from ", h("b", {}, files), a.explained_by_llm ? "." : ". The explanation model was unavailable, so only the calculation is shown.") : null,
      ...kids,
      h("div", { class: "fb" }, saveButton({ ...base, result: { answer: data.answer, analysis: a } })));
  }
  if (a.kind === "vision" || a.kind === "ocr") {
    return h("div", { class: "analysis" },
      a.degraded_to_ocr ? h("p", { class: "note" }, "The visual model was unavailable, so this answer uses only the text read from the file.") : null,
      h("div", { class: "fb" }, saveButton({ ...base, result: { answer: data.answer, analysis: a } })));
  }
  return null;
}

/* ---------- saved analyses dialog ---------- */
export function initSaved() {
  const dlg = $("#saved-dialog"), open = $("#saved-open");
  if (!dlg || !open) return;
  const list = $("#saved-list"), view = $("#saved-view"), err = $("#saved-msg");

  async function load() {
    msg(err, "", ""); view.replaceChildren(); list.replaceChildren(h("li", { class: "soft" }, "Loading…"));
    try {
      const { analyses } = await api("/api/v1/analysis/saved", { track: false });
      list.replaceChildren(...(analyses.length ? analyses.map(item) : [h("li", { class: "soft" }, "Nothing saved yet. Use Save under an analysis result.")]));
    } catch (x) { list.replaceChildren(); msg(err, "error", x.message); }
  }
  function item(a) {
    const show = h("button", { class: "btn ghost sm", type: "button" }, a.title);
    show.addEventListener("click", async () => {
      msg(err, "", "");
      try {
        const full = await api("/api/v1/analysis/saved/" + encodeURIComponent(a.id), { track: false });
        const r = full.result || {};
        view.replaceChildren(
          h("h3", {}, full.title),
          h("p", {}, r.answer || ""),
          r.analysis?.result ? resultTable(r.analysis.result) : null,
          r.analysis?.result?.chart?.labels?.length > 1 ? barChart(r.analysis.result.chart.title, r.analysis.result.chart.labels, r.analysis.result.chart.values, r.analysis.result.chart.value_label) : null);
      } catch (x) { msg(err, "error", x.message); }
    });
    const del = h("button", { class: "fb-btn", type: "button", "aria-label": "Delete " + a.title }, "✕");
    del.addEventListener("click", async () => {
      try { await api("/api/v1/analysis/saved/" + encodeURIComponent(a.id), { method: "DELETE", track: false }); view.replaceChildren(); load(); }
      catch (x) { msg(err, "error", x.message); }
    });
    return h("li", { class: "saved-item" }, show, h("small", { class: "dim" }, `${a.kind} · ${new Date(a.created_at).toLocaleDateString()}`), del);
  }
  open.addEventListener("click", () => { typeof dlg.showModal === "function" ? dlg.showModal() : dlg.setAttribute("open", ""); load(); });
  $("#saved-close").addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
}
