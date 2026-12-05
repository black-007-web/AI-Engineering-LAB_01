/* K7X.AI: customer-facing assistant (RAG answers in a standard chat) + analytics dashboard. */
import { isConfigured, onAuth, getToken, signIn, signUp, signOut } from "./auth.js";
import { api, postForm, $, $$, h, msg, busy, noteTokens, checkBackendHealth } from "./api.js";
import { CHAT_IMAGE_EXTENSIONS, MAX_UPLOAD_MB } from "./config.js";
import { renderAnalysis, initSaved } from "./analysis.js";
import { initTheme } from "./theme.js";
import { analyze } from "./debug.js";
import { record, rate, onData } from "./k7x-data.js";
import { renderDashboard, renderUsage, renderReport, icon } from "./k7x-views.js";
import { renderGreeting } from "./greeting.js";
import { renderAnswer } from "./answer-ui/answer-renderer.js";

const CUSTOMER = new URLSearchParams(location.search).get("mode") === "customer"; // ?mode=customer hides analytics and the sidebar
if (CUSTOMER) document.body.classList.add("customer");
const VIEWS = CUSTOMER ? ["chat"] : ["chat", "dashboard", "usage", "report"];
const RENDER = { dashboard: [renderDashboard, "#dash-body"], usage: [renderUsage, "#usage-body"], report: [renderReport, "#report-body"] };
const GROUP = { chat: "Assistant", dashboard: "Analytics", usage: "Analytics", report: "Analytics" };
const setScreen = (s) => (document.body.dataset.screen = s);
const text = (sel, v) => ($(sel).textContent = v);
function userDisplayName(user) {
  const metadataName = String(
    user.user_metadata?.full_name || user.user_metadata?.name || "",
  ).trim();
  if (metadataName) return metadataName;
  return String(user.email || "").split("@")[0].replace(/[._+-]+/g, " ").trim() || "there";
}
let active = "chat";

