// Browser-safe configuration. Set window.K7X_API_BASE_URL in a hosting script or before modules load.
const runtimeApiUrl = globalThis.K7X_API_BASE_URL;
const localApiUrl = "http://127.0.0.1:8000";
export const API_BASE_URL = (
  typeof runtimeApiUrl === "string" && runtimeApiUrl.trim()
    ? runtimeApiUrl.trim().replace(/\/$/, "")
    : (
      ["localhost", "127.0.0.1"].includes(globalThis.location?.hostname)
        ? localApiUrl
        : ""
      )
);
export const SUPABASE_URL = "https://yzptnceoeftdetzhatww.supabase.co";            // e.g. https://abcd1234.supabase.co
export const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_4zceOiEW4bIGn5dhCAESog_4Dbt4Cxu"; // publishable/anon key ONLY. Never a service-role key.

// Client-side hints only (the backend is the source of truth). Match them to your backend validation.
export const ACCEPTED_EXTENSIONS = [".pdf", ".txt", ".md", ".docx"];
export const MAX_UPLOAD_MB = 10;
