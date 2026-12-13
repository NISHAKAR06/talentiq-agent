import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import {
  clearApiCredentials,
  hasCompleteBrowserCredentials,
  isKeysPromptDismissed,
  loadApiCredentials,
  saveApiCredentials,
  setKeysPromptDismissed,
} from "@/lib/credentials";
import type {
  ApiCredentials,
  HealthResponse,
  RunHistoryItem,
  RunResponse,
  StartRunPayload,
  UserPreferences,
} from "@/types/api";

interface WorkspaceContextValue {
  userId: string;
  setUserId: (id: string) => void;
  activeRun: RunResponse | null;
  setActiveRun: React.Dispatch<React.SetStateAction<RunResponse | null>>;
  isRunning: boolean;
  runStatusText: string;
  runError: string | null;
  clearRunError: () => void;
  startNewRun: (payload: Omit<StartRunPayload, "user_id">) => Promise<RunResponse | null>;
  resumeActiveRun: (payload: unknown, threadIdOverride?: string) => Promise<RunResponse | null>;
  loadRunThread: (threadId: string) => Promise<RunResponse | null>;
  newScanOpen: boolean;
  setNewScanOpen: (open: boolean) => void;
  apiCredentials: ApiCredentials;
  hasConfiguredKeys: boolean;
  apiKeysModalOpen: boolean;
  setApiKeysModalOpen: (open: boolean) => void;
  saveBrowserKeys: (creds: ApiCredentials) => void;
  clearBrowserKeys: () => void;
  dismissKeysPrompt: () => void;
  preferences: UserPreferences;
  runs: RunHistoryItem[];
  runsLoading: boolean;
  health: HealthResponse | undefined;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [userId, setUserIdState] = useState<string>(() => localStorage.getItem("talentiq_user_id") || "default");
  const [activeRun, setActiveRun] = useState<RunResponse | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [runStatusText, setRunStatusText] = useState("");
  const [runError, setRunError] = useState<string | null>(null);
  const [newScanOpen, setNewScanOpen] = useState(false);
  const [autoLoaded, setAutoLoaded] = useState(false);
  const [apiCredentials, setApiCredentials] = useState<ApiCredentials>(() => loadApiCredentials());
  const [apiKeysModalOpen, setApiKeysModalOpen] = useState(false);
  const [initialPromptChecked, setInitialPromptChecked] = useState(false);

  const setUserId = useCallback((nextId: string) => {
    const clean = nextId.trim() || "default";
    localStorage.setItem("talentiq_user_id", clean);
    setUserIdState(clean);
    setActiveRun(null);
    setAutoLoaded(false);
    setRunError(null);
  }, []);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    staleTime: 60_000,
    retry: 1,
  });

  const prefsQuery = useQuery({
    queryKey: ["preferences", userId],
    queryFn: () => api.getPreferences(userId),
    staleTime: 30_000,
  });

  const runsQuery = useQuery({
    queryKey: ["runs", userId],
    queryFn: () => api.listRuns(userId, 40),
    staleTime: 10_000,
  });

  // Automatically ask new visitors for their API keys once health status is fetched
  useEffect(() => {
    if (initialPromptChecked || !healthQuery.data) return;
    setInitialPromptChecked(true);
    if (!hasCompleteBrowserCredentials(apiCredentials) && !isKeysPromptDismissed()) {
      setApiKeysModalOpen(true);
    }
  }, [healthQuery.data, initialPromptChecked, apiCredentials]);

  const saveBrowserKeys = useCallback((creds: ApiCredentials) => {
    const saved = saveApiCredentials(creds);
    setApiCredentials(saved);
    setRunError(null);
  }, []);

  const clearBrowserKeys = useCallback(() => {
    const empty = clearApiCredentials();
    setApiCredentials(empty);
  }, []);

  const dismissKeysPrompt = useCallback(() => {
    setKeysPromptDismissed(true);
  }, []);

  const hasConfiguredKeys =
    hasCompleteBrowserCredentials(apiCredentials) || Boolean(healthQuery.data?.server_keys_configured);

  // Restore latest persisted run automatically so Dashboard/Intelligence/Salary show real state on reload
  useEffect(() => {
    if (autoLoaded || activeRun || !runsQuery.data?.runs?.length) return;
    setAutoLoaded(true);
    const latest = runsQuery.data.runs[0];
    if (latest?.thread_id) {
      api
        .getRun(latest.thread_id)
        .then((res) => setActiveRun(res))
        .catch(() => {
          // Safe ignore if SQLite thread checkpoint no longer exists
        });
    }
  }, [runsQuery.data, activeRun, autoLoaded]);

  const startNewRun = useCallback(
    async (payload: Omit<StartRunPayload, "user_id">) => {
      setIsRunning(true);
      setRunError(null);
      setRunStatusText("Assessing request & running LangGraph workflow…");
      try {
        const res = await api.startRun({ ...payload, user_id: userId });
        setActiveRun(res);
        setNewScanOpen(false);
        await queryClient.invalidateQueries({ queryKey: ["runs", userId] });
        await queryClient.invalidateQueries({ queryKey: ["preferences", userId] });
        return res;
      } catch (err) {
        const message = err instanceof Error ? err.message : "Failed to start market scan.";
        setRunError(message);
        if (message.includes("GEMINI_API_KEY") || message.includes("ADZUNA_APP")) {
          setApiKeysModalOpen(true);
        }
        return null;
      } finally {
        setIsRunning(false);
        setRunStatusText("");
      }
    },
    [userId, queryClient]
  );

  const resumeActiveRun = useCallback(
    async (payload: unknown, threadIdOverride?: string) => {
      const targetThread = threadIdOverride || activeRun?.thread_id;
      if (!targetThread) return null;
      setIsRunning(true);
      setRunError(null);
      setRunStatusText("Resuming LangGraph execution across Adzuna & Gemini…");
      try {
        const res = await api.resumeRun(targetThread, payload);
        setActiveRun(res);
        await queryClient.invalidateQueries({ queryKey: ["runs", userId] });
        await queryClient.invalidateQueries({ queryKey: ["preferences", userId] });
        return res;
      } catch (err) {
        const message = err instanceof Error ? err.message : "Failed to resume run.";
        setRunError(message);
        return null;
      } finally {
        setIsRunning(false);
        setRunStatusText("");
      }
    },
    [activeRun, userId, queryClient]
  );

  const loadRunThread = useCallback(async (threadId: string) => {
    setIsRunning(true);
    setRunError(null);
    setRunStatusText("Loading persisted LangGraph checkpoint…");
    try {
      const res = await api.getRun(threadId);
      setActiveRun(res);
      return res;
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not load run thread.";
      setRunError(message);
      return null;
    } finally {
      setIsRunning(false);
      setRunStatusText("");
    }
  }, []);

  return (
    <WorkspaceContext.Provider
      value={{
        userId,
        setUserId,
        activeRun,
        setActiveRun,
        isRunning,
        runStatusText,
        runError,
        clearRunError: () => setRunError(null),
        startNewRun,
        resumeActiveRun,
        loadRunThread,
        newScanOpen,
        setNewScanOpen,
        apiCredentials,
        hasConfiguredKeys,
        apiKeysModalOpen,
        setApiKeysModalOpen,
        saveBrowserKeys,
        clearBrowserKeys,
        dismissKeysPrompt,
        preferences: prefsQuery.data?.preferences || {},
        runs: runsQuery.data?.runs || [],
        runsLoading: runsQuery.isLoading,
        health: healthQuery.data,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider.");
  return ctx;
}

