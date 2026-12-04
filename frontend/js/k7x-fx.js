// K7X.AI motion layer, modelled on the Framer "portfolite" project:
// appear-in-view (y20 + blur10 spring), word-by-word text reveal, ticker with faded edges,
// cursor ring, spotlight/tilt/magnetic hover, count-up stats, particle network. Visual only: no API or auth code here.
const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;
const FINE = matchMedia("(pointer:fine)").matches;
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const seen = new WeakSet();

/* 1. appear-in-view + count-up */
const countUp = (el) => {
  const m = el.textContent.trim().match(/^(\D*?)([\d,]*\.?\d+)(.*)$/); if (!m || RM) return;
  const to = parseFloat(m[2].replace(/,/g, "")), dec = (m[2].split(".")[1] || "").length, t0 = performance.now();
  const tick = (t) => { const p = Math.min(1, (t - t0) / 900), v = to * (1 - Math.pow(1 - p, 3));
    el.textContent = m[1] + v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) + m[3]; if (p < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
};
const io = new IntersectionObserver((es) => es.forEach((e) => {
  if (!e.isIntersecting) return; const el = e.target; io.unobserve(el); el.classList.add("fx-in");
  if (el.matches(".kpi")) countUp($(".kpi-v", el) || el);
  setTimeout(() => { el.removeAttribute("data-fx"); el.classList.remove("fx-in"); el.style.removeProperty("--d"); }, 1400);
}), { threshold: 0.08 });
const REVEAL = ".kpi,.chart,.rrow,.card,.page-head,.fbox,.heat-wrap,.finds li,.src";
function tag(root) {
  if (RM || !root.querySelectorAll) return;
  $$(REVEAL, root).forEach((el, i) => { if (seen.has(el)) return; seen.add(el);
    el.dataset.fx = "1"; el.style.setProperty("--d", (i % 9) * 60 + "ms"); io.observe(el); });
}

/* 2. word-by-word blur-in headings */
function split(el) {
  if (!el || el.dataset.split || RM) return; el.dataset.split = "1";
  const words = el.textContent.trim().split(/\s+/); el.setAttribute("aria-label", words.join(" ")); el.textContent = "";
  words.forEach((w, i) => { const s = document.createElement("span"); s.className = "fx-w"; s.setAttribute("aria-hidden", "true");
    s.style.setProperty("--i", i); s.textContent = w; el.append(s, " "); });
}

/* 3. ticker with faded edges */
function ticker() {
  const host = $("#chat-empty"); if (!host || $(".ticker", host)) return;
  const items = ["Grounded answers", "Source citations", "Document search", "Usage analytics", "Evaluation reports", "Secure sign-in", "K7X.AI"];
  const row = items.map((t) => `<span>${t}</span>`).join("");
  host.insertAdjacentHTML("beforeend", `<div class="ticker" aria-hidden="true"><div class="ticker-track">${row}${row}</div></div>`);
}

/* 4. cursor ring + spotlight + tilt + magnetic */
function pointer() {
  if (!FINE || RM) return;
  const ring = Object.assign(document.createElement("div"), { className: "fx-ring" }), dot = Object.assign(document.createElement("div"), { className: "fx-dot" });
  document.body.append(ring, dot);
  let x = -50, y = -50, rx = x, ry = y;
  addEventListener("pointermove", (e) => {
    x = e.clientX; y = e.clientY; dot.style.transform = `translate(${x}px,${y}px)`;
    const hot = e.target.closest?.("a,button,input,textarea,[role=tab],.suggests button"); ring.classList.toggle("hot", !!hot);
    const card = e.target.closest?.(".kpi,.chart,.card,.rrow,.suggests button,.glass,.composer");
    if (card) { const r = card.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
      card.style.setProperty("--mx", px + "px"); card.style.setProperty("--my", py + "px");
      if (card.matches(".glass,.kpi")) card.style.transform = `perspective(900px) rotateX(${((py / r.height) - .5) * -5}deg) rotateY(${((px / r.width) - .5) * 5}deg)`; }
    const mag = e.target.closest?.(".btn,.icon-btn,.suggests button");
    if (mag) { const r = mag.getBoundingClientRect(); mag.style.translate = `${(e.clientX - r.left - r.width / 2) * .15}px ${(e.clientY - r.top - r.height / 2) * .25}px`; }
  }, { passive: true });
  addEventListener("pointerout", (e) => { const t = e.target; if (t.style && t.matches?.(".glass,.kpi")) t.style.transform = ""; if (t.style && t.matches?.(".btn,.icon-btn,.suggests button")) t.style.translate = ""; });
  (function loop() { rx += (x - rx) * .16; ry += (y - ry) * .16; ring.style.transform = `translate(${rx}px,${ry}px)`; requestAnimationFrame(loop); })();
}

/* 5. particle network (auth screen + chat hero) */
function net(host, rgb) {
  if (!host || RM || $(".fx-net", host)) return;
  const c = Object.assign(document.createElement("canvas"), { className: "fx-net" }), g = c.getContext("2d"); host.prepend(c);
  let w, h, ps = [], on = true, mx = -999, my = -999;
  const fit = () => { const r = host.getBoundingClientRect(), d = devicePixelRatio || 1; w = c.width = r.width * d; h = c.height = r.height * d; g.setTransform(d, 0, 0, d, 0, 0); w = r.width; h = r.height;
    ps = Array.from({ length: Math.round(Math.min(60, w * h / 16000)) }, () => ({ x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - .5) * .4, vy: (Math.random() - .5) * .4 })); };
  new ResizeObserver(fit).observe(host); fit();
  host.addEventListener("pointermove", (e) => { const r = host.getBoundingClientRect(); mx = e.clientX - r.left; my = e.clientY - r.top; });
  new IntersectionObserver(([e]) => { on = e.isIntersecting; }).observe(host);
  (function draw() {
    requestAnimationFrame(draw); if (!on || document.hidden) return; g.clearRect(0, 0, w, h); const col = rgb();
    ps.forEach((p, i) => { p.x += p.vx; p.y += p.vy; if (p.x < 0 || p.x > w) p.vx *= -1; if (p.y < 0 || p.y > h) p.vy *= -1;
      const dm = Math.hypot(p.x - mx, p.y - my); if (dm < 140) { p.x += (mx - p.x) * .006; p.y += (my - p.y) * .006; }
      g.fillStyle = `rgba(${col},.6)`; g.beginPath(); g.arc(p.x, p.y, 1.4, 0, 7); g.fill();
      for (let j = i + 1; j < ps.length; j++) { const q = ps[j], d = Math.hypot(p.x - q.x, p.y - q.y);
        if (d < 120) { g.strokeStyle = `rgba(${col},${(1 - d / 120) * .22})`; g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(q.x, q.y); g.stroke(); } } });
  })();
}

