import { api, $, h, msg, busy, pretty, stats, last } from "./api.js";
import { pickId } from "./documents.js";

const TEXT_KEYS = ["summary", "text", "result", "content", "answer"]; // response shape is not documented; handle defensively

export function initSummarization() {
  const err = $("#sum-msg"), out = $("#sum-out");
  $("#sum-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = pickId($("#sum-doc"), $("#sum-id"));
    if (!id) return msg(err, "error", "Choose an uploaded document or paste a document ID.");
    msg(err, "", ""); out.hidden = true;
    try {
      const d = await busy($("#sum-btn"), () => api("/summarization/document", { method: "POST", json: { document_id: id } }));
      stats.summaries++;
      const key = d && typeof d === "object" ? TEXT_KEYS.find((k) => typeof d[k] === "string" && d[k].trim()) : null;
      const text = typeof d === "string" ? d : key ? d[key] : pretty(d);
      last.kind = "Summary"; last.text = text;
      $("#sum-text").textContent = text;
      $("#sum-text").classList.toggle("mono", !key && typeof d !== "string");
      $("#sum-raw").replaceChildren(...(key ? [h("summary", {}, "Raw response"), h("pre", {}, pretty(d))] : []));
      $("#sum-raw").hidden = !key;
      out.hidden = false; out.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (x) { msg(err, "error", x.message); }
  });
}
