/* K7X AI: in-memory analytics store. Display only: it records what the backend already returned
   for chat answers in this tab. It never calls the backend and never persists anything. */
import { analyze, contractChecks } from "./debug.js";

const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const cnt = (v) => (Array.isArray(v) ? v.length : num(v));
const sum = (a) => a.reduce((x, y) => x + y, 0);
export const avg = (a) => (a.length ? sum(a) / a.length : null);
export const pct = (a, p) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.ceil((p / 100) * s.length) - 1)]; };
const vals = (k, list) => list.map((e) => e[k]).filter((v) => typeof v === "number");

export const totalOf = (e) => (typeof e.tokAll === "number" ? e.tokAll : typeof e.tokIn === "number" || typeof e.tokOut === "number" ? (e.tokIn || 0) + (e.tokOut || 0) : null);
export const events = [];
const subs = new Set();
export const onData = (f) => subs.add(f);
const emit = () => subs.forEach((f) => f(events));
let seq = 0;

/* run = { q, payload, ms, data | error } (same shape the Ask screen uses) */
export function record(run) {
  const ev = { id: ++seq, t: Date.now(), q: run.q, ms: run.ms, ok: false, rating: null };
  if (run.error) ev.error = { status: run.error.status || 0, message: run.error.message };
  else {
    const A = analyze(run), d = A.d, cx = contractChecks(run, A);
    Object.assign(ev, {
      ok: d.success !== false, answer: A.answer, raw: run.data, provider: d.provider ?? null, model: d.model ?? null,
      latency: num(d.latency_ms), tokIn: num(A.tokIn), tokOut: num(A.tokOut), tokAll: num(A.tokAll),
      retrieved: num(d.retrieved_count), ctxUsed: num(d.context_chunks_used), citations: A.citations.length, labelsUsed: A.used.length, invalid: A.invalid.length,
      conf: num(A.E("confidence")), score: num(A.E("evidence_score")), status: A.status || null, abstain: A.abstain,
      supported: cnt(A.E("supported_sentences")), unsupported: cnt(A.E("unsupported_sentences")), coverage: num(d.citation_coverage),
      cx: { pass: cx.pass, fail: cx.fail, warn: cx.warn, missing: cx.missing },
      cxRows: cx.rows.filter((r) => r.group === "Presence and type").map((r) => [r.field, r.status]),
    });
    if (d.success === false) ev.error = { status: 200, message: String(d.error || d.message || "The backend reported success: false.") };
  }
  events.push(ev); if (events.length > 200) events.shift();
  emit(); return ev;
}
export function rate(id, value) {
  const e = events.find((x) => x.id === id); if (!e) return null;
  e.rating = e.rating === value ? null : value; emit(); return e.rating;
}
export function reset() { events.length = 0; emit(); }

export function summarize(list = events) {
  const ok = list.filter((e) => e.ok), n = list.length;
  const lat = vals("latency", ok), conf = vals("conf", ok);
  const over = ok.filter((e) => typeof e.latency === "number").map((e) => Math.max(0, e.ms - e.latency));
  const abstainKnown = ok.filter((e) => typeof e.abstain === "boolean");
  const cxTot = list.reduce((a, e) => (e.cx ? { p: a.p + e.cx.pass, t: a.t + e.cx.pass + e.cx.fail + e.cx.warn + e.cx.missing } : a), { p: 0, t: 0 });
  const totals = ok.map(totalOf).filter((v) => v !== null);
  const status = {}, models = {}, fields = {};
  ok.forEach((e) => { if (e.status) status[e.status] = (status[e.status] || 0) + 1; const m = [e.provider, e.model].filter(Boolean).join(" / "); if (m) models[m] = (models[m] || 0) + 1; });
  list.forEach((e) => (e.cxRows || []).forEach(([f, s]) => { const x = (fields[f] ||= { pass: 0, fail: 0, missing: 0 }); if (s in x) x[s]++; }));
  const up = list.filter((e) => e.rating === "up").length, down = list.filter((e) => e.rating === "down").length;
  return {
    n, okN: ok.length, failN: n - ok.length, successRate: n ? (ok.length / n) * 100 : null,
    avgLatency: avg(lat), p50: pct(lat, 50), p95: pct(lat, 95), avgRoundTrip: avg(ok.map((e) => e.ms)), avgOverhead: avg(over),
    tokIn: sum(vals("tokIn", ok)), tokOut: sum(vals("tokOut", ok)), tokAll: sum(totals),
    avgTokens: avg(totals.filter((v) => v > 0)),
    avgConf: avg(conf), abstainN: abstainKnown.filter((e) => e.abstain).length, abstainRate: abstainKnown.length ? (abstainKnown.filter((e) => e.abstain).length / abstainKnown.length) * 100 : null,
    avgRetrieved: avg(vals("retrieved", ok)), avgCtx: avg(vals("ctxUsed", ok)), avgCitations: avg(ok.map((e) => e.citations)), avgLabels: avg(ok.map((e) => e.labelsUsed)),
    grounding: (() => { const a = sum(vals("supported", ok)), b = sum(vals("unsupported", ok)); return a + b ? (a / (a + b)) * 100 : null; })(),
    invalidTotal: sum(ok.map((e) => e.invalid || 0)), avgCoverage: avg(vals("coverage", ok)),
    contractRate: cxTot.t ? (cxTot.p / cxTot.t) * 100 : null, fields, missingFieldsN: Object.values(fields).filter((x) => x.missing > 0).length,
    status, models, up, down, helpfulRate: up + down ? (up / (up + down)) * 100 : null,
    first: n ? list[0].t : null, last: n ? list[n - 1].t : null,
  };
}

/* structured report (what "Copy" and "Download" produce) */
export function buildReport(includeText) {
  const s = summarize(), id = "k7x-" + [...crypto.getRandomValues(new Uint8Array(5))].map((b) => b.toString(36).padStart(2, "0")).join("");
  return { report_id: id, generated_at: new Date().toISOString(), source: "K7X AI analytics. Measured in the browser from backend responses; not server-side statistics.",
    includes_conversation_text: !!includeText, summary: s,
    responses: events.map((e) => ({ id: e.id, time: new Date(e.t).toISOString(), ok: e.ok, error: e.error || null, provider: e.provider, model: e.model,
      server_latency_ms: e.latency, round_trip_ms: e.ms, input_tokens: e.tokIn, output_tokens: e.tokOut, total_tokens: e.tokAll,
      retrieved_count: e.retrieved, context_chunks_used: e.ctxUsed, citations: e.citations, labels_used: e.labelsUsed, invalid_labels: e.invalid,
      confidence: e.conf, evidence_score: e.score, status: e.status, should_abstain: e.abstain, supported_sentences: e.supported, unsupported_sentences: e.unsupported,
      citation_coverage: e.coverage, contract: e.cx || null, contract_fields: e.cxRows || null, rating: e.rating,
      ...(includeText ? { question: e.q, answer: e.answer ?? null } : {}) })) };
}
