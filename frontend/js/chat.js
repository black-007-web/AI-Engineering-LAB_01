import { api, $, h, msg, busy, pretty, stats, last, noteTokens } from "./api.js";

export function initChat() {
  const form = $("#chat-form"), input = $("#chat-input"), list = $("#chat-log"),
        err = $("#chat-msg"), empty = $("#chat-empty"), btn = $("#chat-send");
  const add = (role, text, meta) => {
    empty.hidden = true;
    const li = h("li", { class: "row " + role }, h("div", { class: "bubble" }, text, meta ? h("small", {}, meta) : null));
    list.append(li); li.scrollIntoView({ block: "end", behavior: "smooth" }); return li;
  };
  const grow = () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 200) + "px"; };
  input.addEventListener("input", grow);
  document.querySelectorAll("[data-suggest]").forEach((b) => b.addEventListener("click", () => { input.value = b.dataset.suggest; grow(); input.focus(); }));
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
  $("#chat-clear").addEventListener("click", () => { list.replaceChildren(); empty.hidden = false; msg(err, "", ""); });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const prompt = input.value.trim(); if (!prompt) return;
    msg(err, "", ""); add("user", prompt); input.value = ""; grow();
    const typing = h("li", { class: "row bot" }, h("div", { class: "bubble dots", "aria-label": "The assistant is thinking" }, h("i"), h("i"), h("i")));
    list.append(typing); typing.scrollIntoView({ block: "end" });
    try {
      const d = await busy(btn, () => api("/api/v1/llm/chat", { method: "POST", json: { prompt } }));
      typing.remove(); stats.chats++; noteTokens(d);
      const text = d?.answer ?? pretty(d); last.kind = "Chat"; last.text = text;
      add("bot", text, [d?.provider, d?.model, d?.latency_ms != null ? d.latency_ms + " ms" : null].filter(Boolean).join(" / "));
    } catch (x) { typing.remove(); msg(err, "error", x.message); }
  });
}
