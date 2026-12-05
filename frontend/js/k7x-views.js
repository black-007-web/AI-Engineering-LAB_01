/* K7X AI: analytics visuals. Pure presentation: every number here was already returned by the
   backend and recorded in k7x-data.js. Nothing in this file talks to the backend. */
import { h, pretty } from "./api.js";
import { events, summarize, reset, buildReport, totalOf, pct, avg } from "./k7x-data.js";

import { isNum, f, svg, icon, countUp, spark, gauge, radar, multiLine, histogram } from "./k7x-charts.js";
export { icon, f };
const PAL = ["var(--primary)", "var(--info)", "var(--ok)", "#f2b100", "#8b5cf6", "#06b6d4"];
const time = (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

async function copy(text, btn, label = "Copy") {
  try { await navigator.clipboard.writeText(text); btn.dataset.done = "1"; if (label) btn.lastChild.textContent = " Copied"; } catch { if (label) btn.lastChild.textContent = " Copy failed"; }
  setTimeout(() => { delete btn.dataset.done; if (label) btn.lastChild.textContent = " " + label; }, 1500);
}
const btn = (ic, label, cls, onclick) => h("button", { class: "btn " + cls, type: "button", onclick }, icon(ic), " " + label);

/* ---------- chart primitives ---------- */
function kpi(label, ic, v, d, u, sub, series = []) {
  const val = h("p", { class: "kpi-v" }, "–"); countUp(val, v, d, u);
  return h("div", { class: "kpi" }, h("div", { class: "kpi-l" }, icon(ic), h("span", {}, label)), val, spark(series), h("small", {}, sub || ""));
}
function stacked(title, data, series, unit = "") {
  const max = Math.max(1, ...data.map((d) => d.parts.reduce((a, b) => a + (b || 0), 0)));
  return h("figure", { class: "chart", role: "img", "aria-label": `${title}: ${data.length} responses, highest ${f(max, 0, unit)}` },
    h("figcaption", {}, title, h("span", { class: "dim" }, "peak " + f(max, 0, unit))),
    h("div", { class: "bchart" }, ...data.map((d, i) => h("div", { class: "bcol", title: `#${d.label}: ` + d.parts.map((v, k) => `${series[k].name} ${f(v, 0, unit)}`).join(", ") },
      h("div", { class: "stack" }, ...d.parts.map((v, k) => h("i", { class: "seg " + series[k].cls, style: `--h:${((v || 0) / max) * 100}%;--i:${i}` }))), h("span", {}, "#" + d.label)))),
    h("div", { class: "legend" }, ...series.map((s) => h("span", {}, h("i", { class: "sw " + s.cls }), s.name))));
}
function line(title, pts, max = 1, digits = 2) {
  const W = 300, H = 100, n = pts.length, xy = pts.map((v, i) => (isNum(v) ? [n === 1 ? W / 2 : (i / (n - 1)) * W, H - 6 - (Math.min(v, max) / max) * (H - 12)] : null));
  const live = xy.filter(Boolean);
  const d = live.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const vs = pts.filter(isNum);
  return h("figure", { class: "chart", role: "img", "aria-label": `${title}: ${vs.length} values, latest ${f(vs[vs.length - 1], digits)}` },
    h("figcaption", {}, title, h("span", { class: "dim" }, vs.length ? `latest ${f(vs[vs.length - 1], digits)}` : "no values returned")),
    live.length ? svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "linechart" },
      svg("line", { x1: 0, x2: W, y1: H - 6, y2: H - 6, class: "axis" }),
      svg("path", { d: `${d} L${live[live.length - 1][0]} ${H - 6} L${live[0][0]} ${H - 6} Z`, class: "area" }),
      svg("path", { d, class: "ln", pathLength: "1" }),
      ...live.map(([x, y], i) => svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: 3, class: "dot-pt", style: `--i:${i}` }))) : h("p", { class: "empty" }, "The backend returned no values for this metric yet."));
}
function donut(title, counts) {
  const entries = Object.entries(counts).filter(([, c]) => c > 0), total = entries.reduce((a, [, c]) => a + c, 0);
  let acc = 0;
  const stops = entries.map(([, c], i) => { const a = (acc / total) * 100; acc += c; return `${PAL[i % PAL.length]} ${a}% ${(acc / total) * 100}%`; }).join(",");
  return h("figure", { class: "chart", role: "img", "aria-label": `${title}: ${entries.map(([k, c]) => `${k} ${c}`).join(", ") || "no data"}` },
    h("figcaption", {}, title),
    entries.length ? h("div", { class: "donut-wrap" }, h("div", { class: "donut", style: `background:conic-gradient(${stops})` }, h("b", {}, String(total))),
      h("ul", { class: "legend col" }, ...entries.map(([k, c], i) => h("li", {}, h("i", { class: "sw", style: `background:${PAL[i % PAL.length]}` }), `${k}: ${c}`))))
      : h("p", { class: "empty" }, "Not returned by the backend yet."));
}
function hbars(title, rows) {
  const max = Math.max(1, ...rows.map((r) => r[1] || 0));
  return h("figure", { class: "chart" }, h("figcaption", {}, title),
    h("div", { class: "hb" }, ...rows.map(([l, v, i]) => h("div", { class: "hrow" }, h("span", {}, l), h("i", { style: `--w:${((v || 0) / max) * 100}%;--i:${i}` }), h("b", {}, f(v, 1))))));
}
function heat(list) {
  const cols = list.slice(-14), fields = [...new Set(cols.flatMap((e) => (e.cxRows || []).map((r) => r[0])))];
  if (!fields.length) return h("p", { class: "empty" }, "No successful responses to check yet.");
  return h("div", { class: "heat-wrap" }, h("div", { class: "heat", role: "table", "aria-label": "Response field health", style: `--cols:${cols.length}` },
    h("span", { class: "hh" }), ...cols.map((e) => h("span", { class: "hh" }, "#" + e.id)),
    ...fields.flatMap((fl, r) => [h("span", { class: "hl" }, fl), ...cols.map((e, c) => {
      const s = (e.cxRows || []).find((x) => x[0] === fl)?.[1] || "na";
      return h("i", { class: "cell " + s, style: `--i:${r + c}`, title: `${fl} in #${e.id}: ${s}` });
    })])),
    h("div", { class: "legend" }, ...[["pass", "Present and valid"], ["fail", "Wrong type"], ["missing", "Missing"], ["na", "Request failed"]].map(([c, t]) => h("span", {}, h("i", { class: "sw cellc " + c }), t))));
}

