
import {
  SUPABASE_URL,
  SUPABASE_PUBLISHABLE_KEY,
} from "./config.js";

import {
  createClient,
} from "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.45.4/+esm";

/* =========================================================
   1. CONFIGURATION VALIDATION
========================================================= */

function validateConfiguration() {
  try {
    const url = new URL(SUPABASE_URL);

    return (
      url.protocol === "https:" &&
      Boolean(url.hostname) &&
      typeof SUPABASE_PUBLISHABLE_KEY === "string" &&
      SUPABASE_PUBLISHABLE_KEY.trim().length > 0 &&
      !SUPABASE_PUBLISHABLE_KEY.startsWith("YOUR_")
    );
  } catch {
    return false;
  }
}

export const isConfigured = validateConfiguration();

/* =========================================================
   2. SINGLE SUPABASE CLIENT
========================================================= */

// One shared client for this frontend module.
// Supabase manages session persistence and token refresh.

export const supabase = isConfigured
  ? createClient(
      SUPABASE_URL,
      SUPABASE_PUBLISHABLE_KEY,
      {
        auth: {
          persistSession: true,
          autoRefreshToken: true,
          detectSessionInUrl: true,
        },
      }
    )
  : null;

/* =========================================================
   3. AUTHENTICATION GUARD
========================================================= */

function requireSupabase() {
  if (!supabase) {
    throw new Error(
      "Supabase authentication is not configured. Check your environment configuration."
    );
  }

  return supabase;
}

/* =========================================================
   4. COMMON ERROR HANDLING
========================================================= */

function check(result) {
  if (result.error) {
    throw result.error;
  }

  return result;
}

/* =========================================================
   5. SIGN UP
========================================================= */

export async function signUp(
  email,
  password,
  fullName,
  accountType = "personal",
  companyName = "",
) {
  const client = requireSupabase();
  const name = String(fullName || "").trim();
  const type = String(accountType || "");
  const organization = String(companyName || "").trim();

  if (!name || name.length > 100) {
    throw new Error("Enter a name between 1 and 100 characters.");
  }
  if (type !== "personal" && type !== "organization") {
    throw new Error("Choose Personal or Company / organization.");
  }
  if (type === "organization" && (!organization || organization.length > 150)) {
    throw new Error("Enter a company or organization name (up to 150 characters).");
  }

  const userMetadata = {
    full_name: name,
    account_type: type,
  };
  if (type === "organization") userMetadata.company_name = organization;

  const result = await client.auth.signUp({
    email,
    password,
    options: {
      data: userMetadata,
    },
  });

  return check(result);
}

/* =========================================================
   6. SIGN IN
========================================================= */

export async function signIn(email, password) {
  const client = requireSupabase();

  const result = await client.auth.signInWithPassword({
    email,
    password,
  });

  return check(result);
}

/* =========================================================
   7. SIGN OUT
========================================================= */

export async function signOut() {
  const client = requireSupabase();

  const result = await client.auth.signOut();

  return check(result);
}

/* =========================================================
   8. ACCESS TOKEN RETRIEVAL
========================================================= */

// Retrieves the current session's access token.
// Supabase remains responsible for token refresh.

export async function getToken() {
  const client = requireSupabase();

  const { data, error } = await client.auth.getSession();

  if (error) {
    throw error;
  }

  return data.session?.access_token ?? null;
}

/* =========================================================
   9. AUTH STATE LISTENER
========================================================= */

// Supabase automatically supplies INITIAL_SESSION.
// No additional getSession() call is necessary here.
//
// Returns an unsubscribe function for cleanup.

export function onAuth(callback) {
  const client = requireSupabase();

  if (typeof callback !== "function") {
    throw new TypeError(
      "onAuth requires a valid callback function."
    );
  }

  const {
    data: { subscription },
  } = client.auth.onAuthStateChange((event, session) => {

    // Defer application callbacks until Supabase's
    // synchronous authentication event processing completes.
    queueMicrotask(() => {
      try {
        callback(session, event);
      } catch (error) {
        console.error(
          "[Auth] Authentication callback failed:",
          error
        );
      }
    });

  });

  return () => {
    subscription.unsubscribe();
  };
}

