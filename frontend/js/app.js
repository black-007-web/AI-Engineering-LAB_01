import { isConfigured, onAuth, getToken, signOut } from "./auth.js";
import { api, $, $$, h, msg, busy, stats, last, onStats, checkBackendHealth } from "./api.js";
import { sessionDocs, initDocuments } from "./documents.js";
import { initTheme } from "./theme.js";
import { initChat } from "./chat.js";
import { initRag } from "./rag.js";
import { initSummarization } from "./summarization.js";

const VIEWS = ["overview", "chat", "documents", "ask", "summarize", "analytics"];
const toLogin = () => location.replace("login.html?auth=signin&next=" + encodeURIComponent("dashboard.html" + location.hash));
const text = (sel, v) => ($(sel).textContent = v);
let email = "";

/* ---------- landing + auth ---------- */
if (!isConfigured) $("#cfg-banner").hidden = false;
/* sign-in lives in k7x.html only (one login for the whole site) */
$("#signout").addEventListener("click", async () => { try { await signOut(); } finally { location.href = "index.html"; } });

onAuth((s) => {
  if (s) { email = s.user.email; text("#who", email); text("#avatar", (email[0] || "?").toUpperCase()); renderOverview(); verifyMe(); }
  else toLogin();
});

/* ---------- routing ---------- */
function route() {
  const v = location.hash.replace("#/", ""), name = VIEWS.includes(v) ? v : "overview";
  $$(".view").forEach((s) => (s.hidden = s.id !== "view-" + name));
  $$("nav a").forEach((a) => (a.dataset.view === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  if (name === "overview") renderOverview();
  if (name === "analytics") renderAnalytics();
  text("#crumb-page", $(`nav a[data-view="${name}"]`).textContent.trim());
  closeNav();
  $(`#view-${name} h2`).focus({ preventScroll: true });
  $("#main").scrollTo({ top: 0 });
}
addEventListener("hashchange", route);

/* mobile drawer (the sidebar slides in on small screens) */
function closeNav() { document.body.classList.remove("nav-open"); $("#scrim").hidden = true; $("#menu-btn").setAttribute("aria-expanded", "false"); }
$("#menu-btn").addEventListener("click", () => {
  const open = !document.body.classList.contains("nav-open");
  document.body.classList.toggle("nav-open", open); $("#scrim").hidden = !open; $("#menu-btn").setAttribute("aria-expanded", String(open));
});
$("#scrim").addEventListener("click", closeNav);
addEventListener("keydown", (e) => e.key === "Escape" && closeNav());
/* ---------- backend health ---------- */
let healthInFlight = false;
let healthResolved = false;

async function health() {
  if (healthInFlight) return;

  healthInFlight = true;

  if (!healthResolved) {
    $$("[data-health]").forEach((e) => (e.dataset.health = "checking"));
    $$("[data-health-text]").forEach(
      (e) => (e.textContent = "Checking backend...")
    );
  }

  try {
    const online = await checkBackendHealth();

    const kind = online ? "ok" : "down";
    const label = online ? "Backend online" : "Backend offline";

    $$("[data-health]").forEach((e) => (e.dataset.health = kind));
    $$("[data-health-text]").forEach((e) => (e.textContent = label));
  } finally {
    healthResolved = true;
    healthInFlight = false;
  }
}

health();
setInterval(health, 20000);
/* ---------- overview (spatial) ---------- */
async function verifyMe() {
  try {
    const d = await api("/api/v1/users/me");
    text("#ov-me", "The backend accepted your session.");
    const rows = Object.entries(d || {}).filter(([, v]) => v != null && typeof v !== "object").slice(0, 5);
    $("#ov-profile").replaceChildren(...rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, String(v))]));
  } catch (x) { text("#ov-me", x.message); }
}
function renderOverview() {
  text("#ov-hello", email ? `Signed in as ${email}` : "Welcome");
  text("#ov-docs", sessionDocs.length);
  text("#ov-last-kind", last.kind || "Nothing yet");
  text("#ov-last", last.text ? last.text.slice(0, 420) + (last.text.length > 420 ? "…" : "") : "Chat, ask a document or summarize, and the latest result lands here.");
}
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const ov = $("#view-overview");
  ov.addEventListener("pointermove", (e) => {
    const r = ov.getBoundingClientRect();
    ov.style.setProperty("--ry", ((e.clientX - r.left) / r.width - 0.5) * 8 + "deg");
    ov.style.setProperty("--rx", -((e.clientY - r.top) / r.height - 0.5) * 6 + "deg");
  });
  ov.addEventListener("pointerleave", () => { ov.style.setProperty("--rx", "0deg"); ov.style.setProperty("--ry", "0deg"); });
}

/* ---------- analytics (session-only, neumorphic) ---------- */
function renderAnalytics() {
  const s = stats, rate = s.requests ? Math.round((s.ok / s.requests) * 100) : 0;
  const avg = s.latencies.length ? Math.round(s.latencies.reduce((a, b) => a + b) / s.latencies.length) : null;
  $(".ring").style.setProperty("--p", rate);
  text("#an-rate", s.requests ? rate + "%" : "–");
  text("#an-req", s.requests); text("#an-fail", s.failed);
  text("#an-lat", avg == null ? "–" : avg + " ms");
  text("#an-up", s.uploads); text("#an-chat", s.chats); text("#an-ask", s.asks); text("#an-sum", s.summaries);
  text("#an-tok", s.tokens || "–");
  const max = Math.max(1, ...s.latencies);
  $("#an-bars").replaceChildren(...s.latencies.map((v) => h("i", { style: `--h:${(v / max) * 100}%`, title: v + " ms" })));
  $("#an-empty").hidden = s.requests > 0;
}
onStats(() => !$("#view-analytics").hidden && renderAnalytics());

initTheme(); initChat(); initDocuments(); initRag(); initSummarization();
/* route straight away (the shell is already on screen) and fall back to the landing page only if there is truly no session */
route();
getToken().then((t) => { if (!t) toLogin(); });
