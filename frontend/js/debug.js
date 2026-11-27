import { h, pretty } from "./api.js";
import { API_BASE_URL } from "./config.js";

/* ---------- defensive helpers: the backend's exact nested shapes may vary ---------- */
const isObj = (v) => v && typeof v === "object" && !Array.isArray(v);
const arr = (v) => (Array.isArray(v) ? v : []);
const pick = (o, keys) => { if (isObj(o)) for (const k of keys) if (o[k] != null) return o[k]; };
const fmt = (v) => typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(4)) : typeof v === "boolean" ? (v ? "yes" : "no") : String(v);
const uniq = (a) => [...new Set(a)];

/* [S1], [S2, S3] -> ["S1","S2","S3"] */
export function labelsIn(text) {
  return (String(text ?? "").match(/\[[^\]]*\]/g) || []).flatMap((g) => g.match(/\bS\d+\b/g) || []);
}
const withLabels = (text) => String(text).split(/(\[[^\]]*\bS\d+\b[^\]]*\])/g).map((p, i) => (i % 2 ? h("mark", {}, p) : p));

export function chunkOf(c, i) {
  const o = isObj(c) ? c : { text: String(c) };
  const explicit = pick(o, ["label", "source_label", "source_id"]);
  return {
    label: explicit ?? `S${i + 1}`, inferred: explicit == null,
    title: pick(o, ["document_title", "title", "filename", "source"]),
    id: pick(o, ["chunk_id", "id"]), page: pick(o, ["page", "page_number", "page_no"]),
    content: pick(o, ["content", "text", "chunk", "snippet", "quote"]),
    scores: [["Similarity", pick(o, ["similarity", "similarity_score", "vector_score"])],
             ["Hybrid", pick(o, ["hybrid_score", "fusion_score"])],
             ["Rerank", pick(o, ["rerank_score", "reranking_score", "rerank"])]].filter(([, v]) => v != null),
    raw: o,
  };
}

/* ---------- small UI parts ---------- */
const badge = (t, cls = "") => h("span", { class: "badge " + cls }, t);
const tile = (k, v, sub) => h("div", { class: "tile" }, h("span", {}, k), h("strong", {}, v == null ? "–" : fmt(v)), sub ? h("small", {}, sub) : null);
const note = (t, code) => h("p", { class: "note" }, t, code ? h("code", {}, code) : null);
const miss = (what, hint) => note(`${what} was not returned by the backend.`, hint);
function generic(o) {
  if (!isObj(o)) return h("p", { class: "mono" }, fmt(o));
  const prim = Object.entries(o).filter(([, v]) => v != null && typeof v !== "object");
  const rest = Object.entries(o).filter(([, v]) => v != null && typeof v === "object");
  return h("div", {},
    prim.length ? h("dl", { class: "kv" }, ...prim.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, fmt(v))])) : null,
    ...rest.map(([k, v]) => h("details", {}, h("summary", {}, `${k} (${Array.isArray(v) ? v.length + " items" : "object"})`), h("pre", {}, pretty(v)))));
}
const copyBtn = (get) => h("button", { class: "btn ghost sm", type: "button", onclick: async (e) => {
  try { await navigator.clipboard.writeText(get()); e.target.textContent = "Copied"; } catch { e.target.textContent = "Copy failed"; }
  setTimeout(() => (e.target.textContent = "Copy JSON"), 1600);
} }, "Copy JSON");

function tabs(items) {
  const list = h("div", { class: "ltabs", role: "tablist", "aria-label": "Diagnostics" });
  const wrap = h("div", { class: "lab" }, list);
  const btns = [], panels = [];
  const select = (i, focus) => {
    btns.forEach((b, j) => { b.setAttribute("aria-selected", String(i === j)); b.tabIndex = i === j ? 0 : -1; panels[j].hidden = i !== j; });
    if (focus) btns[i].focus();
  };
  items.forEach((it, i) => {
    const b = h("button", { role: "tab", type: "button", id: `lt-${it.id}`, "aria-controls": `lp-${it.id}`, onclick: () => select(i) }, it.label, it.badge != null ? h("em", {}, String(it.badge)) : null);
    b.addEventListener("keydown", (e) => {
      const n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: items.length - 1 }[e.key];
      if (n != null) { e.preventDefault(); select((n + items.length) % items.length, true); }
    });
    const p = h("div", { role: "tabpanel", id: `lp-${it.id}`, "aria-labelledby": `lt-${it.id}`, class: "lpanel" }, it.node);
    btns.push(b); panels.push(p); list.append(b); wrap.append(p);
  });
  select(0);
  return wrap;
}

