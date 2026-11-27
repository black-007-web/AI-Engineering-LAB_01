import { api, $, h, msg, busy, pretty, stats, last, noteTokens } from "./api.js";
import { pickId } from "./documents.js";
import { renderWorkspace, renderError } from "./debug.js";

const runs = [];
let active = -1;
const KEY = "rind.devmode";
const devOn = () => { try { return localStorage.getItem(KEY) !== "0"; } catch { return true; } };

function render() {
  const wrap = $("#ask-runs-wrap"), out = $("#ask-out");
  wrap.hidden = runs.length === 0; out.hidden = active < 0;
  $("#ask-runs").replaceChildren(...runs.map((r, i) => h("button", {
    type: "button", class: "run" + (r.error ? " failed" : ""), "aria-pressed": String(i === active),
    onclick: () => { active = i; render(); },
  }, h("b", {}, "Run " + (i + 1)), h("span", {}, r.q.length > 40 ? r.q.slice(0, 40) + "…" : r.q))));
  if (active >= 0) out.replaceChildren(runs[active].error ? renderError(runs[active]) : renderWorkspace(runs[active], $("#dev-mode").checked));
}

export function initRag() {
  const err = $("#ask-msg"), dev = $("#dev-mode");
  dev.checked = devOn();
  dev.addEventListener("change", () => { try { localStorage.setItem(KEY, dev.checked ? "1" : "0"); } catch { /* ignore */ } render(); });

  $("#ask-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const question = $("#ask-q").value.trim(); if (!question) return;
    const payload = { question, top_k: Math.min(20, Math.max(1, Number($("#ask-k").value) || 5)) };
    const id = pickId($("#ask-doc"), $("#ask-id")); if (id) payload.document_id = id;
    msg(err, "", "");
    const t0 = performance.now(), run = { q: question, payload };
    try {
      run.data = await busy($("#ask-btn"), () => api("/rag/ask", { method: "POST", json: payload }));
      stats.asks++; noteTokens(run.data);
      last.kind = "Document answer"; last.text = typeof run.data?.answer === "string" ? run.data.answer : pretty(run.data);
    } catch (x) { run.error = x; msg(err, "error", x.message); }
    run.ms = Math.round(performance.now() - t0);
    runs.push(run); if (runs.length > 15) runs.shift();
    active = runs.length - 1; render();
    $("#ask-out").scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
}
