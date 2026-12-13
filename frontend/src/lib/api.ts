import { getCredentialHeaders } from "@/lib/credentials";
import type {
  DirectJobSearchResponse,
  HealthResponse,
  JobPosting,
  RunHistoryItem,
  RunResponse,
  StartRunPayload,
  UserPreferences,
} from "@/types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...getCredentialHeaders(),
      ...(init?.headers || {}),
    },
  });
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  let payload: Record<string, unknown> = {};
  if (contentType.includes("application/json")) {
    try {
      payload = (await res.json()) as Record<string, unknown>;
    } catch {
      // Malformed JSON response body
    }
  } else if (res.ok) {
    throw new Error(
      "Backend API returned HTML instead of JSON. Set VITE_API_BASE_URL to your deployed FastAPI URL."
    );
  }
  if (!res.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return payload as T;
}

export const api = {
  getHealth: () => apiRequest<HealthResponse>("/api/health"),

  listRuns: (userId?: string, limit: number = 30) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (userId) params.set("user_id", userId);
    return apiRequest<{ runs: RunHistoryItem[] }>(`/api/runs?${params.toString()}`);
  },

  startRun: (body: StartRunPayload) =>
    apiRequest<RunResponse>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getRun: (threadId: string) =>
    apiRequest<RunResponse>(`/api/runs/${encodeURIComponent(threadId)}`),

  resumeRun: (threadId: string, payload: unknown) =>
    apiRequest<RunResponse>(`/api/runs/${encodeURIComponent(threadId)}/resume`, {
      method: "POST",
      body: JSON.stringify({ payload }),
    }),

  getPreferences: (userId: string) =>
    apiRequest<{ user_id: string; preferences: UserPreferences }>(
      `/api/preferences/${encodeURIComponent(userId)}`
    ),

  updatePreferences: (userId: string, preferences: Required<Pick<UserPreferences, "preferred_currency" | "default_country_code" | "default_require_plan_approval" | "default_target_postings">> & { default_work_mode: UserPreferences["default_work_mode"] }) =>
    apiRequest<{ user_id: string; preferences: UserPreferences }>(
      `/api/preferences/${encodeURIComponent(userId)}`,
      {
        method: "PUT",
        body: JSON.stringify(preferences),
      }
    ),

  searchJobs: (params: {
    query: string;
    location?: string;
    country?: string;
    max_days_old?: number;
    page?: number;
    results_per_page?: number;
  }) => {
    const qs = new URLSearchParams({
      query: params.query,
      location: params.location || "",
      country: params.country || "us",
      max_days_old: String(params.max_days_old || 30),
      page: String(params.page || 1),
      results_per_page: String(params.results_per_page || 25),
    });
    return apiRequest<DirectJobSearchResponse>(`/api/jobs/search?${qs.toString()}`);
  },

  listSavedJobs: (userId: string) =>
    apiRequest<{ user_id: string; jobs: JobPosting[] }>(`/api/saved-jobs/${encodeURIComponent(userId)}`),

  saveJob: (userId: string, posting: JobPosting) =>
    apiRequest<{ status: string; posting_id: string }>(
      `/api/saved-jobs/${encodeURIComponent(userId)}`,
      {
        method: "POST",
        body: JSON.stringify({ posting }),
      }
    ),

  removeSavedJob: (userId: string, postingId: string) =>
    apiRequest<{ status: string; posting_id: string }>(
      `/api/saved-jobs/${encodeURIComponent(userId)}/${encodeURIComponent(postingId)}`,
      { method: "DELETE" }
    ),
};