/* ---------- shared analysis: used by BOTH the panel and the copyable report so they never disagree ---------- */
export function analyze(run) {
  const d = isObj(run.data) ? run.data : { answer: run.data };
  const dbg = isObj(d.debug) ? d.debug : {};
  const aq = d.answer_quality, ev = d.evidence_validation;
  const E = (k) => pick(aq, [k]) ?? pick(ev, [k]) ?? d[k];
  const answer = typeof d.answer === "string" ? d.answer : pretty(d.answer ?? d);
  const citations = arr(d.citations).map(chunkOf);
  const retrieved = arr(dbg.retrieved_chunks).map(chunkOf);
  const selected = arr(dbg.selected_chunks).map(chunkOf);
  const used = uniq(labelsIn(answer));
  const abstain = E("should_abstain") === true;
  const u = isObj(d.usage) ? d.usage : {};
  const tokIn = pick(u, ["input_tokens", "prompt_tokens", "prompt_token_count"]);
  const tokOut = pick(u, ["output_tokens", "completion_tokens", "candidates_token_count"]);
  const tokAll = pick(u, ["total_tokens", "total_token_count"]);
  const status = E("status") != null && typeof E("status") !== "object" ? fmt(E("status")) : "";
  const stages = [
    ["Retrieval", !!(retrieved.length || d.retrieved_count != null), d.retrieved_count != null ? `${d.retrieved_count} chunks` : ""],
    ["Context", !!(dbg.context_preview || d.context_chunks_used != null), d.context_chunks_used != null ? `${d.context_chunks_used} chunks` : ""],
    ["Generation", typeof d.answer === "string", [d.provider, d.model].filter(Boolean).join(" / ")],
    ["Citations", !!(citations.length || d.citation_validation != null || d.citation_coverage != null), `${used.length} labels`],
    ["Evidence", !!(aq || ev), status],
  ];
  const known = selected.length ? { src: "selected chunks", list: selected.map((c) => c.label) } : citations.length ? { src: "returned citations", list: citations.map((c) => c.label) } : null;
  const invalid = known ? used.filter((l) => !known.list.includes(l)) : [];
  const uncited = known ? known.list.filter((l) => !used.includes(l)) : [];
  // a sentence = text up to . ! ? plus any [S#] markers right after it; decimals like 3.5 don't end a sentence
  const sentences = answer.replace(/(\d)\.(?=\d)/g, "$1\u0001").match(/[^.!?]*[.!?]+(?:\s*\[[^\]]*\])*|[^.!?]+$/g)?.filter((x) => x.trim()) ?? [];
  const cited = sentences.filter((s) => labelsIn(s).length).length;
  let ctx = null;
  if (typeof dbg.context_preview === "string") {
    const found = uniq(labelsIn(dbg.context_preview)), sel = selected.map((c) => c.label);
    ctx = { text: dbg.context_preview, chars: dbg.context_preview.length, tokens: Math.round(dbg.context_preview.length / 4), found,
      extra: selected.length ? found.filter((l) => !sel.includes(l)) : null, missing: selected.length ? sel.filter((l) => !found.includes(l)) : null };
  }
  return { d, dbg, aq, ev, E, answer, citations, retrieved, selected, used, abstain, tokIn, tokOut, tokAll, status, stages, known, invalid, uncited, nSent: sentences.length, cited, ctx };
}

/* ---------- response contract check: is each expected field present, well-formed and consistent? ---------- */
const num = (v) => typeof v === "number" && Number.isFinite(v);
const short = (v) => { const t = typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v) ?? String(v); return t.length > 70 ? t.slice(0, 67) + "..." : t; };
const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

