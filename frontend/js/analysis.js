/* K7X AI: analysis results (CSV tables and charts, image/OCR output) plus saving and reopening them.
   Every number shown here was computed by the backend (Pandas). Nothing is calculated in the browser.
   All text goes through textContent / text nodes, never innerHTML. */
import { api, h, $, msg } from "./api.js";
import { barChart } from "./k7x-charts.js";

/* display only: 2 decimals for larger numbers, up to 4 for small ones. Copy and CSV keep full precision. */
const cell = (v) => (v == null ? "–" : typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: Math.abs(v) >= 100 ? 2 : 4 }) : String(v));

function csvText(result) {
  const quote = (value) => {
    const text = value == null ? "" : String(value);
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return [result.columns || [], ...(result.rows || [])]
    .map((row) => row.map(quote).join(","))
    .join("\r\n");
}

function resultActions(result) {
  const partial = Boolean(result.truncated);
  const copyLabel = partial ? "Copy shown rows" : "Copy table";
  const downloadLabel = partial ? "Download shown rows CSV" : "Download CSV";
  const copy = h("button", { class: "btn ghost sm", type: "button", "aria-label": copyLabel }, copyLabel);
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(csvText(result));
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Copy failed";
    }
    setTimeout(() => { copy.textContent = copyLabel; }, 1800);
  });

  const download = h("button", { class: "btn ghost sm", type: "button", "aria-label": downloadLabel }, downloadLabel);
  download.addEventListener("click", () => {
    const filename = String(result.title || "analysis")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60) || "analysis";
    const blob = new Blob(["\uFEFF", csvText(result)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const suffix = partial ? "-partial" : "";
    const anchor = h("a", { href: url, download: `${filename}${suffix}.csv`, hidden: "" });
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  });

  return h("div", { class: "analysis-actions", role: "group", "aria-label": "Result export actions" }, copy, download);
}

const OPERATION_LABEL = {
  aggregate: "Grouped summary", pivot: "Pivot table", count_rows: "Row count", top_n: "Top rows",
  value_counts: "Value counts", describe: "Statistics", correlation: "Correlation",
};
const OP_SYMBOL = { "==": "is", "!=": "is not", ">": ">", ">=": "≥", "<": "<", "<=": "≤", contains: "contains", in: "in", between: "between" };
const filterText = (f) => `${f.column} ${OP_SYMBOL[f.op] || f.op} ${Array.isArray(f.value) ? f.value.join(" – ") : f.value}`;
const chip = (text, cls = "") => h("span", { class: "chip " + cls }, text);

/* the filters and settings behind a result, so every number can be read in context */
function contextChips(result) {
  const spec = result.spec || {};
  const chips = [];
  (spec.filters || []).forEach((f) => chips.push(chip(filterText(f), "filter")));
  Object.entries(spec.metric_filters || {}).forEach(([metric, list]) =>
    (list || []).forEach((f) => chips.push(chip(`${metric}: ${filterText(f)}`, "filter"))));
  if (spec.time_grain) chips.push(chip(`by ${spec.time_grain}`));
  return chips;
}

/* one or a few computed numbers (no grouping): shown as large tiles instead of a one-row table */
function kpiTiles(result) {
  const { columns = [], rows = [] } = result;
  if (rows.length !== 1 || columns.length > 6 || !rows[0].every((v) => typeof v === "number")) return null;
  return h("div", { class: "res-tiles" }, ...columns.map((column, i) =>
    h("div", { class: "res-tile" }, h("span", { class: "res-tile-l" }, column.replace(/_/g, " ")), h("strong", { class: "res-tile-n" }, cell(rows[0][i])))));
}

/* the computed result as an accessible, structured table */
export function resultTable(result) {
  const { columns = [], rows = [] } = result;
  const pivot = result.pivot;
  const labelCols = pivot ? pivot.row_label_count : 0;
  const note = result.truncated
    ? `Showing ${rows.length} of ${result.row_count} result rows.`
    : result.filtered_rows != null && result.total_rows != null
      ? `${result.filtered_rows.toLocaleString()} of ${result.total_rows.toLocaleString()} rows used`
      : "";

  const header = h("header", { class: "res-head" },
    h("div", { class: "res-kind" }, chip(OPERATION_LABEL[result.operation] || "Result", "kind"),
      note ? h("span", { class: "dim" }, note) : null),
    h("h4", { class: "res-title" }, result.heading || result.title || "Result"),
    contextChips(result).length ? h("div", { class: "chips" }, ...contextChips(result)) : null);

  const tiles = kpiTiles(result);
  if (tiles) return h("figure", { class: "chart tbl res" }, header, tiles, resultActions(result));

  /* pivot heatmap: shade body cells by their size within the table (totals excluded) */
  let max = 0;
  if (pivot) {
    const body = pivot.totals ? rows.slice(0, -1) : rows;
    body.forEach((row) => row.slice(labelCols).forEach((v, i) => {
      if (typeof v === "number" && !/^Total/.test(columns[labelCols + i])) max = Math.max(max, v);
    }));
  }
  const head = h("thead", {}, h("tr", {}, ...columns.map((column, i) =>
    h("th", { scope: "col", class: (i < Math.max(labelCols, 1) ? "lead " : "") + (typeof rows[0]?.[i] === "number" ? "num" : "") }, column))));
  const body = h("tbody", {}, ...rows.map((row, rowIndex) =>
    h("tr", { class: pivot?.totals && rowIndex === rows.length - 1 ? "total-row" : "" },
      ...row.map((value, index) => {
        const props = { class: typeof value === "number" ? "num" : "", "data-col": columns[index] };
        if (index < Math.max(labelCols, 1)) props.class += " lead";
        if (max > 0 && typeof value === "number" && index >= labelCols && !/^Total/.test(columns[index]) && !(pivot.totals && rowIndex === rows.length - 1)) {
          props.class += " pv-cell";
          props.style = `--heat:${(value / max).toFixed(3)}`;
        }
        return h("td", props, cell(value));
      }))));
  const wrapper = h("div", { class: "tbl-wrap", tabindex: "0", role: "region", "aria-label": result.title || "Result table" }, h("table", {}, head, body));
  return h("figure", { class: "chart tbl res" }, header, wrapper, resultActions(result));
}

/* the chart repeats the table, so it stays closed until asked for */
function chartToggle(chart, title) {
  const button = h("button", { class: "btn ghost sm", type: "button", "aria-expanded": "false" }, "Show chart");
  const holder = h("div", { class: "chart-holder", hidden: "" });
  button.addEventListener("click", () => {
    const open = holder.hidden;
    if (open && !holder.childElementCount) holder.append(barChart(chart.title || title, chart.labels, chart.values, chart.value_label));
    holder.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    button.textContent = open ? "Hide chart" : "Show chart";
  });
  return h("div", { class: "chart-toggle" }, button, holder);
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
    if (r.chart?.labels?.length > 1) kids.push(chartToggle(r.chart, r.heading || r.title));
    const files = (a.datasets || []).map((d) => d.title).filter(Boolean).join(", ");
    return h("div", { class: "analysis csv" },
      files ? h("p", { class: "note" }, "Calculated exactly from ", h("b", {}, files), ".") : null,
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
          r.analysis?.result?.chart?.labels?.length > 1 ? chartToggle(r.analysis.result.chart, r.analysis.result.heading || r.analysis.result.title) : null);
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
