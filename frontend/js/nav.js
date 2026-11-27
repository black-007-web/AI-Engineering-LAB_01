/* Smooth page-to-page navigation for every page: fade out, then go (the new page fades in from CSS). */
(() => {
  const d = document.documentElement, still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  addEventListener("pageshow", (e) => { if (e.persisted) d.classList.remove("leaving"); });
  addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target || a.hasAttribute("download")) return;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin || !/\.html$/.test(u.pathname) || (u.pathname === location.pathname && u.search === location.search)) return;
    e.preventDefault(); d.classList.add("leaving");
    setTimeout(() => { location.href = u.href; }, still ? 0 : 170);
  });
})();