/* ---------- session (sign-in lives in login.html: one login for the whole site) ---------- */
const toLogin = () => location.replace("login.html?auth=signin&next=" + encodeURIComponent("k7x.html" + location.hash));
["#signout", "#signout-top"].forEach((id) => $(id).addEventListener("click", async () => { try { await signOut(); } finally { location.href = "index.html"; } }));
onAuth((s) => {
  if (!s) return toLogin();
  const name = userDisplayName(s.user);
  const initials = name.split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
  text("#who", name); renderGreeting($("#hero-title"), $("#hero-sub"), { name, email: s.user.email }); text("#avatar", initials || "?"); setScreen("app");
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
$("#chat-new").addEventListener("click", () => { setConversation(null); setAttached(null); log.replaceChildren(); follow = true; jump.hidden = true; empty.hidden = false; msg(err, "", ""); input.focus(); });

/* ---------- conversation memory + image/PDF attachment ---------- */
let conversationId = null; // set by the backend on the first reply; every later message continues the same conversation
let attached = null;       // one image or PDF waiting to be sent with the next message
const attachBtn = $("#chat-attach"), fileIn = $("#chat-file"), chip = $("#chat-chip");
if (fileIn) fileIn.accept = CHAT_IMAGE_EXTENSIONS.join(",");
function setAttached(file) {
  attached = file;
  if (!chip) return;
  chip.hidden = !file;
  chip.replaceChildren(...(file ? [h("span", { class: "chip-name" }, file.name),
    h("button", { class: "fb-btn", type: "button", "aria-label": "Remove attachment", onclick: () => setAttached(null) }, "✕")] : []));
  input.placeholder = file ? "Ask about this file, or leave empty to extract its text" : "Ask K7X.AI anything";
  if (fileIn) fileIn.value = "";
}
if (attachBtn && fileIn) {
  attachBtn.addEventListener("click", () => fileIn.click());
  fileIn.addEventListener("change", () => {
    const f = fileIn.files[0]; if (!f) return;
    const ext = "." + f.name.split(".").pop().toLowerCase();
    if (!CHAT_IMAGE_EXTENSIONS.includes(ext)) { fileIn.value = ""; return msg(err, "error", `Attach an image or PDF (${CHAT_IMAGE_EXTENSIONS.join(", ")}).`); }
    if (f.size > MAX_UPLOAD_MB * 1048576) { fileIn.value = ""; return msg(err, "error", `That file is larger than ${MAX_UPLOAD_MB} MB.`); }
    msg(err, "", ""); setAttached(f); input.focus();
  });
}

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

/* ---------- persistent conversation history ---------- */
const historyDialog = $("#conversations-dialog");
const historyList = $("#conversations-list");
const historyMsg = $("#conversations-msg");

async function restoreConversation(id, closeDialog = true) {
  const result = await api(
    "/api/v1/conversations/" + encodeURIComponent(id) + "/messages",
    { track: false },
  );
  const messages = Array.isArray(result?.messages) ? result.messages : [];

  setConversation(id);
  log.replaceChildren();
  empty.hidden = messages.length > 0;
  let latestQuestion = "";

  for (const message of messages) {
    if (message.role === "user") {
      latestQuestion = String(message.content || "");
      bubble("user", latestQuestion);
      continue;
    }

    if (message.role !== "assistant") continue;
    const answer = String(message.content || "");
    const restoredAnalysis = message.metadata?.analysis
      ? renderAnalysis(
          { answer, analysis: message.metadata.analysis },
          { question: latestQuestion, conversationId },
        )
      : null;
    bubble("bot", renderAnswer(plain(answer, true)), restoredAnalysis);
  }

  if (closeDialog && historyDialog?.open) historyDialog.close();
}

async function loadConversationList() {
  if (!historyList) return [];
  msg(historyMsg, "", "");
  historyList.replaceChildren(h("li", { class: "soft" }, "Loading conversations…"));

  const result = await api("/api/v1/conversations", { track: false });
  const conversations = Array.isArray(result?.conversations)
    ? result.conversations
    : [];

  historyList.replaceChildren(
    ...(conversations.length
      ? conversations.map((item) => {
          const button = h(
            "button",
            { class: "btn ghost sm history-open", type: "button" },
            item.title || "Conversation",
          );
          button.addEventListener("click", async () => {
            button.disabled = true;
            try {
              await restoreConversation(item.id);
            } catch (error) {
              msg(historyMsg, "error", error.message);
              button.disabled = false;
            }
          });
          return h(
            "li",
            { class: "history-item" },
            button,
            h(
              "small",
              { class: "dim" },
              item.updated_at
                ? new Date(item.updated_at).toLocaleString()
                : "",
            ),
          );
        })
      : [h("li", { class: "soft" }, "No saved conversations yet.")]),
  );

  return conversations;
}

if (historyDialog && historyList) {
  $("#conversations-open").addEventListener("click", async () => {
    historyDialog.showModal();
    try {
      await loadConversationList();
    } catch (error) {
      historyList.replaceChildren();
      msg(historyMsg, "error", error.message);
    }
  });
  $("#conversations-close").addEventListener("click", () => historyDialog.close());
  historyDialog.addEventListener("click", (event) => {
    if (event.target === historyDialog) historyDialog.close();
  });
}

/* ---------- sidebar chat list + refresh prompt ---------- */
const sideChats = $("#side-chats");
const ACTIVE_KEY = "k7x-active-chat"; // survives a refresh of this tab only
const activeStore = {
  get() { try { return sessionStorage.getItem(ACTIVE_KEY); } catch { return null; } },
  set(value) { try { value ? sessionStorage.setItem(ACTIVE_KEY, value) : sessionStorage.removeItem(ACTIVE_KEY); } catch { /* storage unavailable */ } },
};
function setConversation(id) {
  conversationId = id || null;
  activeStore.set(conversationId);
  markActiveChat();
}
function markActiveChat() {
  if (!sideChats) return;
  $$(".side-chat", sideChats).forEach((li) => li.classList.toggle("active", li.dataset.id === conversationId));
}
function chatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString([], { day: "numeric", month: "short" });
}
function resetChatView() {
  setConversation(null); setAttached(null); log.replaceChildren();
  follow = true; jump.hidden = true; empty.hidden = false; msg(err, "", "");
}
async function loadSideChats() {
  if (!sideChats || CUSTOMER) return;
  try {
    const result = await api("/api/v1/conversations", { track: false });
    const chats = Array.isArray(result?.conversations) ? result.conversations : [];
    sideChats.replaceChildren(...(chats.length
      ? chats.slice(0, 20).map(sideChatItem)
      : [h("li", { class: "side-empty" }, "Your chats will appear here.")]));
    markActiveChat();
  } catch { /* history is optional: the chat still works without it */ }
}
function sideChatItem(chat) {
  const title = chat.title || "Conversation";
  const open = h("button", { class: "side-chat-open", type: "button", title },
    h("span", { class: "side-chat-title" }, title),
    h("small", { class: "side-chat-time" }, chatTime(chat.updated_at)));
  open.addEventListener("click", async () => {
    try { await restoreConversation(chat.id, false); location.hash = "#/chat"; closeNav(); }
    catch (error) { msg(err, "error", error.message); }
  });
  const del = h("button", { class: "side-chat-del", type: "button", "aria-label": "Delete chat: " + title, title: "Delete chat" }, "✕");
  let armed = 0;
  del.addEventListener("click", async () => {
    if (!armed) { // first click asks, second click deletes
      del.textContent = "Delete?"; del.classList.add("armed");
      armed = setTimeout(() => { armed = 0; del.textContent = "✕"; del.classList.remove("armed"); }, 3000);
      return;
    }
    clearTimeout(armed); del.disabled = true;
    try {
      await api("/api/v1/conversations/" + encodeURIComponent(chat.id), { method: "DELETE", track: false });
      if (chat.id === conversationId) resetChatView();
      await loadSideChats();
    } catch (error) { del.disabled = false; msg(err, "error", error.message); }
  });
  return h("li", { class: "side-chat", "data-id": chat.id }, open, del);
}

/* after a refresh: offer a new chat (the old one stays in the sidebar) */
async function startupChat() {
  loadSideChats();
  const id = activeStore.get();
  const dialog = $("#refresh-dialog");
  if (!id || !dialog || typeof dialog.showModal !== "function") return setConversation(null);
  let choice = "continue"; // closing the box any other way keeps the chat
  const done = (value) => { choice = value; dialog.close(); };
  $("#refresh-new").onclick = () => done("new");
  $("#refresh-continue").onclick = () => done("continue");
  dialog.addEventListener("close", async () => {
    if (choice === "new") return resetChatView();
    try { await restoreConversation(id, false); }
    catch (error) { setConversation(null); msg(err, "error", `That chat could not be reopened: ${error.message}`); }
  }, { once: true });
  dialog.showModal();
}

/* K7X chat shows a plain answer: no [s1]/[1] markers and no trailing References/Sources block (the dashboard keeps them) */
const plain = (t) => String(t ?? "")
  .replace(/\n+[ \t]*(?:#+[ \t]*)?\**(?:references?|sources?|citations?)\**[ \t]*:?[ \t]*\n[\s\S]*$/i, "")
  .replace(/[ \t]*\[(?:s|src|source)[ \t]*\d+(?:[ \t]*[,;][ \t]*(?:s|src|source)?[ \t]*\d+)*\]/gi, "") // [s1], [s2, s3]
  .replace(/(^|\s)(?:\[\d+(?:[ \t]*[,;][ \t]*\d+)*\])+/g, "$1") // bare [1] only when it stands alone, so array[0] survives
  .replace(/[ \t]+([.,;:!?])/g, "$1").replace(/[ \t]{2,}/g, " ").trim();

function showQuotaLimit(message) {
  const dialog = $("#rag-limit-dialog");
  if (!dialog) return;
  const copy = $("#rag-limit-copy");
  if (copy && message) copy.textContent = message;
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
  const extra = renderAnalysis(run.data, { question: run.q, conversationId });
  const up = h("button", { class: "fb-btn", type: "button", "aria-label": "Helpful", "aria-pressed": "false" }, icon("up"));
  const down = h("button", { class: "fb-btn", type: "button", "aria-label": "Not helpful", "aria-pressed": "false" }, icon("down"));
  const cp = h("button", { class: "fb-btn", type: "button", "aria-label": "Copy answer" }, icon("copy"), icon("check", "ic ok-ic"));
  const vote = (v, me, other) => me.addEventListener("click", () => { const r = rate(ev.id, v); me.setAttribute("aria-pressed", String(r === v)); other.setAttribute("aria-pressed", "false"); });
  vote("up", up, down); vote("down", down, up);
  cp.addEventListener("click", async () => { try { await navigator.clipboard.writeText(plain(A.answer)); cp.dataset.done = "1"; } catch { /* ignore */ } setTimeout(() => delete cp.dataset.done, 1400); });
  return [
    renderAnswer(plain(A.answer, true)),
    A.abstain ? h("p", { class: "soft" }, "I’m not fully certain about this answer. Please double-check anything important.") : null,
    extra,
    h("div", { class: "fb" }, up, down, cp),
  ];
}
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const typed = input.value.trim(), file = attached;
  if ((!typed && !file) || send.disabled) return;
  const question = typed || (file ? "Extract the text from " + file.name : "");
  msg(err, "", ""); bubble("user", file ? h("span", { class: "att" }, "📎 " + file.name, typed ? h("br") : null, typed) : question); input.value = ""; grow(); setAttached(null);
  const typing = h("li", { class: "row bot" }, h("div", { class: "bubble dots", "aria-label": "K7X.AI is thinking" }, h("i"), h("i"), h("i")));
  log.append(typing); follow = true; goEnd();
  const run = { q: question, payload: { question, top_k: 5, conversation_id: conversationId } }, t0 = performance.now();
  try {
    run.data = await busy(send, () => file
      ? postForm("/api/v1/analysis/image", { question: typed, conversation_id: conversationId }, file)
      : api("/rag/ask", { method: "POST", json: run.payload }));
    noteTokens(run.data);
    if (run.data?.conversation_id) setConversation(run.data.conversation_id);
    loadSideChats();
  }
  catch (x) { run.error = x; }
  run.ms = Math.round(performance.now() - t0); typing.remove();
  const ev = record(run);
  if (ev.error) { input.value = typed; grow(); if (file) setAttached(file); }
  if (ev.error?.status === 429) {
    showQuotaLimit(ev.error.message);
  } else if (ev.error) {
    msg(err, "error", CUSTOMER ? "Sorry, something went wrong. Please try again in a moment." : ev.error.message);
  }
  else bubble("bot", ...answerParts(run, ev));
  input.focus();
});

initTheme();
initSaved();
route();
getToken().then((t) => {
  if (!t) return toLogin();
  return startupChat();
}).catch(() => toLogin());
