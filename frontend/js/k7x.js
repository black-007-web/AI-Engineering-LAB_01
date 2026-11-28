/* K7X.AI: customer-facing assistant (RAG answers in a standard chat) + analytics dashboard. */
import { isConfigured, onAuth, getToken, signIn, signUp, signOut } from "./auth.js";
import { api, $, $$, h, msg, busy, noteTokens, checkBackendHealth } from "./api.js";
import { initTheme } from "./theme.js";
import { analyze } from "./debug.js";
import { record, rate, onData } from "./k7x-data.js";
import { renderDashboard, renderUsage, renderReport, icon } from "./k7x-views.js";
import { renderAnswer } from "./answer-ui/answer-renderer.js";

const CUSTOMER = new URLSearchParams(location.search).get("mode") === "customer"; // ?mode=customer hides analytics and the sidebar
if (CUSTOMER) document.body.classList.add("customer");
const VIEWS = CUSTOMER ? ["chat"] : ["chat", "dashboard", "usage", "report"];
const RENDER = { dashboard: [renderDashboard, "#dash-body"], usage: [renderUsage, "#usage-body"], report: [renderReport, "#report-body"] };
const GROUP = { chat: "Assistant", dashboard: "Analytics", usage: "Analytics", report: "Analytics" };
const setScreen = (s) => (document.body.dataset.screen = s);
const text = (sel, v) => ($(sel).textContent = v);
let active = "chat";

/* ---------- session (sign-in lives in login.html: one login for the whole site) ---------- */
const toLogin = () => location.replace("login.html?auth=signin&next=" + encodeURIComponent("k7x.html" + location.hash));
["#signout", "#signout-top"].forEach((id) => $(id).addEventListener("click", async () => { try { await signOut(); } finally { location.href = "index.html"; } }));
onAuth((s) => {
  if (!s) return toLogin();
  text("#who", s.user.email); text("#avatar", (s.user.email[0] || "?").toUpperCase()); setScreen("app");
});

/* ---------- routing + mobile drawer ---------- */
function route() {
  const v = location.hash.replace("#/", ""); active = VIEWS.includes(v) ? v : "chat";
  $$(".view").forEach((s) => (s.hidden = s.id !== "view-" + active));
  $$("nav a").forEach((a) => (a.dataset.view === active ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  text("#crumb-page", $(`nav a[data-view="${active}"]`).textContent.trim()); text("#crumb-group", GROUP[active]);
  closeNav();
  if (RENDER[active]) RENDER[active][0]($(RENDER[active][1]));
  $(`#view-${active} h2`).focus({ preventScroll: true });
  $("#main").scrollTo({ top: 0 });
}
addEventListener("hashchange", route);
onData(() => RENDER[active] && RENDER[active][0]($(RENDER[active][1])));
function closeNav() { document.body.classList.remove("nav-open"); $("#scrim").hidden = true; $("#menu-btn").setAttribute("aria-expanded", "false"); }
$("#menu-btn").addEventListener("click", () => {
  const open = !document.body.classList.contains("nav-open");
  document.body.classList.toggle("nav-open", open); $("#scrim").hidden = !open; $("#menu-btn").setAttribute("aria-expanded", String(open));
});
$("#scrim").addEventListener("click", closeNav);
addEventListener("keydown", (e) => e.key === "Escape" && closeNav());

/* ---------- backend health ---------- */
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

setInterval(() => {
  if (!document.hidden) health();
}, 20000);

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) health();
});

/* ---------- chat ---------- */
const log = $("#chat-log"), empty = $("#chat-empty"), form = $("#chat-form"), input = $("#chat-input"), err = $("#chat-msg"), send = $("#chat-send");
const grow = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 200) + "px"; };
input.addEventListener("input", grow);
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
$$("[data-suggest]").forEach((b) => b.addEventListener("click", () => { input.value = b.dataset.suggest; grow(); input.focus(); }));
$("#chat-new").addEventListener("click", () => { log.replaceChildren(); follow = true; jump.hidden = true; empty.hidden = false; msg(err, "", ""); input.focus(); });

