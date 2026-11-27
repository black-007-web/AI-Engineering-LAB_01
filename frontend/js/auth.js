import { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } from "./config.js";
import { createClient } from "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.45.4/+esm";

export const isConfigured = SUPABASE_URL.startsWith("https://") && !SUPABASE_PUBLISHABLE_KEY.startsWith("YOUR_");
// Supabase Auth owns session storage and token refresh; nothing else is stored here.
export const supabase = isConfigured ? createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY) : null;

const check = (r) => { if (r.error) throw r.error; return r; };
export const signIn = (email, password) => supabase.auth.signInWithPassword({ email, password }).then(check);
export const signUp = (email, password) => supabase.auth.signUp({ email, password }).then(check);
export const signOut = () => supabase.auth.signOut().then(check);
export async function getToken() {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession(); // refreshes an expired token
  return data.session?.access_token ?? null;
}
export function onAuth(cb) {
  if (!supabase) return;
  let uid;
  const fire = (s) => { if (s?.user.id === uid) return; uid = s?.user.id; cb(s); };
  supabase.auth.getSession().then(({ data }) => fire(data.session));
  supabase.auth.onAuthStateChange((_e, s) => fire(s));
}
