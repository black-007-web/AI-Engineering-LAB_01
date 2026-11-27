import { upload, $, $$, h, msg, busy, stats } from "./api.js";
import { ACCEPTED_EXTENSIONS, MAX_UPLOAD_MB } from "./config.js";

export const sessionDocs = []; // session-only: the backend has no document-list endpoint
const subs = new Set();
const emit = () => subs.forEach((f) => f(sessionDocs));

export function fillSelect(sel, placeholder) {
  const cur = sel.value;
  sel.replaceChildren(h("option", { value: "" }, placeholder), ...sessionDocs.map((d) => h("option", { value: d.document_id }, d.filename || d.document_id)));
  sel.value = cur;
}
export const pickId = (sel, inp) => inp.value.trim() || sel.value;
function useDoc(id, view) { $$("select[data-docs]").forEach((s) => (s.value = id)); location.hash = "#/" + view; }

function problem(f) {
  const ext = "." + f.name.split(".").pop().toLowerCase();
  if (!ACCEPTED_EXTENSIONS.includes(ext)) return `${ext} files aren’t accepted. Use ${ACCEPTED_EXTENSIONS.join(", ")}.`;
  if (!f.size) return "That file is empty.";
  if (f.size > MAX_UPLOAD_MB * 1048576) return `That file is ${(f.size / 1048576).toFixed(1)} MB. The limit is ${MAX_UPLOAD_MB} MB.`;
}

export function initDocuments() {
  const fileIn = $("#file-input"), drop = $("#drop"), name = $("#file-name"), btn = $("#upload-btn"),
        bar = $("#upload-progress"), status = $("#upload-status"), err = $("#upload-msg"), result = $("#upload-result");
  fileIn.accept = ACCEPTED_EXTENSIONS.join(",");
  $("#accepted").textContent = `${ACCEPTED_EXTENSIONS.join(", ")} up to ${MAX_UPLOAD_MB} MB`;
  subs.add(() => $$("select[data-docs]").forEach((s) => fillSelect(s, s.dataset.docs)));
  subs.add(renderList);

  const picked = () => { const f = fileIn.files[0]; name.textContent = f ? f.name : "No file chosen"; btn.disabled = !f; msg(err, "", ""); };
  fileIn.addEventListener("change", picked);
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("drag"); }));
  drop.addEventListener("drop", (e) => { if (e.dataTransfer.files.length) { fileIn.files = e.dataTransfer.files; picked(); } });

  $("#upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = fileIn.files[0]; if (!f) return;
    const bad = problem(f); if (bad) return msg(err, "error", bad);
    msg(err, "", ""); result.hidden = true; bar.hidden = false; bar.value = 0; status.textContent = "Uploading 0%";
    try {
      const d = await busy(btn, () => upload("/api/v1/documents/upload", f, (p) => {
        bar.value = p * 100; status.textContent = p >= 1 ? "Processing on the server…" : `Uploading ${Math.round(p * 100)}%`;
      }));
      stats.uploads++;
      sessionDocs.unshift({ document_id: d.document_id, filename: d.filename || f.name, chunk_count: d.chunk_count, status: d.status });
      emit(); showResult(d, f); fileIn.value = ""; picked();
      msg(err, "success", d.message || "Upload complete.");
    } catch (x) { msg(err, "error", x.message); }
    finally { bar.hidden = true; status.textContent = ""; }
  });

  function showResult(d, f) {
    result.hidden = false;
    result.replaceChildren(
      h("h3", {}, "Upload result"),
      h("dl", { class: "kv" },
        ...[["File", d.filename || f.name], ["Status", d.status], ["Chunks", d.chunk_count], ["Document ID", d.document_id]]
          .filter(([, v]) => v != null).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, String(v))])),
      actions(d.document_id));
  }
  function actions(id) {
    return h("div", { class: "actions" },
      h("button", { class: "btn", type: "button", onclick: () => useDoc(id, "ask") }, "Ask about it"),
      h("button", { class: "btn ghost", type: "button", onclick: () => useDoc(id, "summarize") }, "Summarize it"),
      h("button", { class: "btn ghost", type: "button", onclick: async (e) => {
        try { await navigator.clipboard.writeText(id); e.target.textContent = "Copied"; } catch { e.target.textContent = "Copy failed"; }
      } }, "Copy ID"));
  }
  function renderList() {
    $("#doc-empty").hidden = sessionDocs.length > 0;
    $("#doc-count").textContent = `${sessionDocs.length} ${sessionDocs.length === 1 ? "document" : "documents"}`;
    $("#doc-list").replaceChildren(...sessionDocs.map((d) =>
      h("li", { class: "doc" }, h("div", {}, h("strong", {}, d.filename), h("small", {}, `${d.chunk_count ?? "?"} chunks, ${d.status ?? "uploaded"}`)), actions(d.document_id))));
  }
  emit();
}