/* ---------- auto-scroll: follow the conversation, never fight a reader ---------- */
const scroller = $("#main"), jump = $("#chat-jump"), REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
let follow = true, lock = false;
const nearEnd = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 120;
const toEnd = (smooth) => scroller.scrollTo({ top: scroller.scrollHeight, behavior: smooth && !REDUCED ? "smooth" : "auto" });
const goEnd = () => { lock = true; toEnd(true); setTimeout(() => (lock = false), 700); };
scroller.addEventListener("scroll", () => { if (!lock) follow = nearEnd(); jump.hidden = nearEnd() || !log.children.length; }, { passive: true }); // scrolling up pauses following
jump.addEventListener("click", () => { follow = true; jump.hidden = true; goEnd(); });
new ResizeObserver(() => { if (follow) toEnd(false); else if (log.children.length) jump.hidden = false; }).observe(log); // answer words arriving make the log grow

function bubble(role, ...kids) {
  empty.hidden = true;
  const li = h("li", { class: "row " + role }, h("div", { class: "bubble" }, ...kids));
  log.append(li); if (role === "user") follow = true; if (follow) goEnd(); return li;
}
/* K7X chat shows a plain answer: no [s1]/[1] markers and no trailing References/Sources block (the dashboard keeps them) */
const plain = (t) => String(t ?? "")
  .replace(/\n+[ \t]*(?:#+[ \t]*)?\**(?:references?|sources?|citations?)\**[ \t]*:?[ \t]*\n[\s\S]*$/i, "")
  .replace(/[ \t]*\[(?:s|src|source)[ \t]*\d+(?:[ \t]*[,;][ \t]*(?:s|src|source)?[ \t]*\d+)*\]/gi, "") // [s1], [s2, s3]
  .replace(/(^|\s)(?:\[\d+(?:[ \t]*[,;][ \t]*\d+)*\])+/g, "$1") // bare [1] only when it stands alone, so array[0] survives
  .replace(/[ \t]+([.,;:!?])/g, "$1").replace(/[ \t]{2,}/g, " ").trim();

function showRagLimit() {
  const dialog = $("#rag-limit-dialog");
  if (!dialog) return;
  if (typeof dialog.showModal === "function") {
    if (!dialog.open) dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }
}

const ragLimitDialog = $("#rag-limit-dialog");
if (ragLimitDialog) {
  ragLimitDialog.addEventListener("click", (event) => {
    if (event.target === ragLimitDialog) ragLimitDialog.close();
  });
}

function answerParts(run, ev) {
  const A = analyze(run);
  const up = h("button", { class: "fb-btn", type: "button", "aria-label": "Helpful", "aria-pressed": "false" }, icon("up"));
  const down = h("button", { class: "fb-btn", type: "button", "aria-label": "Not helpful", "aria-pressed": "false" }, icon("down"));
  const cp = h("button", { class: "fb-btn", type: "button", "aria-label": "Copy answer" }, icon("copy"), icon("check", "ic ok-ic"));
  const vote = (v, me, other) => me.addEventListener("click", () => { const r = rate(ev.id, v); me.setAttribute("aria-pressed", String(r === v)); other.setAttribute("aria-pressed", "false"); });
  vote("up", up, down); vote("down", down, up);
  cp.addEventListener("click", async () => { try { await navigator.clipboard.writeText(plain(A.answer)); cp.dataset.done = "1"; } catch { /* ignore */ } setTimeout(() => delete cp.dataset.done, 1400); });
  return [
    renderAnswer(plain(A.answer, true)),
    A.abstain ? h("p", { class: "soft" }, "I’m not fully certain about this answer. Please double-check anything important.") : null,
    h("div", { class: "fb" }, up, down, cp),
  ];
}
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = input.value.trim(); if (!question || send.disabled) return;
  msg(err, "", ""); bubble("user", question); input.value = ""; grow();
  const typing = h("li", { class: "row bot" }, h("div", { class: "bubble dots", "aria-label": "K7X.AI is thinking" }, h("i"), h("i"), h("i")));
  log.append(typing); follow = true; goEnd();
  const run = { q: question, payload: { question, top_k: 5 } }, t0 = performance.now();
  try { run.data = await busy(send, () => api("/rag/ask", { method: "POST", json: run.payload })); noteTokens(run.data); }
  catch (x) { run.error = x; }
  run.ms = Math.round(performance.now() - t0); typing.remove();
  const ev = record(run);
  if (ev.error) { input.value = question; grow(); }
  if (ev.error?.status === 429) {
    showRagLimit();
  } else if (ev.error) {
    msg(err, "error", CUSTOMER ? "Sorry, something went wrong. Please try again in a moment." : ev.error.message);
  }
  else bubble("bot", ...answerParts(run, ev));
  input.focus();
});

initTheme();
route();
getToken().then((t) => { if (!t) toLogin(); });
