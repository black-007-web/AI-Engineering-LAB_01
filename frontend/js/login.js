/* Single sign-in / create-account page for the whole site. */
import { isConfigured, onAuth, signIn, signUp } from "./auth.js";
import { $, $$, msg, busy } from "./api.js";

const Q = new URLSearchParams(location.search);
const NEXT = ((n) => (/^(dashboard|k7x)\.html(#[\w\/-]*)?$/.test(n || "") ? n : "dashboard.html"))(Q.get("next")); // same-site pages only
let mode = "signin";
if (!isConfigured) $("#cfg-banner").hidden = false;
function setMode(m) {
  mode = m;
  $("#auth-title").textContent = m === "signup" ? "Create your account" : "Welcome back";
  $("#auth-submit").textContent = m === "signup" ? "Create account" : "Sign in";
  $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.mode === m)));
  $("#auth-pass").autocomplete = m === "signup" ? "new-password" : "current-password";
  msg($("#auth-msg"), "", "");
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
setMode(Q.get("auth") === "signup" ? "signup" : "signin");
$("#auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const m = $("#auth-msg");
  if (!isConfigured) return msg(m, "error", "Add your Supabase project URL and publishable key to js/config.js first.");
  const f = new FormData(e.target), em = f.get("email").trim(), pw = f.get("password");
  try {
    await busy($("#auth-submit"), async () => {
      if (mode === "signup") {
        const { data } = await signUp(em, pw);
        if (!data.session) { setMode("signin"); msg(m, "success", "Account created. Check your inbox to confirm your email, then sign in below."); }
      } else await signIn(em, pw);
    });
  } catch (x) { msg(m, "error", x.message); }
});
onAuth((s) => { if (s) location.replace(NEXT); }); // signed in (now or already): straight to the dashboard
