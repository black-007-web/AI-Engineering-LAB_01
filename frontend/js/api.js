import { API_BASE_URL } from "./config.js";
import { getToken } from "./auth.js";

/* ---- tiny DOM helpers (all text goes through textContent / text nodes, never innerHTML) ---- */
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  e.append(...kids.filter((k) => k != null));
  return e;
}
export function msg(el, kind, text) {
  el.hidden = !text; el.className = "msg " + kind; el.textContent = text || "";
  el.setAttribute("role", kind === "error" ? "alert" : "status");
}
export async function busy(btn, fn) {
  btn.disabled = true; btn.setAttribute("aria-busy", "true"); btn.classList.add("busy");
  try { return await fn(); } finally { btn.disabled = false; btn.removeAttribute("aria-busy"); btn.classList.remove("busy"); }
}
export const pretty = (v) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));

/* ---- session-only analytics + last output (browser memory, resets on refresh) ---- */
export const stats = { requests: 0, ok: 0, failed: 0, latencies: [], tokens: 0, uploads: 0, chats: 0, asks: 0, summaries: 0 };
export const last = { kind: "", text: "" };
const subs = new Set();
export const onStats = (f) => subs.add(f);
function record(ok, ms) {
  stats.requests++; ok ? stats.ok++ : stats.failed++;
  if (ms) stats.latencies = [...stats.latencies, Math.round(ms)].slice(-20);
  subs.forEach((f) => f(stats));
}
export function noteTokens(d) {
  const mdl = [d?.provider, d?.model].filter(Boolean).join(" / "); // active-model chip in the top bar
  if (mdl) { const c = document.querySelector("#model-chip"); if (c) { c.hidden = false; document.querySelector("#model-text").textContent = mdl; } }
  const u = d?.usage ?? d ?? {};
  stats.tokens += Number(u.total_tokens ?? (u.prompt_tokens || 0) + (u.completion_tokens || 0)) || 0;
}

/* ---- errors ---- */
export class ApiError extends Error {
  constructor(message, status, body) { super(message); this.status = status; this.body = body; }
}
const NET = () => `Can’t reach the backend at ${API_BASE_URL}. Check that it is running and that its CORS settings allow ${location.origin}.`;
function detail(d, s) {
  const x = d && d.detail;
  if (typeof x === "string") return x;
  if (Array.isArray(x)) return x.map((e) => e.msg || JSON.stringify(e)).join("; ");
  return ({ 401: "Your session is invalid or expired. Sign in again.", 403: "You don’t have access to this.", 404: "Not found.",
    413: "That file is too large for the backend.", 415: "The backend doesn’t accept that file type.",
    422: "The backend rejected the request as invalid.", 429: "Too many requests. Wait a moment and retry." })[s] || `Request failed (HTTP ${s}).`;
}
const parse = (t) => { try { return t ? JSON.parse(t) : null; } catch { return t; } };
/* ---- backend health check with timeout ---- */
export async function checkBackendHealth(timeoutMs = 8000) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${API_BASE_URL}/health`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal: controller.signal,
    });

    if (!response.ok) return false;

    const data = await response.json();
    return data?.status === "healthy";
  } catch {
    return false;
  } finally {
    clearTimeout(timeout);
  }
}
async function need() {
  const t = await getToken();
  if (!t) throw new ApiError("Your session has ended. Sign in again.", 401);
  return t;
}

/* ---- JSON requests ---- */
export async function api(path, { method = "GET", json, auth = true, track = true } = {}) {
  const headers = { Accept: "application/json" };
  if (auth) headers.Authorization = "Bearer " + (await need());
  let body;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  const t0 = performance.now();
  let res;
  try { res = await fetch(API_BASE_URL + path, { method, headers, body }); }
  catch { if (track) record(false); throw new ApiError(NET(), 0); }
  const data = parse(await res.text());
  if (track) record(res.ok, performance.now() - t0);
  if (!res.ok) throw new ApiError(detail(data, res.status), res.status, data);
  return data;
}

/* ---- multipart POST with a file and text fields (chat image attachments) ---- */
export async function postForm(path, fields, file) {
  const headers = { Accept: "application/json", Authorization: "Bearer " + (await need()) };
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v != null && v !== "") fd.append(k, v);
  fd.append("file", file); // browser sets the multipart boundary itself
  const t0 = performance.now();
  let res;
  try { res = await fetch(API_BASE_URL + path, { method: "POST", headers, body: fd }); }
  catch { record(false); throw new ApiError(NET(), 0); }
  const data = parse(await res.text());
  record(res.ok, performance.now() - t0);
  if (!res.ok) throw new ApiError(detail(data, res.status), res.status, data);
  return data;
}

/* ---- multipart upload (XHR only so we can report real upload progress) ---- */
export async function upload(path, file, onProgress) {
  const token = await need();
  return new Promise((resolve, reject) => {
    const fd = new FormData(); fd.append("file", file); // browser sets the multipart boundary itself
    const x = new XMLHttpRequest(), t0 = performance.now();
    x.open("POST", API_BASE_URL + path);
    x.setRequestHeader("Authorization", "Bearer " + token);
    x.setRequestHeader("Accept", "application/json");
    x.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    x.onerror = () => { record(false); reject(new ApiError(NET(), 0)); };
    x.onload = () => {
      const d = parse(x.responseText), ok = x.status < 400;
      record(ok, performance.now() - t0);
      ok ? resolve(d) : reject(new ApiError(detail(d, x.status), x.status, d));
    };
    x.send(fd);
  });
}
