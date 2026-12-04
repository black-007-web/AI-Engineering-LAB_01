/* Single sign-in / create-account page for the whole site. */
import { isConfigured, onAuth, signIn, signUp } from "./auth.js";
import { $, $$, msg, busy } from "./api.js";

const Q = new URLSearchParams(location.search);
const NEXT = ((n) => (/^(dashboard|k7x)\.html(#[\w\/-]*)?$/.test(n || "") ? n : "dashboard.html"))(Q.get("next")); // same-site pages only
let mode = "signin";
const nameField = $("#auth-name-field"), nameInput = $("#auth-name");
const accountTypeField = $("#auth-account-type-field");
const companyField = $("#auth-company-field"), companyInput = $("#auth-company");
const accountTypeInputs = $$('input[name="account_type"]');
if (!isConfigured) $("#cfg-banner").hidden = false;
function syncAccountType() {
  const selected = accountTypeInputs.find((input) => input.checked)?.value || "personal";
  const needsCompany = mode === "signup" && selected === "organization";
  accountTypeField.hidden = mode !== "signup";
  companyField.hidden = !needsCompany;
  companyInput.required = needsCompany;
  if (!needsCompany) companyInput.value = "";
  $$("[data-account-choice]").forEach((choice) => {
    choice.dataset.selected = String(choice.dataset.accountChoice === selected);
  });
}
function setMode(m) {
  mode = m;
  $("#auth-title").textContent = m === "signup" ? "Create your account" : "Welcome back";
  $("#auth-submit").textContent = m === "signup" ? "Create account" : "Sign in";
  $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.mode === m)));
  $("#auth-pass").autocomplete = m === "signup" ? "new-password" : "current-password";
  nameField.hidden = m !== "signup";
  nameInput.required = m === "signup";
  syncAccountType();
  msg($("#auth-msg"), "", "");
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
accountTypeInputs.forEach((input) => input.addEventListener("change", syncAccountType));
setMode(Q.get("auth") === "signup" ? "signup" : "signin");
$("#auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const m = $("#auth-msg");
  if (!isConfigured) return msg(m, "error", "Add your Supabase project URL and publishable key to js/config.js first.");
  const f = new FormData(e.target), em = f.get("email").trim(), pw = f.get("password");
  const fullName = String(f.get("full_name") || "").trim();
  const accountType = String(f.get("account_type") || "personal");
  const companyName = String(f.get("company_name") || "").trim();
  try {
    await busy($("#auth-submit"), async () => {
      if (mode === "signup") {
        const { data } = await signUp(em, pw, fullName, accountType, companyName);
        if (!data.session) { setMode("signin"); msg(m, "success", "Account created. Check your inbox to confirm your email, then sign in below."); }
      } else await signIn(em, pw);
    });
  } catch (x) { msg(m, "error", x.message); }
});
onAuth((s) => { if (s) location.replace(NEXT); }); // signed in (now or already): straight to the dashboard
