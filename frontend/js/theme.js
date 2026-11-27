import { $, $$ } from "./api.js";

const KEY = "rind-theme"; // light | dark | system (a per-viewer convenience, so localStorage is fine)
const mq = matchMedia("(prefers-color-scheme: dark)");
const read = () => { try { return localStorage.getItem(KEY) || "dark"; } catch { return "system"; } };

function apply(t) {
  const dark = t === "dark" || (t === "system" && mq.matches);
  document.documentElement.classList.toggle("dark", dark);
  document.documentElement.classList.toggle("light", !dark);
  $("#theme-btn use").setAttribute("href", "#i-" + { light: "sun", dark: "moon", system: "monitor" }[t]);
  $$("#theme-menu [data-theme]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.theme === t)));
}

export function initTheme() {
  const btn = $("#theme-btn"), menu = $("#theme-menu");
  const close = (focus) => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); if (focus) btn.focus(); };
  apply(read());
  mq.addEventListener("change", () => read() === "system" && apply("system"));
  btn.addEventListener("click", () => {
    menu.hidden = !menu.hidden; btn.setAttribute("aria-expanded", String(!menu.hidden));
    if (!menu.hidden) (menu.querySelector("[aria-checked=true]") || menu.firstElementChild).focus();
  });
  $$("#theme-menu [data-theme]").forEach((b) => b.addEventListener("click", () => {
    try { localStorage.setItem(KEY, b.dataset.theme); } catch { /* ignore */ }
    apply(b.dataset.theme); close(true);
  }));
  menu.addEventListener("keydown", (e) => {
    const items = [...menu.querySelectorAll("button")], i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  });
  document.addEventListener("keydown", (e) => e.key === "Escape" && !menu.hidden && close(true));
  document.addEventListener("click", (e) => { if (!menu.hidden && !$("#theme").contains(e.target)) close(false); });
}