/* ---------- response rows (the "indexes list" of the reference dashboard) ---------- */
function pill(t, c) { return h("span", { class: "pill " + c }, t); }
function fillDetail(el, ev) {
  const rows = [["Question", ev.q], ["Answer", ev.answer], ["Error", ev.error ? `${ev.error.status || "no response"}: ${ev.error.message}` : null],
    ["Model", [ev.provider, ev.model].filter(Boolean).join(" / ") || null], ["Server latency", isNum(ev.latency) ? ev.latency + " ms" : null], ["Total time", ev.ms + " ms"],
    ["Network overhead", isNum(ev.latency) ? Math.max(0, ev.ms - ev.latency) + " ms" : null], ["Tokens in / out / total", [ev.tokIn, ev.tokOut, ev.tokAll].map((v) => (v ?? "–")).join(" / ")],
    ["Retrieved / in context", ev.retrieved != null || ev.ctxUsed != null ? `${ev.retrieved ?? "–"} / ${ev.ctxUsed ?? "–"}` : null], ["Citations / labels used / invalid", ev.cx ? `${ev.citations} / ${ev.labelsUsed} / ${ev.invalid}` : null],
    ["Quality status", ev.status], ["Evidence score", isNum(ev.score) ? f(ev.score, 2) : null], ["Supported / unsupported sentences", ev.supported != null || ev.unsupported != null ? `${ev.supported ?? "–"} / ${ev.unsupported ?? "–"}` : null],
    ["Contract", ev.cx ? `${ev.cx.pass} pass, ${ev.cx.fail} fail, ${ev.cx.warn} warn, ${ev.cx.missing} missing` : null]].filter(([, v]) => v != null && v !== "");
  el.append(h("dl", { class: "kv" }, ...rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", { class: k === "Answer" || k === "Question" ? "pre" : "" }, String(v))])));
}

/* ---------- pages ---------- */
const section = (ic, title, ...kids) => h("div", { class: "sec" }, h("div", { class: "sec-title" }, icon(ic), h("h3", {}, title)), ...kids);

/* ---------- dashboard: four animated tabs ---------- */
const hint = (t = "No data yet. Ask K7X a question in Chat and every chart on this page fills in from the backend’s response.") => h("p", { class: "empty" }, t);
const statusOf = (e) => (e.error ? "Failed" : e.abstain ? "Abstain" : "Answered");
const cxPct = (e) => (e.cx ? (e.cx.pass / Math.max(1, e.cx.pass + e.cx.fail + e.cx.warn + e.cx.missing)) * 100 : null);
const frac = (v) => (isNum(v) ? v / 100 : null);

function insights(s, list) {
  const ok = list.filter((e) => e.ok), fails = list.filter((e) => !e.ok), out = [], pl = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  if (fails.length) out.push(["bad", `${fails.length} of ${s.n} requests failed. Latest error: ${fails[fails.length - 1].error?.message ?? "unknown"}`]);
  if (s.invalidTotal) out.push(["bad", `${pl(s.invalidTotal, "source label")} in answers did not match any retrieved chunk. These could be made-up citations.`]);
  const every = Object.entries(s.fields).filter(([, x]) => ok.length && x.missing === ok.length).map(([k]) => k);
  const some = Object.entries(s.fields).filter(([, x]) => x.missing > 0 && x.missing < ok.length).map(([k]) => k);
  if (every.length) out.push(["warn", `Missing from every answered response: ${every.join(", ")}.`]);
  if (some.length) out.push(["warn", `Sometimes missing: ${some.join(", ")}.`]);
  if (s.abstainN) out.push(["warn", `${pl(s.abstainN, "answer")} recommended abstaining.`]);
  if (s.down) out.push(["warn", `${pl(s.down, "answer")} rated not helpful: review ${list.filter((e) => e.rating === "down").map((e) => "#" + e.id).join(", ")}.`]);
  const lat = ok.filter((e) => isNum(e.latency));
  if (lat.length > 1 && s.avgLatency > 0) { const slow = lat.reduce((a, b) => (b.latency > a.latency ? b : a)); if (slow.latency > s.avgLatency * 1.5) out.push(["info", `Response #${slow.id} was the slowest at ${f(slow.latency)} ms, ${f(slow.latency / s.avgLatency, 1)}x the average.`]); }
  const cf = ok.filter((e) => isNum(e.conf));
  if (cf.length > 1) { const lo = cf.reduce((a, b) => (b.conf < a.conf ? b : a)); out.push(["info", `Lowest confidence: #${lo.id} at ${f(lo.conf, 2)}.`]); }
  if (isNum(s.avgOverhead) && s.avgRoundTrip > 0 && s.avgOverhead / s.avgRoundTrip > 0.4) out.push(["info", `Network and browser time is ${f((s.avgOverhead / s.avgRoundTrip) * 100)}% of total response time.`]);
  if (!out.length) out.push(["ok", "No issues found in this session’s responses."]);
  return out;
}

function overviewTab(s, list, ok) {
  const sp = { n: list.map((_, i) => i + 1), succ: list.map((_, i) => (list.slice(0, i + 1).filter((x) => x.ok).length / (i + 1)) * 100), lat: ok.map((e) => e.latency), conf: ok.map((e) => e.conf),
    cit: ok.map((e) => e.citations), cx: ok.map(cxPct), tok: ok.map(totalOf), help: list.filter((e) => e.rating).map((e) => (e.rating === "up" ? 100 : 0)) };
  const kpis = h("div", { class: "kpis" },
    kpi("Responses", "chat", s.n, 0, "", `${s.okN} ok, ${s.failN} failed`, sp.n), kpi("Success rate", "check", s.successRate, 0, "%", s.n ? "requests that returned an answer" : "no requests yet", sp.succ),
    kpi("Avg server latency", "pulse", s.avgLatency, 0, " ms", `p50 ${f(s.p50, 0)} ms, p95 ${f(s.p95, 0)} ms`, sp.lat), kpi("Avg confidence", "sparkle", s.avgConf, 2, "", `${s.abstainN} abstain recommended`, sp.conf),
    kpi("Avg citations", "file", s.avgCitations, 1, "", `${s.invalidTotal} invalid labels in answers`, sp.cit), kpi("Contract pass rate", "stack", s.contractRate, 0, "%", `${s.missingFieldsN} fields missing at least once`, sp.cx),
    kpi("Total tokens", "lines", s.tokAll || null, 0, "", `in ${f(s.tokIn)}, out ${f(s.tokOut)}`, sp.tok), kpi("Helpful rate", "up", s.helpfulRate, 0, "%", `${s.up} helpful, ${s.down} not helpful`, sp.help));
  if (!s.n) return [kpis, hint()];
  const axes = [{ l: "Success", v: frac(s.successRate) }, { l: "Confidence", v: s.avgConf }, { l: "Coverage", v: s.avgCoverage }, { l: "Contract", v: frac(s.contractRate) }, { l: "Grounding", v: frac(s.grounding) }, { l: "Helpful", v: frac(s.helpfulRate) }];
  const finds = insights(s, list);
  return [kpis,
    section("pulse", "Health at a glance", h("div", { class: "gauges" }, gauge("Success rate", s.successRate, `${s.okN} of ${s.n} requests`), gauge("Contract pass rate", s.contractRate, `${s.missingFieldsN} fields missing at least once`),
      gauge("Grounding", s.grounding, "supported share of checked sentences"), gauge("Helpful rate", s.helpfulRate, `${s.up} up, ${s.down} down`))),
    h("div", { class: "split" }, radar("Quality scorecard", axes),
      h("div", { class: "card insights" }, h("div", { class: "sec-title" }, icon("info"), h("h3", {}, "Automatic findings")), h("p", { class: "sub" }, "Rule-based checks on the response fields. They are heuristics, not proof."),
        h("ul", { class: "finds" }, ...finds.map(([k, t], i) => h("li", { class: "f-" + k, style: `--i:${i}` }, h("i"), t)))))];
}

function percTable(ok) {
  const lat = ok.map((e) => e.latency).filter(isNum), rt = ok.map((e) => e.ms).filter(isNum), ov = ok.filter((e) => isNum(e.latency)).map((e) => Math.max(0, e.ms - e.latency));
  const rows = [["Minimum", (a) => (a.length ? Math.min(...a) : null)], ["Median (p50)", (a) => pct(a, 50)], ["p90", (a) => pct(a, 90)], ["p95", (a) => pct(a, 95)], ["p99", (a) => pct(a, 99)], ["Maximum", (a) => (a.length ? Math.max(...a) : null)], ["Mean", (a) => avg(a)]];
  return h("div", { class: "tbl-wrap" }, h("table", { class: "tbl" }, h("caption", { class: "sr" }, "Latency percentiles in milliseconds"),
    h("thead", {}, h("tr", {}, h("th", {}, "Statistic"), h("th", {}, "Server latency"), h("th", {}, "Total round trip"), h("th", {}, "Network and browser"))),
    h("tbody", {}, ...rows.map(([n, fn], i) => h("tr", { class: "rise", style: `--i:${i}` }, h("td", {}, n), h("td", {}, f(fn(lat), 0, " ms")), h("td", {}, f(fn(rt), 0, " ms")), h("td", {}, f(fn(ov), 0, " ms")))))));
}
function performanceTab(s, list, ok) {
  if (!ok.length) return [hint(s.n ? "No answered responses yet, so there is nothing to chart." : undefined)];
  const w = ok.slice(-20), ids = w.map((e) => e.id); let run = 0;
  const cum = ok.map((e) => (run += totalOf(e) ?? 0)).slice(-20);
  return [section("pulse", "Latency", h("div", { class: "charts" },
      multiLine("Latency per response", ids, [{ name: "Server latency", cls: "s1", vals: w.map((e) => e.latency), fill: true }, { name: "Total round trip", cls: "s2", vals: w.map((e) => e.ms) }], " ms"),
      histogram("Server latency distribution", ok.map((e) => e.latency), { unit: " ms" }))),
    section("lines", "Tokens", h("div", { class: "charts" }, multiLine("Cumulative tokens", ids, [{ name: "Tokens so far", cls: "s3", vals: cum, fill: true }]),
      stacked("Tokens per response", w.map((e) => ({ label: e.id, parts: [e.tokIn ?? 0, e.tokOut ?? 0] })), [{ name: "Input", cls: "c1" }, { name: "Output", cls: "c3" }]))),
    section("stack", "Percentiles", percTable(ok))];
}

function fieldTable(s) {
  const rows = Object.entries(s.fields);
  if (!rows.length) return hint("No answered responses to check yet.");
  return h("div", { class: "tbl-wrap" }, h("table", { class: "tbl" }, h("caption", { class: "sr" }, "Presence of each expected response field"),
    h("thead", {}, h("tr", {}, h("th", {}, "Field"), h("th", {}, "Present"), h("th", {}, "Wrong type"), h("th", {}, "Missing"), h("th", {}, "Health"))),
    h("tbody", {}, ...rows.map(([k, x], i) => { const t = Math.max(1, x.pass + x.fail + x.missing);
      return h("tr", { class: "rise", style: `--i:${i}` }, h("td", { class: "mono" }, k), h("td", {}, String(x.pass)), h("td", {}, String(x.fail)), h("td", {}, String(x.missing)),
        h("td", {}, h("div", { class: "hbar3", title: `${x.pass} present, ${x.fail} wrong type, ${x.missing} missing` }, h("i", { class: "p", style: `--w:${(x.pass / t) * 100}%` }), h("i", { class: "f", style: `--w:${(x.fail / t) * 100}%` }), h("i", { class: "m", style: `--w:${(x.missing / t) * 100}%` }))));
    }))));
}
function qualityTab(s, list, ok) {
  if (!ok.length) return [hint(s.n ? "No answered responses yet, so there is nothing to chart." : undefined)];
  const w = ok.slice(-20), conf = ok.map((e) => e.conf);
  return [section("sparkle", "Confidence", h("div", { class: "charts" }, line("Confidence over time (0 to 1)", w.map((e) => e.conf)), histogram("Confidence distribution", conf, { edges: [0, 0.2, 0.4, 0.6, 0.8, 1], d: 1 }))),
    section("file", "Grounding", h("div", { class: "charts" },
      hbars("Retrieval funnel (average per answer)", [["Retrieved", s.avgRetrieved, 0], ["In context", s.avgCtx, 1], ["Citations returned", s.avgCitations, 2], ["Labels used in answer", s.avgLabels, 3]]),
      donut("Answer quality status", s.status), stacked("Evidence sentences", w.map((e) => ({ label: e.id, parts: [e.supported ?? 0, e.unsupported ?? 0] })), [{ name: "Supported", cls: "c3" }, { name: "Unsupported", cls: "c1" }]), donut("Models used", s.models))),
    section("stack", "Field health", fieldTable(s), heat(list))];
}

/* sortable, filterable response table */
const tbl = { key: "id", dir: "desc", filter: "all" };
const COLS = [["id", "#", (e) => e.id], ["t", "Time", (e) => e.t], ["q", "Question", (e) => e.q], ["status", "Status", statusOf], ["latency", "Server", (e) => e.latency], ["ms", "Total", (e) => e.ms],
  ["tok", "Tokens", totalOf], ["conf", "Confidence", (e) => e.conf], ["cit", "Cites", (e) => e.citations], ["cx", "Contract", cxPct], ["rating", "Rating", (e) => (e.rating ? (e.rating === "up" ? 1 : 0) : null)]];
function drawTable(host, list, animate) {
  const col = COLS.find((c) => c[0] === tbl.key), dir = tbl.dir === "asc" ? 1 : -1;
  const shown = list.filter((e) => tbl.filter === "all" || statusOf(e) === tbl.filter);
  shown.sort((a, b) => { const x = col[2](a), y = col[2](b); if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1; return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir; });
  const mx = { latency: Math.max(1, ...list.map((e) => e.latency || 0)), ms: Math.max(1, ...list.map((e) => e.ms || 0)), tok: Math.max(1, ...list.map((e) => totalOf(e) || 0)) };
  const bar = (v, k, u) => h("div", { class: "dcell" }, isNum(v) ? h("i", { class: "dbar", style: `--w:${(v / mx[k]) * 100}%` }) : null, h("span", {}, f(v, 0, u)));
  const chip = (id, label, n) => h("button", { class: "fchip", type: "button", "aria-pressed": String(tbl.filter === id), onclick: () => { tbl.filter = id; drawTable(host, list, false); } }, `${label} `, h("b", {}, String(n)));
  const body = [];
  shown.forEach((e, i) => {
    const detail = h("tr", { class: "dd", hidden: "" }, h("td", { colspan: String(COLS.length + 1) }, h("div", { class: "detail" })));
    const inspect = h("button", { class: "icon-btn", type: "button", "aria-label": `Inspect response ${e.id}`, "aria-expanded": "false", onclick: () => {
      detail.hidden = !detail.hidden; inspect.setAttribute("aria-expanded", String(!detail.hidden)); const d = detail.querySelector(".detail"); if (!detail.hidden && !d.firstChild) fillDetail(d, e);
    } }, icon("search"));
    const cp = h("button", { class: "icon-btn", type: "button", "aria-label": `Copy raw JSON of response ${e.id}`, onclick: async (ev) => { const b = ev.currentTarget; try { await navigator.clipboard.writeText(pretty(e.raw ?? e.error)); b.dataset.done = "1"; } catch { /* ignore */ } setTimeout(() => delete b.dataset.done, 1400); } }, icon("copy"), icon("check", "ic ok-ic"));
    body.push(h("tr", { class: "drow" + (animate ? " rise" : ""), style: `--i:${i}` }, h("td", {}, "#" + e.id), h("td", {}, time(e.t)), h("td", { class: "qcell", title: e.q }, e.q),
      h("td", {}, e.error ? pill("Failed", "bad") : e.abstain ? pill("Abstain", "warn") : pill("Answered", "ok")), h("td", {}, bar(e.latency, "latency", " ms")), h("td", {}, bar(e.ms, "ms", " ms")),
      h("td", {}, bar(totalOf(e), "tok", "")), h("td", {}, f(e.conf, 2)), h("td", {}, e.cx ? String(e.citations) : "–"), h("td", {}, f(cxPct(e), 0, "%")),
      h("td", {}, e.rating ? pill(e.rating === "up" ? "Helpful" : "Not helpful", e.rating === "up" ? "ok" : "bad") : "–"), h("td", { class: "acts-c" }, inspect, cp)), detail);
  });
  host.replaceChildren(
    h("div", { class: "fbar" }, h("div", { class: "chips", role: "group", "aria-label": "Filter by status" }, chip("all", "All", list.length), chip("Answered", "Answered", list.filter((e) => statusOf(e) === "Answered").length),
      chip("Abstain", "Abstain", list.filter((e) => statusOf(e) === "Abstain").length), chip("Failed", "Failed", list.filter((e) => statusOf(e) === "Failed").length)),
      h("span", { class: "dim" }, `${shown.length} of ${list.length} shown, sorted by ${col[1].toLowerCase()} ${tbl.dir === "asc" ? "ascending" : "descending"}`)),
    h("div", { class: "tbl-wrap" }, h("table", { class: "tbl dtable" }, h("caption", { class: "sr" }, "Responses in this session"),
      h("thead", {}, h("tr", {}, ...COLS.map(([k, l]) => h("th", { scope: "col", "aria-sort": tbl.key === k ? (tbl.dir === "asc" ? "ascending" : "descending") : "none" },
        h("button", { class: "th-btn", type: "button", onclick: () => { if (tbl.key === k) tbl.dir = tbl.dir === "asc" ? "desc" : "asc"; else { tbl.key = k; tbl.dir = k === "q" || k === "status" ? "asc" : "desc"; } drawTable(host, list, false); } }, l, h("span", { class: "caret", "aria-hidden": "true" }, tbl.key === k ? (tbl.dir === "asc" ? "▲" : "▼") : "")))), h("th", {}, h("span", { class: "sr" }, "Actions")))),
      h("tbody", {}, ...body))),
    shown.length ? null : hint("No responses match this filter."));
}
function responsesTab(s, list) {
  if (!list.length) return [hint("Responses appear here as customers chat. Use the magnifier to inspect one and the copy icon for its raw JSON.")];
  const host = h("div", { class: "tbl-host" }); drawTable(host, list, true);
  return [section("chat", "Responses", h("div", { class: "sec-sub" }, h("span", { class: "pill info" }, `${s.n} total`)), host)];
}

const TABS = [["overview", "Overview", "home"], ["performance", "Performance", "pulse"], ["quality", "Quality", "sparkle"], ["responses", "Responses", "chat"]];
const BUILD = { overview: overviewTab, performance: performanceTab, quality: qualityTab, responses: responsesTab };
let tab = "overview";

export function renderDashboard(root) {
  const s = summarize(), list = events, ok = list.filter((e) => e.ok);
  let armed = false;
  const resetBtn = h("button", {
  class: "btn danger",
  type: "button",
  onclick: (e) => {
    const button = e.currentTarget;

    if (!armed) {
      armed = true;
      button.lastChild.textContent = " Click again to confirm";

      setTimeout(() => {
        armed = false;
        button.lastChild.textContent = " Reset session data";
      }, 3000);
    } else {
      reset();
      armed = false;
      button.lastChild.textContent = " Reset session data";
    }
  }
}, icon("trash"), " Reset session data");
  const latest = [...ok].reverse().find((e) => e.model || e.provider);
  const panel = h("div", { class: "tabpanel", role: "tabpanel", id: "dash-panel" });
  const buttons = TABS.map(([id, label, ic]) => h("button", { role: "tab", type: "button", id: "dt-" + id, "aria-controls": "dash-panel", onclick: () => pick(id) }, icon(ic), label));
  function pick(id, focus) {
    tab = id;
    buttons.forEach((b, i) => { const on = TABS[i][0] === id; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; if (on) panel.setAttribute("aria-labelledby", b.id); });
    panel.replaceChildren(...BUILD[id](s, list, ok)); panel.classList.remove("tab-in"); void panel.offsetWidth; panel.classList.add("tab-in");
    if (focus) buttons[TABS.findIndex((t) => t[0] === id)].focus();
  }
  buttons.forEach((b, i) => b.addEventListener("keydown", (e) => { const n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key]; if (n != null) { e.preventDefault(); pick(TABS[(n + TABS.length) % TABS.length][0], true); } }));
  root.replaceChildren(
    h("div", { class: "meta between" }, h("div", { class: "meta" },
      h("span", { class: "mchip strong" }, icon("sparkle"), "K7X AI"), h("span", { class: "mchip" }, icon("stack"), latest ? [latest.provider, latest.model].filter(Boolean).join(" / ") : "No model reported yet"),
      h("span", { class: "mchip" }, icon("chat"), `${s.n} ${s.n === 1 ? "response" : "responses"}`)), resetBtn),
    h("hr"), h("div", { class: "dtabs", role: "tablist", "aria-label": "Dashboard sections" }, ...buttons), panel);
  pick(tab);
}

export function renderUsage(root) {
  const s = summarize(), ok = events.filter((e) => e.ok), m = Object.keys(s.models)[0];
  const stat = (l, ic, v) => h("div", { class: "stat" }, h("div", { class: "stat-l" }, icon(ic), h("span", {}, l)), h("p", { class: "stat-v" }, f(v)));
  const rows = [["Requests", f(s.n), "every chat message sent"], ["Failed requests", f(s.failN), "errors or success: false"], ["Average server latency", f(s.avgLatency, 0, " ms"), "latency_ms"],
    ["Median server latency", f(s.p50, 0, " ms"), "latency_ms, 50th percentile"], ["Slowest 5% (p95)", f(s.p95, 0, " ms"), "latency_ms, 95th percentile"], ["Average total time", f(s.avgRoundTrip, 0, " ms"), "browser round trip"],
    ["Average network overhead", f(s.avgOverhead, 0, " ms"), "round trip minus latency_ms"], ["Average tokens per answer", f(s.avgTokens, 0), "usage"], ["Average retrieved chunks", f(s.avgRetrieved, 1), "retrieved_count"],
    ["Average chunks in context", f(s.avgCtx, 1), "context_chunks_used"], ["Average citation coverage", isNum(s.avgCoverage) ? f(s.avgCoverage, 2) : "–", "citation_coverage"]];
  root.replaceChildren(
    section("stack", "Model", h("div", { class: "card plan" }, h("div", { class: "plan-top" }, h("p", { class: "plan-t" }, m || "No model reported yet"), h("span", { class: "pill info" }, "This session")),
      h("div", { class: "plan-row" }, h("span", { class: "dim" }, icon("pulse"), " Window"), h("b", {}, s.first ? `${time(s.first)} to ${time(s.last)}` : "–")),
      h("div", { class: "plan-row" }, h("span", { class: "dim" }, icon("chat"), " Responses"), h("b", {}, `${s.okN} answered, ${s.failN} failed`)))),
    h("hr"),
    section("lines", "Token usage", h("div", { class: "stats3" }, stat("Input tokens", "upload", s.tokIn), stat("Output tokens", "sparkle", s.tokOut), stat("Total tokens", "lines", s.tokAll))),
    h("div", { class: "tbl-wrap" }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, h("th", {}, "Metric"), h("th", {}, "Value"), h("th", {}, "Source field"))),
      h("tbody", {}, ...rows.map(([a, b, c]) => h("tr", {}, h("td", {}, a), h("td", {}, b), h("td", { class: "dim" }, c)))))),
    ok.length ? null : h("p", { class: "empty" }, "No answered requests yet, so the values above show a dash."));
}

