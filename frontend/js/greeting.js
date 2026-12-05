/* Hero greeting for the K7X chat page: a different friendly line on each visit.
   Pure functions (no DOM access) so they can be tested on their own. */

const BOSS_EMAILS = ["mdfarial100@gmail.com"];

const daypart = (hour) => (hour < 5 ? "night" : hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening");

/* {name} is highlighted in the page. Keep each line short: it is the big headline. */
const USER_LINES = [
  "Welcome back, {name}.",
  "Hey {name}, what's up?",
  "Good {daypart}, {name}.",
  "Hey {name}, how was your day?",
  "Welcome back, {name}. How can I help?",
  "Great to see you, {name}.",
  "Hi {name}, what are we working on?",
];
const BOSS_LINES = [
  "Welcome back, {name}.",
  "Good {daypart}, {name}.",
  "Welcome back, {name}. How can I help?",
  "At your service, {name}.",
  "Hey {name}, what's the plan today?",
];
const SUB_LINES = [
  "How can I help you today?",
  "Ask about your documents, a spreadsheet or an image.",
  "Ready when you are.",
  "Questions, calculations, pivots: just ask.",
];
const HINT = "Press Enter to send, Shift+Enter for a new line.";

export const isBoss = (email) => BOSS_EMAILS.includes(String(email || "").trim().toLowerCase());
export const firstName = (name) => String(name || "").trim().split(/\s+/)[0] || "there";

/* returns { parts: [{text, name?}], sub, key } where key identifies the chosen line */
export function pickGreeting({ name, email, hour = new Date().getHours(), random = Math.random, avoid = null } = {}) {
  const boss = isBoss(email);
  const lines = boss ? BOSS_LINES : USER_LINES;
  const choices = lines.map((_, i) => i).filter((i) => `${boss ? "b" : "u"}${i}` !== avoid);
  const index = choices[Math.floor(random() * choices.length)];
  const who = boss ? "boss" : firstName(name);
  const template = lines[index].replaceAll("{daypart}", daypart(hour));
  const parts = template.split("{name}").flatMap((text, i, all) => (i < all.length - 1 ? [{ text }, { text: who, name: true }] : [{ text }])).filter((p) => p.text);
  const sub = `${SUB_LINES[Math.floor(random() * SUB_LINES.length)]} ${HINT}`;
  return { parts, sub, key: `${boss ? "b" : "u"}${index}` };
}

/* paints the greeting into the hero headline + sub line (word-by-word reveal like the rest of the page) */
export function renderGreeting(title, sub, options) {
  if (!title) return;
  let avoid = null;
  try { avoid = sessionStorage.getItem("k7x-greeting"); } catch { /* storage unavailable */ }
  const g = pickGreeting({ ...options, avoid });
  try { sessionStorage.setItem("k7x-greeting", g.key); } catch { /* ignore */ }
  title.dataset.split = "1";
  title.setAttribute("aria-label", g.parts.map((p) => p.text).join(""));
  title.textContent = "";
  let i = 0;
  g.parts.forEach((part) => {
    part.text.split(/(\s+)/).forEach((chunk) => {
      if (!chunk) return;
      if (/^\s+$/.test(chunk)) return title.append(" ");
      const span = document.createElement("span");
      span.className = "fx-w" + (part.name ? " hero-name" : "");
      span.setAttribute("aria-hidden", "true");
      span.style.setProperty("--i", i++);
      span.textContent = chunk;
      title.append(span);
    });
  });
  if (sub) sub.textContent = g.sub;
}
