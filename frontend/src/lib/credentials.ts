import type { ApiCredentials } from "@/types/api";

const STORAGE_KEY = "talentiq_api_keys";
const DISMISSED_KEY = "talentiq_api_keys_dismissed";
const WORKSPACE_USER_KEY = "talentiq_user_id";

export function getOrCreateWorkspaceUserId(): string {
  try {
    const existing = (localStorage.getItem(WORKSPACE_USER_KEY) || "").trim();
    if (existing && /^[a-zA-Z0-9._-]{1,64}$/.test(existing)) {
      return existing;
    }
    const suffix =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID().slice(0, 8)
        : Math.random().toString(36).slice(2, 10);
    const created = `usr-${suffix}`;
    localStorage.setItem(WORKSPACE_USER_KEY, created);
    return created;
  } catch {
    return "default";
  }
}

export const EMPTY_CREDENTIALS: ApiCredentials = {
  gemini_api_key: "",
  adzuna_app_id: "",
  adzuna_app_key: "",
};

export function loadApiCredentials(): ApiCredentials {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...EMPTY_CREDENTIALS };
    const parsed = JSON.parse(raw) as Partial<ApiCredentials>;
    return {
      gemini_api_key: String(parsed.gemini_api_key || "").trim(),
      adzuna_app_id: String(parsed.adzuna_app_id || "").trim(),
      adzuna_app_key: String(parsed.adzuna_app_key || "").trim(),
    };
  } catch {
    return { ...EMPTY_CREDENTIALS };
  }
}

export function saveApiCredentials(creds: ApiCredentials): ApiCredentials {
  const normalized: ApiCredentials = {
    gemini_api_key: creds.gemini_api_key.trim(),
    adzuna_app_id: creds.adzuna_app_id.trim(),
    adzuna_app_key: creds.adzuna_app_key.trim(),
  };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(normalized));
  localStorage.removeItem(DISMISSED_KEY);
  return normalized;
}

export function clearApiCredentials(): ApiCredentials {
  localStorage.removeItem(STORAGE_KEY);
  return { ...EMPTY_CREDENTIALS };
}

export function hasCompleteBrowserCredentials(creds: ApiCredentials = loadApiCredentials()): boolean {
  return Boolean(creds.gemini_api_key && creds.adzuna_app_id && creds.adzuna_app_key);
}

export function isKeysPromptDismissed(): boolean {
  return localStorage.getItem(DISMISSED_KEY) === "1";
}

export function setKeysPromptDismissed(dismissed: boolean): void {
  if (dismissed) {
    localStorage.setItem(DISMISSED_KEY, "1");
  } else {
    localStorage.removeItem(DISMISSED_KEY);
  }
}

export function getCredentialHeaders(): Record<string, string> {
  const creds = loadApiCredentials();
  const headers: Record<string, string> = {};
  if (creds.gemini_api_key) headers["X-Gemini-Api-Key"] = creds.gemini_api_key;
  if (creds.adzuna_app_id) headers["X-Adzuna-App-Id"] = creds.adzuna_app_id;
  if (creds.adzuna_app_key) headers["X-Adzuna-App-Key"] = creds.adzuna_app_key;
  return headers;
}

