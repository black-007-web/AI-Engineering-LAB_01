/* K7X AI: chart primitives. Pure SVG/DOM presentation of numbers that were already returned by the backend.
   Nothing here talks to the backend. All text goes through textContent, never innerHTML. */
import { h } from "./api.js";

export const isNum = (v) => typeof v === "number" && Number.isFinite(v);
export const f = (v, d = 0, u = "") => (isNum(v) ? v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d }) + u : "–");
export const reduce = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const NS = "http://www.w3.org/2000/svg";
export const svg = (tag, attrs = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...kids); return e; };
export const icon = (n, c = "ic") => { const s = svg("svg", { class: c, "aria-hidden": "true" }); s.append(svg("use", { href: "#i-" + n })); return s; };

export function countUp(el, v, d = 0, u = "") {
  if (!isNum(v) || reduce() || typeof requestAnimationFrame !== "function") { el.textContent = f(v, d, u); return; }
  const t0 = performance.now(), dur = 800;
  const step = () => { const p = Math.min(1, Math.max(0, (performance.now() - t0) / dur)); el.textContent = f(v * (1 - Math.pow(1 - p, 3)), d, u); if (p < 1) requestAnimationFrame(step); else el.textContent = f(v, d, u); };
  requestAnimationFrame(step);
}
const nice = (m) => { if (!(m > 0)) return 1; const p = Math.pow(10, Math.floor(Math.log10(m))); return Math.ceil(m / p) * p; };
const caption = (title, right) => h("figcaption", {}, title, right ? h("span", { class: "dim" }, right) : null);

/* tiny trend line inside a KPI card */
export function spark(vals) {
  const v = vals.filter(isNum);
  if (v.length < 2) return h("span", { class: "spark none" });
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const d = v.map((y, i) => `${i ? "L" : "M"}${((i / (v.length - 1)) * 100).toFixed(1)} ${(24 - ((y - lo) / span) * 20).toFixed(1)}`).join(" ");
  return svg("svg", { viewBox: "0 0 100 28", class: "spark", preserveAspectRatio: "none", "aria-hidden": "true" }, svg("path", { d: `${d} L100 28 L0 28 Z`, class: "spark-area" }), svg("path", { d, class: "spark-ln", pathLength: "1" }));
}

/* semicircle gauge, value 0..100 */
export function gauge(title, value, sub) {
  const A = 157.08, off = isNum(value) ? A * (1 - Math.min(100, Math.max(0, value)) / 100) : A;
  const num = h("b", { class: "gauge-v" }, "–"); countUp(num, value, 0, "%");
  return h("figure", { class: "chart gauge", role: "img", "aria-label": `${title}: ${isNum(value) ? f(value, 0, "%") : "no data"}` },
    svg("svg", { viewBox: "0 0 120 68", class: "gauge-svg" }, svg("path", { d: "M10 60A50 50 0 0 1 110 60", class: "g-track" }), svg("path", { d: "M10 60A50 50 0 0 1 110 60", class: "g-arc", style: `--off:${off}` })),
    num, h("figcaption", {}, title), h("small", { class: "dim" }, sub || ""));
}

/* radar scorecard: axes = [{ l, v }] with v from 0 to 1 (or null = no data) */
export function radar(title, axes) {
  const cx = 130, cy = 112, R = 78, n = axes.length, pt = (i, r) => [cx + Math.sin((2 * Math.PI * i) / n) * r, cy - Math.cos((2 * Math.PI * i) / n) * r];
  const poly = (r) => axes.map((_, i) => pt(i, r).map((x) => x.toFixed(1)).join(",")).join(" ");
  const data = axes.map((a, i) => pt(i, R * Math.min(1, Math.max(0, isNum(a.v) ? a.v : 0))));
  return h("figure", { class: "chart radar", role: "img", "aria-label": `${title}: ` + axes.map((a) => `${a.l} ${isNum(a.v) ? f(a.v * 100, 0, "%") : "no data"}`).join(", ") },
    caption(title, "0 to 100%"),
    svg("svg", { viewBox: "0 0 260 224", class: "radar-svg" },
      ...[0.25, 0.5, 0.75, 1].map((k) => svg("polygon", { points: poly(R * k), class: "r-ring" })),
      ...axes.map((_, i) => { const [x, y] = pt(i, R); return svg("line", { x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1), class: "r-axis" }); }),
      svg("g", { class: "r-data" }, svg("polygon", { points: data.map((p) => p.map((x) => x.toFixed(1)).join(",")).join(" "), class: "r-poly" }), ...data.map(([x, y]) => svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: 3.2, class: "r-dot" }))),
      ...axes.map((a, i) => { const [x, y] = pt(i, R + 16); const t = svg("text", { x: x.toFixed(1), y: (y + 3).toFixed(1), class: "r-lbl" + (isNum(a.v) ? "" : " nodata"), "text-anchor": x < cx - 4 ? "end" : x > cx + 4 ? "start" : "middle" }); t.textContent = a.l; return t; })));
}

