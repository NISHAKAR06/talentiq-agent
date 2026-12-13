import React, { useEffect, useState } from "react";
import { Eye, EyeOff, KeyRound, Trash2, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { useWorkspace } from "@/context/WorkspaceContext";

export function ApiKeysModal() {
  const {
    apiCredentials,
    apiKeysModalOpen,
    setApiKeysModalOpen,
    saveBrowserKeys,
    clearBrowserKeys,
    dismissKeysPrompt,
    health,
  } = useWorkspace();

  const [geminiKey, setGeminiKey] = useState("");
  const [adzunaId, setAdzunaId] = useState("");
  const [adzunaKey, setAdzunaKey] = useState("");
  const [showKeys, setShowKeys] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (apiKeysModalOpen) {
      setGeminiKey(apiCredentials.gemini_api_key || "");
      setAdzunaId(apiCredentials.adzuna_app_id || "");
      setAdzunaKey(apiCredentials.adzuna_app_key || "");
      setShowKeys(false);
      setFormError(null);
    }
  }, [apiKeysModalOpen, apiCredentials]);

  if (!apiKeysModalOpen) return null;

  const handleClose = () => {
    dismissKeysPrompt();
    setApiKeysModalOpen(false);
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const cleanGemini = geminiKey.trim();
    const cleanId = adzunaId.trim();
    const cleanKey = adzunaKey.trim();

    if (!cleanGemini || !cleanId || !cleanKey) {
      setFormError("Please enter your Gemini API Key, Adzuna App ID, and Adzuna App Key.");
      return;
    }

    saveBrowserKeys({
      gemini_api_key: cleanGemini,
      adzuna_app_id: cleanId,
      adzuna_app_key: cleanKey,
    });
    setApiKeysModalOpen(false);
  };

  const handleClear = () => {
    clearBrowserKeys();
    setGeminiKey("");
    setAdzunaId("");
    setAdzunaKey("");
    setFormError(null);
  };

  const inputType = showKeys ? "text" : "password";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="api-keys-modal-title"
    >
      <div className="w-full max-w-md rounded-lg border border-line bg-white shadow-xl">
        <div className="flex items-center justify-between px-5 pt-5">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-ink" />
            <h2 id="api-keys-modal-title" className="text-[15px] font-semibold text-ink">
              Configure API Keys
            </h2>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="rounded-md p-1 text-ink-muted hover:bg-subtle hover:text-ink"
            aria-label="Close API Keys dialog"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-4 p-5 pt-3">
          <p className="text-[12.5px] leading-relaxed text-ink-secondary">
            Enter your Gemini and Adzuna credentials to run live market intelligence. Keys are stored only in your
            browser and sent per-run via HTTPS headers — never saved to the database.
          </p>

          {health?.server_keys_configured && (
            <div className="rounded-md border border-line bg-subtle px-3 py-2 text-[11.5px] text-ink">
              Server defaults are active on this deployment. Add your own keys here or skip to use server keys.
            </div>
          )}

          {formError && (
            <div className="rounded-md border border-zinc-900 bg-zinc-100 px-3 py-2 text-xs font-medium text-ink">
              {formError}
            </div>
          )}

          <div className="space-y-3">
            <div>
              <label htmlFor="byok-gemini-key" className="mb-1 block text-xs font-medium text-ink">
                Gemini API Key
              </label>
              <Input
                id="byok-gemini-key"
                name="gemini_api_key"
                type={inputType}
                autoComplete="off"
                value={geminiKey}
                onChange={(e) => setGeminiKey(e.target.value)}
                placeholder="AIza..."
              />
            </div>

            <div>
              <label htmlFor="byok-adzuna-id" className="mb-1 block text-xs font-medium text-ink">
                Adzuna App ID
              </label>
              <Input
                id="byok-adzuna-id"
                name="adzuna_app_id"
                type="text"
                autoComplete="off"
                value={adzunaId}
                onChange={(e) => setAdzunaId(e.target.value)}
                placeholder="e.g. a1b2c3d4"
              />
            </div>

            <div>
              <label htmlFor="byok-adzuna-key" className="mb-1 block text-xs font-medium text-ink">
                Adzuna App Key
              </label>
              <Input
                id="byok-adzuna-key"
                name="adzuna_app_key"
                type={inputType}
                autoComplete="off"
                value={adzunaKey}
                onChange={(e) => setAdzunaKey(e.target.value)}
                placeholder="Adzuna application key"
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-0.5 text-xs">
            <button
              type="button"
              onClick={() => setShowKeys((v) => !v)}
              className="inline-flex items-center gap-1.5 font-medium text-ink-secondary hover:text-ink"
            >
              {showKeys ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              {showKeys ? "Hide keys" : "Show keys"}
            </button>

            <button
              type="button"
              onClick={handleClear}
              className="inline-flex items-center gap-1.5 font-medium text-ink-muted hover:text-ink"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Clear saved keys
            </button>
          </div>

          <div className="space-y-2 pt-1">
            <button
              type="submit"
              className="flex h-10 w-full items-center justify-center rounded-md bg-ink px-4 text-[13.5px] font-medium text-white transition-colors hover:bg-zinc-800"
            >
              Save &amp; Continue
            </button>
            {health?.server_keys_configured && (
              <button
                type="button"
                onClick={handleClose}
                className="flex h-8 w-full items-center justify-center rounded-md text-xs font-medium text-ink-muted hover:bg-subtle hover:text-ink"
              >
                Skip for now and use server defaults
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}