export function contractChecks(run, A = analyze(run)) {
  const { d, dbg, E } = A, rows = [];
  const add = (group, field, status, detail) => rows.push({ group, field, status, detail });
  const shape = (field, ok, want, v) =>
    v == null ? add("Presence and type", field, "missing", `Not in the response. Expected ${want}.`)
    : ok ? add("Presence and type", field, "pass", `${want}: ${short(v)}`)
    : add("Presence and type", field, "fail", `Expected ${want}, got ${Array.isArray(v) ? "array" : typeof v}: ${short(v)}`);
  const str = (v) => typeof v === "string" && v.trim() !== "";
  const cnt = (v) => Number.isInteger(v) && v >= 0;

  shape("success", typeof d.success === "boolean", "boolean", d.success);
  shape("answer", str(d.answer), "non-empty string", d.answer);
  shape("citations", Array.isArray(d.citations), "array", d.citations);
  shape("citation_coverage", num(d.citation_coverage) || isObj(d.citation_coverage), "number or object", d.citation_coverage);
  shape("citation_validation", isObj(d.citation_validation) || Array.isArray(d.citation_validation), "object or array", d.citation_validation);
  shape("answer_quality", isObj(d.answer_quality), "object", d.answer_quality);
  shape("evidence_validation", isObj(d.evidence_validation), "object", d.evidence_validation);
  shape("retrieved_count", cnt(d.retrieved_count), "integer >= 0", d.retrieved_count);
  shape("context_chunks_used", cnt(d.context_chunks_used), "integer >= 0", d.context_chunks_used);
  shape("usage", isObj(d.usage), "object", d.usage);
  shape("provider", str(d.provider), "non-empty string", d.provider);
  shape("model", str(d.model), "non-empty string", d.model);
  shape("latency_ms", num(d.latency_ms) && d.latency_ms >= 0, "number >= 0", d.latency_ms);

  const V = "Value checks";
  const conf = E("confidence"), score = E("evidence_score"), ab = E("should_abstain"), stt = E("status");
  conf == null ? add(V, "confidence", "missing", "Not found in answer_quality or evidence_validation.")
    : add(V, "confidence", num(conf) && conf >= 0 && conf <= 1 ? "pass" : "fail", `Expected a number from 0 to 1, got ${short(conf)}`);
  score == null ? add(V, "evidence_score", "missing", "Not found in answer_quality or evidence_validation.")
    : add(V, "evidence_score", num(score) ? "pass" : "fail", `Expected a number, got ${short(score)}`);
  ab == null ? add(V, "should_abstain", "missing", "Not found in answer_quality or evidence_validation.")
    : add(V, "should_abstain", typeof ab === "boolean" ? "pass" : "fail", `Expected boolean, got ${short(ab)}`);
  stt == null ? add(V, "status", "missing", "Not found in answer_quality or evidence_validation.")
    : add(V, "status", str(stt) ? "pass" : "fail", `Expected a non-empty string, got ${short(stt)}`);
  if (num(d.citation_coverage)) add(V, "citation_coverage range", d.citation_coverage >= 0 && d.citation_coverage <= 1 ? "pass" : "warn", `${d.citation_coverage} (expected 0 to 1; ignore if your backend uses percent)`);

  const C = "Consistency";
  if (d.success === false) add(C, "success", "fail", "The backend reported success: false.");
  if (cnt(d.retrieved_count) && A.retrieved.length) add(C, "retrieved_count vs debug.retrieved_chunks", d.retrieved_count === A.retrieved.length ? "pass" : "fail", `retrieved_count is ${d.retrieved_count}, debug.retrieved_chunks has ${A.retrieved.length}`);
  if (cnt(d.context_chunks_used) && cnt(d.retrieved_count)) add(C, "context_chunks_used <= retrieved_count", d.context_chunks_used <= d.retrieved_count ? "pass" : "fail", `${d.context_chunks_used} used of ${d.retrieved_count} retrieved`);
  if (cnt(d.context_chunks_used) && A.selected.length) add(C, "context_chunks_used vs debug.selected_chunks", d.context_chunks_used === A.selected.length ? "pass" : "fail", `context_chunks_used is ${d.context_chunks_used}, debug.selected_chunks has ${A.selected.length}`);
  if (A.selected.length && A.citations.length) {
    const bad = A.citations.map((c) => c.label).filter((l) => !A.selected.some((s) => s.label === l));
    add(C, "every citation maps to a selected chunk", bad.length ? "fail" : "pass", bad.length ? `Citations not in the context: ${bad.join(", ")}` : "All citation labels are in the selected chunks.");
  }
  if (A.known) add(C, "answer only cites known sources", A.invalid.length ? "fail" : "pass", A.invalid.length ? `Answer cites labels not in ${A.known.src}: ${A.invalid.join(", ")}` : `All labels in the answer exist in ${A.known.src}.`);
  const backendInvalid = isObj(d.citation_validation) ? Object.entries(d.citation_validation).find(([k, v]) => /invalid|unknown/i.test(k) && Array.isArray(v)) : null;
  if (backendInvalid && A.known) add(C, "backend vs browser invalid labels", sameSet(backendInvalid[1].map(String), A.invalid) ? "pass" : "fail", `citation_validation.${backendInvalid[0]} = [${backendInvalid[1].join(", ")}], browser found [${A.invalid.join(", ")}]`);
  else if (d.citation_validation != null) add(C, "backend vs browser invalid labels", "info", "No list of invalid labels found in citation_validation to compare.");
  if (num(d.citation_coverage) && A.nSent) {
    const est = A.cited / A.nSent;
    add(C, "citation_coverage vs browser estimate", Math.abs(d.citation_coverage - est) <= 0.34 ? "pass" : "warn", `backend ${d.citation_coverage}, browser estimate ${est.toFixed(2)} (${A.cited} of ${A.nSent} sentences); definitions may differ`);
  }
  if (num(d.latency_ms)) add(C, "latency_ms <= browser round trip", d.latency_ms <= run.ms ? "pass" : "fail", `server ${d.latency_ms} ms, browser round trip ${run.ms} ms${d.latency_ms > run.ms ? ". Server time cannot exceed the full round trip." : ""}`);
  const st = isObj(dbg.stage_timings) ? Object.values(dbg.stage_timings).filter(num) : [];
  if (st.length && num(d.latency_ms)) { const sum = st.reduce((a, b) => a + b, 0); add(C, "stage_timings sum <= latency_ms", sum <= d.latency_ms * 1.05 ? "pass" : "warn", `stages add up to ${Math.round(sum)} ms, latency_ms is ${d.latency_ms}`); }
  if (num(A.tokIn) && num(A.tokOut) && num(A.tokAll)) add(C, "input + output = total tokens", A.tokIn + A.tokOut === A.tokAll ? "pass" : "warn", `${A.tokIn} + ${A.tokOut} vs total ${A.tokAll} (some providers count extra tokens)`);
  const sup = E("supported_sentences"), uns = E("unsupported_sentences"), n = (v) => (Array.isArray(v) ? v.length : num(v) ? v : null);
  if (n(sup) != null && n(uns) != null) add(C, "evidence sentence counts", "info", `supported ${n(sup)} + unsupported ${n(uns)} = ${n(sup) + n(uns)}; browser sentence estimate ${A.nSent} (splitting differs, so compare loosely)`);

  const count = (s) => rows.filter((r) => r.status === s).length;
  return { rows, pass: count("pass"), fail: count("fail"), warn: count("warn"), missing: count("missing"), info: count("info"), missingFields: rows.filter((r) => r.status === "missing").map((r) => r.field) };
}