let includeText = false;
export function renderReport(root) {
  const rep = buildReport(includeText), json = JSON.stringify(rep, null, 2);
  const eye = h("button", { class: "icon-btn", type: "button", "aria-pressed": String(includeText), "aria-label": includeText ? "Hide conversation text" : "Include conversation text", onclick: () => { includeText = !includeText; renderReport(root); } }, icon(includeText ? "eyeoff" : "eye"));
  root.replaceChildren(
    section("file", "Session report", h("p", { class: "sub" }, "A labelled snapshot of this session’s analytics you can paste into another tool or send to an engineer."),
      h("div", { class: "field" }, h("p", { class: "sub" }, "Report ID"), h("div", { class: "fbox" }, h("p", { class: "fv" }, rep.report_id), (() => { const b = h("button", { class: "icon-btn", type: "button", "aria-label": "Copy report ID", onclick: () => copy(rep.report_id, b, "") }, icon("copy"), icon("check", "ic ok-ic")); return b; })())),
      h("div", { class: "field" }, h("p", { class: "sub" }, "Conversation text"), h("div", { class: "fbox" }, h("p", { class: "fv" }, includeText ? "Included: questions and answers are in the report" : "Not included: numbers and field health only"), eye)),
      h("div", { class: "note-i" }, icon("info"), h("p", {}, "Keep this private. When conversation text is included, the report contains what customers typed and what K7X answered."))),
    h("hr"),
    section("lines", "Report preview", h("div", { class: "preview-bar" }, h("span", { class: "dim" }, `${json.length.toLocaleString()} characters, ${rep.responses.length} responses`),
      h("div", { class: "acts" }, btn("copy", "Copy", "ghost", (e) => copy(json, e.currentTarget)),
        btn("download", "Download", "ghost", () => { const a = document.createElement("a"), u = URL.createObjectURL(new Blob([json], { type: "application/json" })); a.href = u; a.download = rep.report_id + ".json"; a.click(); URL.revokeObjectURL(u); }))),
      h("pre", { class: "report-pre" }, json)));
}
