// Browser-safe configuration. Set window.K7X_API_BASE_URL to override the API host.
const localApiUrl = "http://127.0.0.1:8000";
const productionApiUrl = "https://ai-engineering-lab01-production.up.railway.app";
const runtimeApiUrl = globalThis.K7X_API_BASE_URL;
const isLocal = ["localhost", "127.0.0.1"].includes(
  globalThis.location?.hostname,
);
export const API_BASE_URL = (
  typeof runtimeApiUrl === "string" && runtimeApiUrl.trim()
    ? runtimeApiUrl.trim().replace(/\/$/, "")
    : isLocal
      ? localApiUrl
      : productionApiUrl
);
export const SUPABASE_URL = "https://yzptnceoeftdetzhatww.supabase.co";            // e.g. https://abcd1234.supabase.co
export const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_4zceOiEW4bIGn5dhCAESog_4Dbt4Cxu"; // publishable/anon key ONLY. Never a service-role key.

// Client-side hints only (the backend is the source of truth). Match them to your backend validation.
// Must match backend/app/services/file_validation.py. (.md is not accepted by the backend.)
export const ACCEPTED_EXTENSIONS = [".pdf", ".txt", ".docx", ".csv", ".xlsx", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"];
// Files that can be attached to a chat message for visual analysis or OCR.
export const CHAT_IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".pdf"];
export const MAX_UPLOAD_MB = 10;