/* ---------- structured, labelled report (Markdown) to paste into another tool or send to an engineer ---------- */
const fence = (t, lang = "") => { const n = Math.max(2, ...(String(t).match(/`+/g) || []).map((s) => s.length)) + 1, f = "`".repeat(n); return `${f}${lang}\n${t}\n${f}`; };
const val = (v) => (v == null ? "not returned" : typeof v === "object" ? JSON.stringify(v) : fmt(v));
const EXPECTED_TOP = ["success", "answer", "citations", "citation_coverage", "citation_validation", "answer_quality", "evidence_validation", "retrieved_count", "context_chunks_used", "usage", "provider", "model", "latency_ms"];
const EXPECTED_DEBUG = ["retrieved_chunks", "selected_chunks", "context_preview", "raw_answer", "query_variants", "stage_timings"];

export function buildReport(run) {
  const o = [];
  const P = (...x) => o.push(...x);
  const here = typeof location !== "undefined" ? location.origin : "unknown";
  P("# RAG debug report", "",
    `- **Generated:** ${new Date().toISOString()}`, `- **Frontend origin:** ${here}`, `- **API base URL:** ${API_BASE_URL}`, "",
    "> How to read this: items marked *(backend)* come straight from the API response; items marked *(browser)* were computed by the frontend from that response. Quality and evidence scores are heuristics, not proof of factual correctness. This report contains the user's question and document text, so share it only with people allowed to see that content.", "",
    "## 1. Request", "", "**Question**", fence(run.q), "",
    `- **document_id:** ${run.payload?.document_id ?? "(not set; all documents)"}`, `- **top_k:** ${run.payload?.top_k ?? "default"}`, `- **Browser round trip:** ${run.ms} ms`, "");

  if (run.error) {
    const e = run.error;
    P("## 2. Result: request failed", "", `- **Message:** ${e.message}`, `- **HTTP status:** ${e.status || "no response (network or CORS)"}`, "");
    if (e.body != null) P("**Response body (backend)**", fence(pretty(e.body), "json"), "");
    return o.join("\n");
  }

  const A = analyze(run), { d, dbg, E } = A;
  P("## 2. Pipeline stages reported (backend)", "", "| Stage | Reported | Detail |", "|---|---|---|", ...A.stages.map(([n, ok, s]) => `| ${n} | ${ok ? "yes" : "NO"} | ${s || ""} |`), "");
  P("## 3. Final answer (backend)", "", fence(A.answer), "", `- **success:** ${val(d.success)}`, "");

  P("## 4. Answer quality and evidence (backend, heuristic)", "");
  for (const k of ["status", "confidence", "evidence_score", "should_abstain"]) P(`- **${k}:** ${val(E(k))}`);
  for (const k of ["supported_sentences", "unsupported_sentences", "filtered_sentences"]) {
    const v = E(k);
    if (Array.isArray(v)) P(`- **${k}:** ${v.length}`, ...v.map((x, i) => `  ${i + 1}. ${typeof x === "string" ? x : JSON.stringify(x)}`));
    else P(`- **${k}:** ${val(v)}`);
  }
  if (typeof dbg.raw_answer === "string") P("", "**Raw model answer before filtering (backend)**", fence(dbg.raw_answer));
  P("", "**answer_quality (backend)**", A.aq == null ? "_not returned_" : fence(pretty(A.aq), "json"), "", "**evidence_validation (backend)**", A.ev == null ? "_not returned_" : fence(pretty(A.ev), "json"), "");

  P("## 5. Retrieval (backend)", "", `- **retrieved_count:** ${val(d.retrieved_count)}`);
  const variants = arr(dbg.query_variants);
  P(`- **query_variants:** ${variants.length ? "" : "not returned"}`, ...variants.map((v, i) => `  ${i + 1}. ${typeof v === "string" ? v : JSON.stringify(v)}`), "");
  const inCtx = (c) => (A.selected.length ? (A.selected.some((s) => (s.id != null && s.id === c.id) || s.label === c.label) ? "yes" : "no") : "unknown");
  if (!A.retrieved.length) P("_retrieved_chunks not returned._", "");
  A.retrieved.forEach((c) => P(`### [${c.label}] ${c.title ?? "Untitled"}`, "",
    `- **Chunk ID:** ${val(c.id)}`, `- **Page:** ${val(c.page)}`, `- **Scores:** ${c.scores.length ? c.scores.map(([k, v]) => `${k} ${fmt(v)}`).join(", ") : "not returned"}`,
    `- **In LLM context:** ${inCtx(c)}`, ...(c.inferred ? ["- **Note:** label inferred from order; the backend sent none"] : []), "", fence(c.content ?? pretty(c.raw)), ""));

  P("## 6. Context sent to the LLM", "", `- **context_chunks_used (backend):** ${val(d.context_chunks_used)}`,
    `- **selected_chunks (backend):** ${A.selected.length ? A.selected.map((c) => `${c.label}${c.id != null ? ` (chunk ${c.id})` : ""}`).join(", ") : "not returned"}`);
  if (A.ctx) {
    P(`- **Size (browser):** ${A.ctx.chars} characters, about ${A.ctx.tokens} tokens (characters ÷ 4, rough)`, `- **Labels found in context (browser):** ${A.ctx.found.join(", ") || "none"}`,
      `- **In context but not selected (browser):** ${A.ctx.extra ? A.ctx.extra.join(", ") || "none" : "cannot check (no selected_chunks)"}`,
      `- **Selected but missing from context (browser):** ${A.ctx.missing ? A.ctx.missing.join(", ") || "none" : "cannot check (no selected_chunks)"}`, "", fence(A.ctx.text), "");
  } else P("", "_context_preview not returned._", "");

  P("## 7. Citations", "", `- **Labels used in the answer (browser):** ${A.used.join(", ") || "none"}`,
    A.known ? `- **Invalid labels, checked against ${A.known.src} (browser):** ${A.invalid.join(", ") || "none"}` : "- **Invalid labels (browser):** cannot check (no citations or selected chunks returned)",
    `- **Provided but never cited (browser):** ${A.known ? A.uncited.join(", ") || "none" : "cannot check"}`,
    `- **Sentences ending with a source marker (browser estimate):** ${A.cited} of ${A.nSent}`,
    `- **citation_coverage (backend):** ${val(d.citation_coverage)}`, `- **citation_validation (backend):** ${val(d.citation_validation)}`, "");
  A.citations.forEach((c) => P(`- **[${c.label}]** ${c.title ?? "Unknown source"}${c.page != null ? `, page ${c.page}` : ""}${c.content ? `: ${String(c.content).slice(0, 300).replace(/\s+/g, " ")}` : ""}`));

  const st = isObj(dbg.stage_timings) ? Object.entries(dbg.stage_timings) : [];
  P("", "## 8. Performance", "", `- **provider:** ${val(d.provider)}`, `- **model:** ${val(d.model)}`, `- **Server latency (backend):** ${val(d.latency_ms)} ms`, `- **Browser round trip:** ${run.ms} ms`,
    `- **Input tokens:** ${val(A.tokIn)}`, `- **Output tokens:** ${val(A.tokOut)}`, `- **Total tokens:** ${val(A.tokAll)}`,
    `- **Stage timings (backend):** ${st.length ? "" : "not returned"}`, ...st.map(([k, v]) => `  - ${k}: ${val(v)} ms`), "");

  const cx = contractChecks(run, A), cell = (t) => String(t).replace(/\|/g, "\\|").replace(/\n/g, " ");
  P(`## 9. Response contract checks (browser)`, "", `Result: ${cx.pass} pass, ${cx.fail} fail, ${cx.warn} warn, ${cx.missing} missing, ${cx.info} info`, "",
    "| Group | Field | Result | Detail |", "|---|---|---|---|", ...cx.rows.map((r) => `| ${r.group} | ${cell(r.field)} | ${r.status.toUpperCase()} | ${cell(r.detail)} |`), "");
  const missing = [...EXPECTED_TOP.filter((k) => d[k] == null), ...EXPECTED_DEBUG.filter((k) => dbg[k] == null).map((k) => "debug." + k)];
  P("## 10. Fields missing from the response", "", missing.length ? missing.map((k) => `- ${k}`).join("\n") : "None. All expected fields were present.", "");
  P("## 11. Raw JSON response (backend)", "", fence(pretty(run.data), "json"), "");
  return o.join("\n");
}

function reportBar(run) {
  const status = h("span", { class: "dim", role: "status" });
  const area = h("textarea", { class: "report-fallback", readonly: "", rows: "8", "aria-label": "Debug report text", hidden: "" });
  const btn = h("button", { class: "btn sm", type: "button", onclick: async () => {
    const text = buildReport(run);
    try { await navigator.clipboard.writeText(text); status.textContent = `Copied ${text.length.toLocaleString()} characters. Paste it anywhere.`; area.hidden = true; }
    catch { area.value = text; area.hidden = false; area.focus(); area.select(); status.textContent = "Clipboard blocked. Select all in the box below and copy."; }
  } }, "Copy debug report");
  return h("div", { class: "reportbar" }, btn, status, h("small", { class: "dim" }, "Includes your question and document text."), area);
}

/* ---------- main renderer ---------- */
export function renderWorkspace(run, dev) {
  const A = analyze(run);
  const { d, dbg, aq, ev, E, answer, citations, retrieved, selected, used, abstain, tokIn, tokOut, tokAll, stages } = A;
  const root = h("div", { class: "ws" });

  /* answer card (always shown) */
  const head = h("div", { class: "badges" },
    E("status") != null && typeof E("status") !== "object" ? badge("Quality: " + fmt(E("status"))) : null,
    typeof E("confidence") === "number" ? badge("Confidence " + fmt(E("confidence"))) : null,
    abstain ? badge("Abstain recommended", "bad") : null);
  root.append(h("article", { class: "card answer" },
    h("h3", {}, "Answer"), head,
    d.success === false ? h("p", { class: "msg error", role: "alert" }, "The backend returned success: false. " + (d.error || d.message || "")) : null,
    h("p", { class: "out" }, ...withLabels(answer)),
    citations.length ? h("div", {}, h("h3", { class: "sect" }, "Sources"),
      h("ul", { class: "srcs" }, ...citations.map((c) => h("li", {}, badge(c.label, "lbl"), " ", h("strong", {}, String(c.title ?? "Unknown source")), c.page != null ? h("small", {}, ` page ${c.page}`) : null)))) : null));

  if (!dev) return root;

  root.append(reportBar(run));

  /* headline numbers */
  root.append(h("div", { class: "tiles-row" },
    tile("Retrieved chunks", d.retrieved_count ?? (retrieved.length || null)),
    tile("Context chunks", d.context_chunks_used ?? (selected.length || null)),
    tile("Citations used", used.length, "labels in answer"),
    tile("Provider", d.provider, d.model),
    tile("Server latency", d.latency_ms != null ? d.latency_ms + " ms" : null, `round trip ${run.ms} ms`)));

  /* pipeline strip: which stages the backend reported */
  root.append(h("ol", { class: "pipe", "aria-label": "Pipeline stages reported by the backend" },
    ...stages.map(([n, ok, s]) => h("li", { class: ok ? "ok" : "miss" }, h("b", {}, n), h("span", {}, ok ? s || "returned" : "not returned")))));

  /* --- tab: retrieval --- */
  const variants = arr(dbg.query_variants);
  const inCtx = (c) => selected.some((s) => (s.id != null && s.id === c.id) || s.label === c.label);
  const retrievalNode = h("div", {},
    variants.length ? h("div", {}, h("h3", {}, "Query variants"), h("ol", { class: "plain" }, ...variants.map((v) => h("li", {}, typeof v === "string" ? v : pretty(v))))) : miss("Query variants", "debug.query_variants"),
    retrieved.length ? h("div", { class: "chunks" }, ...retrieved.map((c) => h("article", { class: "chunk" },
      h("header", {}, badge(c.label, "lbl"), h("strong", {}, String(c.title ?? "Untitled")),
        c.page != null ? h("small", {}, "page " + c.page) : null, c.id != null ? h("small", { class: "mono" }, "chunk " + c.id) : null,
        selected.length ? badge(inCtx(c) ? "in context" : "not in context", inCtx(c) ? "good" : "") : null),
      c.scores.length ? h("div", { class: "scores" }, ...c.scores.map(([k, v]) => h("span", {}, k + " ", h("b", {}, fmt(v))))) : null,
      c.inferred ? h("small", { class: "dim" }, "Label inferred from order; the backend sent none.") : null,
      h("pre", { class: "chunk-text" }, c.content ?? pretty(c.raw)))))
      : miss("Retrieved chunks", "debug.retrieved_chunks"));

  /* --- tab: context --- */
  let ctxNode;
  if (A.ctx) {
    const { chars, tokens, found, extra, missing } = A.ctx;
    const checks = extra ? [[`Labels in context but not selected: ${extra.join(", ") || "none"}`, !extra.length], [`Selected but missing from context: ${missing.join(", ") || "none"}`, !missing.length]] : [];
    ctxNode = h("div", {},
      h("div", { class: "tiles-row" }, tile("Characters", chars), tile("Approx. tokens", tokens, "chars ÷ 4, rough"), tile("Labels found", found.join(" ") || "none")),
      ...checks.map(([t, ok]) => h("p", { class: "check " + (ok ? "ok" : "bad") }, t)),
      selected.length ? null : miss("Selected chunks", "debug.selected_chunks"),
      h("pre", { class: "ctx" }, ...withLabels(dbg.context_preview)));
  } else ctxNode = miss("The context preview", "debug.context_preview");

  /* --- tab: citations --- */
  const { known, invalid, uncited, nSent, cited } = A;
  const citeNode = h("div", {},
    h("h3", {}, "Labels used in the answer"),
    used.length ? h("div", { class: "badges" }, ...used.map((l) => badge(l, !known ? "lbl" : known.list.includes(l) ? "good" : "bad"))) : note("The answer contains no [S#] source markers."),
    known ? h("p", { class: "check " + (invalid.length ? "bad" : "ok") }, invalid.length ? `Invalid labels (not in ${known.src}): ${invalid.join(", ")}` : `Every label maps to ${known.src}.`)
          : note("Can’t verify label mapping: no citations or selected chunks were returned."),
    uncited.length ? note(`Provided but never cited: ${uncited.join(", ")}`) : null,
    h("p", { class: "dim" }, `Browser estimate: ${cited} of ${nSent} sentences end with a source marker (assumes markers follow the sentence they support).`),
    d.citation_coverage != null ? h("div", {}, h("h3", { class: "sect" }, "Backend citation_coverage"), generic(d.citation_coverage)) : miss("citation_coverage"),
    d.citation_validation != null ? h("div", {}, h("h3", { class: "sect" }, "Backend citation_validation"), generic(d.citation_validation)) : miss("citation_validation"),
    citations.length ? h("div", {}, h("h3", { class: "sect" }, "Citation sources"),
      h("ul", { class: "srcs" }, ...citations.map((c) => h("li", {}, badge(c.label, "lbl"), " ", h("strong", {}, String(c.title ?? "Unknown source")), c.page != null ? h("small", {}, ` page ${c.page}`) : null, c.content ? h("blockquote", {}, c.content) : null)))) : null);

  /* --- tab: evidence --- */
  const sentenceField = (k) => { const v = E(k); return Array.isArray(v) ? v : v; };
  const evTiles = [["Status", "status"], ["Confidence", "confidence"], ["Evidence score", "evidence_score"], ["Should abstain", "should_abstain"],
    ["Supported sentences", "supported_sentences"], ["Unsupported sentences", "unsupported_sentences"], ["Filtered sentences", "filtered_sentences"]]
    .map(([l, k]) => { const v = sentenceField(k); return tile(l, v == null ? null : Array.isArray(v) ? v.length : typeof v === "object" ? "see below" : v); });
  const lists = ["unsupported_sentences", "filtered_sentences", "supported_sentences"].filter((k) => Array.isArray(E(k)) && E(k).length)
    .map((k) => h("details", {}, h("summary", {}, `${k} (${E(k).length})`), h("ol", { class: "plain" }, ...E(k).map((s) => h("li", {}, typeof s === "string" ? s : pretty(s))))));
  const evNode = h("div", {},
    note("These are heuristic checks, not proof of factual correctness."),
    abstain ? h("p", { class: "check bad" }, "The backend recommends abstaining from this answer.") : null,
    aq || ev ? h("div", { class: "tiles-row" }, ...evTiles) : miss("answer_quality / evidence_validation"),
    ...lists,
    aq != null ? h("div", {}, h("h3", { class: "sect" }, "answer_quality"), generic(aq)) : null,
    ev != null ? h("div", {}, h("h3", { class: "sect" }, "evidence_validation"), generic(ev)) : null,
    typeof dbg.raw_answer === "string" ? h("div", { class: "cmp" },
      h("div", {}, h("h3", { class: "sect" }, "Raw model answer (before filtering)"), h("p", { class: "out" }, ...withLabels(dbg.raw_answer))),
      h("div", {}, h("h3", { class: "sect" }, "Final answer"), h("p", { class: "out" }, ...withLabels(answer)))) : miss("The raw answer", "debug.raw_answer"));

  /* --- tab: performance --- */
  const st = isObj(dbg.stage_timings) ? Object.entries(dbg.stage_timings).filter(([, v]) => typeof v === "number") : [];
  const max = Math.max(1, ...st.map(([, v]) => v));
  const perfNode = h("div", {},
    h("div", { class: "tiles-row" }, tile("Provider", d.provider), tile("Model", d.model), tile("Server latency", d.latency_ms != null ? d.latency_ms + " ms" : null),
      tile("Round trip", run.ms + " ms", "measured in browser"), tile("Input tokens", tokIn), tile("Output tokens", tokOut), tile("Total tokens", tokAll),
      tile("Retrieved", d.retrieved_count), tile("In context", d.context_chunks_used)),
    st.length ? h("div", {}, h("h3", { class: "sect" }, "Stage timings"), ...st.map(([k, v]) => h("div", { class: "bar" }, h("span", {}, k), h("i", { style: `--w:${(v / max) * 100}%` }), h("b", {}, v + " ms"))))
              : miss("Stage timings", "debug.stage_timings"));

  /* --- tab: raw --- */
  const json = pretty(run.data);
  const rawNode = h("div", {}, h("div", { class: "rawbar" }, h("span", { class: "dim" }, `${json.length.toLocaleString()} characters`), copyBtn(() => json)), h("pre", { class: "raw" }, json));

  const cx = contractChecks(run, A);
  const groups = ["Presence and type", "Value checks", "Consistency"];
  const contractNode = h("div", {},
    h("div", { class: "tiles-row" }, tile("Pass", cx.pass), tile("Fail", cx.fail), tile("Warn", cx.warn), tile("Missing", cx.missing)),
    cx.missing ? note(`Missing from the response: ${cx.missingFields.join(", ")}. The backend has to add these; the browser cannot compute them. If the route declares a response_model, check that these fields are declared on it, because FastAPI drops undeclared fields.`) : null,
    ...groups.map((g) => { const rs = cx.rows.filter((r) => r.group === g); return rs.length ? h("div", {}, h("h3", { class: "sect" }, g),
      h("ul", { class: "cx" }, ...rs.map((r) => h("li", { class: "cx-" + r.status }, h("b", {}, r.status), h("code", {}, r.field), h("span", {}, r.detail))))) : null; }));
  root.append(tabs([
    { id: "cx", label: "Contract", badge: cx.fail + cx.missing + cx.warn || "ok", node: contractNode },
    { id: "ret", label: "Retrieval", badge: retrieved.length || d.retrieved_count, node: retrievalNode },
    { id: "ctx", label: "Context", node: ctxNode },
    { id: "cit", label: "Citations", badge: used.length, node: citeNode },
    { id: "evd", label: "Evidence", node: evNode },
    { id: "perf", label: "Performance", node: perfNode },
    { id: "raw", label: "Raw JSON", node: rawNode },
  ]));
  return root;
}

export function renderError(run) {
  const e = run.error;
  return h("article", { class: "card errcard", role: "alert" },
    h("h3", {}, "Request failed"), reportBar(run), h("p", { class: "msg error" }, e.message),
    h("dl", { class: "kv" }, h("dt", {}, "HTTP status"), h("dd", {}, e.status ? String(e.status) : "no response (network or CORS)"), h("dt", {}, "Round trip"), h("dd", {}, run.ms + " ms")),
    e.body != null ? h("details", { open: "" }, h("summary", {}, "Response body"), h("pre", {}, pretty(e.body))) : null);
}