/* one or more lines over responses; first series may be filled (area) */
export function multiLine(title, ids, series, unit = "") {
  const W = 420, H = 156, L = 42, Rt = 10, T = 10, B = 22, n = ids.length;
  const all = series.flatMap((s) => s.vals.filter(isNum)), max = nice(Math.max(0, ...all));
  const X = (i) => L + (n === 1 ? (W - L - Rt) / 2 : (i / (n - 1)) * (W - L - Rt)), Y = (v) => T + (H - T - B) * (1 - v / max);
  const grid = [0, 0.5, 1].map((t) => { const y = Y(max * t).toFixed(1), lab = svg("text", { x: L - 6, y: (+y + 3).toFixed(1), class: "ax-lbl", "text-anchor": "end" }); lab.textContent = f(max * t, max < 10 ? 1 : 0); return [svg("line", { x1: L, x2: W - Rt, y1: y, y2: y, class: "gl" }), lab]; }).flat();
  const xl = [0, n - 1].filter((i, k, a) => a.indexOf(i) === k && ids[i] != null).map((i) => { const t = svg("text", { x: X(i).toFixed(1), y: H - 5, class: "ax-lbl", "text-anchor": i === 0 && n > 1 ? "start" : n > 1 ? "end" : "middle" }); t.textContent = "#" + ids[i]; return t; });
  const lines = series.map((s, k) => {
    const pts = s.vals.map((v, i) => (isNum(v) ? [X(i), Y(v), v, i] : null)).filter(Boolean);
    if (!pts.length) return [];
    const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
    return [s.fill ? svg("path", { d: `${d} L${pts[pts.length - 1][0].toFixed(1)} ${Y(0).toFixed(1)} L${pts[0][0].toFixed(1)} ${Y(0).toFixed(1)} Z`, class: "ml-area " + s.cls }) : null,
      svg("path", { d, class: "ml-ln " + s.cls, pathLength: "1", style: `--d:${k * 0.25}s` }),
      ...pts.map(([x, y, v, i]) => { const c = svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: 3, class: "ml-dot " + s.cls, style: `--i:${i}` }); const t = svg("title"); t.textContent = `${s.name} #${ids[i]}: ${f(v, 0, unit)}`; c.append(t); return c; })].filter(Boolean);
  }).flat();
  return h("figure", { class: "chart", role: "img", "aria-label": `${title}: ` + series.map((s) => `${s.name} latest ${f([...s.vals].reverse().find(isNum), 0, unit)}`).join(", ") },
    caption(title, `peak ${f(Math.max(0, ...all), 0, unit)}`),
    all.length ? svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "mlchart" }, ...grid, ...xl, ...lines) : h("p", { class: "empty" }, "The backend returned no values for this metric yet."),
    h("div", { class: "legend" }, ...series.map((s) => h("span", {}, h("i", { class: "sw " + s.cls }), s.name))));
}

/* histogram: edges are bucket boundaries; defaults to 6 equal buckets between min and max */
export function histogram(title, vals, { edges, unit = "", d = 0 } = {}) {
  const v = vals.filter(isNum);
  let e = edges;
  if (!e) { const lo = Math.min(...v), hi = Math.max(...v), step = (hi - lo) / 6 || 1; e = Array.from({ length: 7 }, (_, i) => lo + step * i); if (hi === lo) e = [lo, lo + 1]; }
  const counts = e.slice(0, -1).map((lo, i) => v.filter((x) => (i === e.length - 2 ? x >= lo && x <= e[i + 1] : x >= lo && x < e[i + 1])).length), max = Math.max(1, ...counts);
  return h("figure", { class: "chart", role: "img", "aria-label": `${title}: ` + counts.map((c, i) => `${f(e[i], d)} to ${f(e[i + 1], d)}: ${c}`).join(", ") },
    caption(title, `${v.length} values`),
    v.length ? h("div", { class: "bchart hist" }, ...counts.map((c, i) => h("div", { class: "bcol", title: `${f(e[i], d, unit)} to ${f(e[i + 1], d, unit)}: ${c}` },
      h("b", { class: "hv" }, String(c)), h("div", { class: "stack" }, h("i", { class: "seg c1", style: `--h:${(c / max) * 100}%;--i:${i}` })), h("span", {}, f(e[i], d))))) : h("p", { class: "empty" }, "No values yet."));
}

/* horizontal bars for labelled values (CSV group results). Values come from the backend; nothing is calculated here. */
export function barChart(title, labels, values, valueLabel = "") {
  const pts = labels.map((l, i) => ({ l: String(l), v: values[i] })).filter((p) => isNum(p.v));
  const max = Math.max(...pts.map((p) => Math.abs(p.v)), 0) || 1;
  return h("figure", { class: "chart hbars", role: "img", "aria-label": `${title}: ` + pts.map((p) => `${p.l} ${f(p.v, 2)}`).join(", ") },
    caption(title, valueLabel),
    pts.length ? h("div", { class: "hb-list" }, ...pts.map((p, i) => h("div", { class: "hb-row", title: `${p.l}: ${f(p.v, 2)}` },
      h("span", { class: "hb-l" }, p.l),
      h("div", { class: "hb-track" }, h("i", { class: "hb-fill", style: `--w:${(Math.abs(p.v) / max) * 100}%;--i:${i}` })),
      h("b", { class: "hb-v" }, f(p.v, 2))))) : h("p", { class: "empty" }, "No values to chart."));
}