/* 6. chat answers appear word by word, directly on the page */
function revealAnswer(li) {
  const b = $(".bubble", li); if (!b || RM || b.classList.contains("dots")) return;
  const walk = document.createTreeWalker(b, NodeFilter.SHOW_TEXT), nodes = []; let n;
  while ((n = walk.nextNode())) if (n.nodeValue.trim() && !n.parentElement?.closest(".analysis")) nodes.push(n); // exact results (tables, charts) appear at once, not word by word
  let i = 0;
  nodes.forEach((t) => { const f = document.createDocumentFragment();
    t.nodeValue.split(/(\s+)/).forEach((w) => { if (!w) return; if (/^\s+$/.test(w)) return f.append(w);
      const sp = document.createElement("span"); sp.className = "fx-ww"; sp.style.setProperty("--i", Math.min(i++, 70)); sp.textContent = w; f.append(sp); });
    t.replaceWith(f); });
}
function chatFx() {
  const log = $("#chat-log"); if (!log) return;
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1 && n.matches(".row.bot")) revealAnswer(n); }))).observe(log, { childList: true });
}

function devCard() {
  const d = $("#dev-dialog"); if (!d) return;
  $$("[data-dev]").forEach((b) => b.addEventListener("click", () => d.showModal()));
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
}

function init() {
  devCard();
  chatFx();
  ticker();
  split($("#chat-empty h3"));
  tag(document.body);
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) { tag(n); $$(".page-head h2", n).forEach(split); } }))).observe($("#main") || document.body, { childList: true, subtree: true });
  net($("#auth"), () => "255,255,255");
  net($("#chat-empty"), () => (document.documentElement.classList.contains("dark") ? "255,255,255" : "0,0,0"));
  pointer();
}
document.readyState === "loading" ? addEventListener("DOMContentLoaded", init) : init();
