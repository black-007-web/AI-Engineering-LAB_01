/* Landing page behaviour: health chip, reveal-on-scroll, count-up, particle network, spotlight, scrollspy. */
import { checkBackendHealth, $, $$ } from "./api.js";
const RM = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ---------- backend health ---------- */
let healthInFlight = false;

async function health() {
  if (healthInFlight) return;

  healthInFlight = true;

  try {
    const online = await checkBackendHealth();

    const kind = online ? "ok" : "down";
    const label = online ? "Backend online" : "Backend offline";

    $$("[data-health]").forEach((e) => {
      e.dataset.health = kind;
    });

    $$("[data-health-text]").forEach((e) => {
      e.textContent = label;
    });
  } finally {
    healthInFlight = false;
  }
}

health();

setInterval(() => {
  if (!document.hidden) health();
}, 20000);

/* reveal + count-up */
const count = (el) => { const to = +el.dataset.to; if (RM || !to) return (el.textContent = to); const t0 = performance.now();
  (function f(t) { const p = Math.min(1, (t - t0) / 1100); el.textContent = Math.round(to * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(f); })(t0); };
const io = new IntersectionObserver((es) => es.forEach((e) => { if (!e.isIntersecting) return; io.unobserve(e.target); e.target.classList.add("in"); const n = $("[data-to]", e.target); if (n) count(n); }), { threshold: 0.12 });
$$(".rv").forEach((el) => io.observe(el));
setTimeout(() => $$(".rv:not(.in)").forEach((el) => el.classList.add("in")), 4000); // safety net

/* nav state, scrollspy, back-to-top */
const nav = $("#nav"), totop = $("#totop"), links = $$(".links a");
const onScroll = () => { nav.classList.toggle("stuck", scrollY > 24); totop.classList.toggle("on", scrollY > 700); };
addEventListener("scroll", onScroll, { passive: true }); onScroll();
totop.addEventListener("click", () => scrollTo({ top: 0, behavior: RM ? "auto" : "smooth" }));
const spy = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) links.forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + e.target.id)); }), { rootMargin: "-45% 0px -50% 0px" });
$$("section[id]").forEach((s) => spy.observe(s));
$("#yr").textContent = new Date().getFullYear();

/* spotlight that follows the pointer on cards */
addEventListener("pointermove", (e) => { const c = e.target.closest?.(".sp"); if (!c) return; const r = c.getBoundingClientRect(); c.style.setProperty("--mx", e.clientX - r.left + "px"); c.style.setProperty("--my", e.clientY - r.top + "px"); }, { passive: true });

/* particle network behind the hero */
(function () {
  const c = $("#net"); if (!c || RM) return; const g = c.getContext("2d"); let w, h, ps = [], on = true, mx = -999, my = -999;
  const fit = () => { const r = c.getBoundingClientRect(), d = devicePixelRatio || 1; c.width = r.width * d; c.height = r.height * d; g.setTransform(d, 0, 0, d, 0, 0); w = r.width; h = r.height;
    ps = Array.from({ length: Math.round(Math.min(80, w * h / 14000)) }, () => ({ x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - .5) * .35, vy: (Math.random() - .5) * .35 })); };
  new ResizeObserver(fit).observe(c); fit();
  c.parentElement.addEventListener("pointermove", (e) => { const r = c.getBoundingClientRect(); mx = e.clientX - r.left; my = e.clientY - r.top; });
  new IntersectionObserver(([e]) => (on = e.isIntersecting)).observe(c);
  (function draw() { requestAnimationFrame(draw); if (!on || document.hidden) return; g.clearRect(0, 0, w, h);
    ps.forEach((p, i) => { p.x += p.vx; p.y += p.vy; if (p.x < 0 || p.x > w) p.vx *= -1; if (p.y < 0 || p.y > h) p.vy *= -1;
      if (Math.hypot(p.x - mx, p.y - my) < 150) { p.x += (mx - p.x) * .008; p.y += (my - p.y) * .008; }
      g.fillStyle = "rgba(255,255,255,.65)"; g.beginPath(); g.arc(p.x, p.y, 1.5, 0, 7); g.fill();
      for (let j = i + 1; j < ps.length; j++) { const q = ps[j], d = Math.hypot(p.x - q.x, p.y - q.y); if (d < 130) { g.strokeStyle = `rgba(255,255,255,${(1 - d / 130) * .22})`; g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(q.x, q.y); g.stroke(); } } }); })();
})();
