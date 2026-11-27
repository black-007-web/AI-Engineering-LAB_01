
import { renderMarkdown } from "./markdown.js";

export function renderAnswer(answer) {
  try {
    return renderMarkdown(answer);
  } catch (error) {
    console.error("K7X answer rendering failed:", error);

    const fallback = document.createElement("div");
    fallback.className = "ans";
    fallback.textContent = String(answer ?? "");

    return fallback;
  }
}
