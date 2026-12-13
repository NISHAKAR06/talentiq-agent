import React, { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { ErrorBanner, SuccessBanner } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { api } from "@/lib/api";
import type { WorkMode } from "@/types/api";

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { userId, setUserId, preferences, health } = useWorkspace();

  const [profileInput, setProfileInput] = useState(userId);
  const [country, setCountry] = useState(preferences.default_country_code || "us");
  const [currency, setCurrency] = useState(preferences.preferred_currency || "USD");
  const [workMode, setWorkMode] = useState<string>(preferences.default_work_mode || "");
  const [targetPostings, setTargetPostings] = useState(String(preferences.default_target_postings || 60));
  const [requirePlanApproval, setRequirePlanApproval] = useState(
    preferences.default_require_plan_approval ?? true
  );
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);

  useEffect(() => {
    setProfileInput(userId);
    setCountry(preferences.default_country_code || "us");
    setCurrency(preferences.preferred_currency || "USD");
    setWorkMode(preferences.default_work_mode || "");
    setTargetPostings(String(preferences.default_target_postings || 60));
    setRequirePlanApproval(preferences.default_require_plan_approval ?? true);
  }, [userId, preferences]);

  const saveMutation = useMutation({
    mutationFn: () =>
      api.updatePreferences(profileInput.trim() || "default", {
        preferred_currency: currency.trim().toUpperCase() || "USD",
        default_country_code: country.trim().toLowerCase() || "us",
        default_work_mode: (workMode as WorkMode) || null,
        default_require_plan_approval: requirePlanApproval,
        default_target_postings: Math.max(15, Math.min(250, Number(targetPostings) || 60)),
      }),
    onSuccess: (res) => {
      setUserId(res.user_id);
      queryClient.invalidateQueries({ queryKey: ["preferences", res.user_id] });
      queryClient.invalidateQueries({ queryKey: ["runs", res.user_id] });
      setErrorNotice(null);
      setSavedNotice(`Preferences saved to LangGraph Store for @${res.user_id}.`);
    },
    onError: (err) => {
      setSavedNotice(null);
      setErrorNotice(err instanceof Error ? err.message : "Failed to save preferences.");
    },
  });

  const countries = health?.supported_countries || ["us", "in", "gb", "ca", "au", "de", "sg"];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    saveMutation.mutate();
  };

  return (
    <div className="max-w-3xl space-y-5">
      {savedNotice && <SuccessBanner message={savedNotice} />}
      {errorNotice && <ErrorBanner message={errorNotice} onDismiss={() => setErrorNotice(null)} />}

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Workspace Profile &amp; Search Preferences</CardTitle>
            <CardDescription>
              Persisted in LangGraph PersistentPreferencesStore across runs and restarts
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="settings-user-id" className="mb-1 block text-xs font-medium text-ink">
                  User / Workspace ID
                </label>
                <Input
                  id="settings-user-id"
                  name="user_id"
                  value={profileInput}
                  onChange={(e) => setProfileInput(e.target.value)}
                  pattern="[a-zA-Z0-9._\-]{1,64}"
                  required
                />
                <p className="mt-1 text-[11px] text-ink-muted">
                  Controls which LangGraph Store preference namespace is loaded.
                </p>
              </div>

              <div>
                <label htmlFor="settings-country" className="mb-1 block text-xs font-medium text-ink">
                  Default Target Country
                </label>
                <Select
                  id="settings-country"
                  name="default_country_code"
                  value={country}
                  onChange={(e) => {
                    const nextCountry = e.target.value;
                    setCountry(nextCountry);
                    const mapped = health?.country_currency?.[nextCountry];
                    if (mapped) setCurrency(mapped);
                  }}
                >
                  {countries.map((cc) => (
                    <option key={cc} value={cc}>
                      {cc.toUpperCase()} ({health?.country_currency?.[cc] || "USD"})
                    </option>
                  ))}
                </Select>
              </div>

              <div>
                <label htmlFor="settings-currency" className="mb-1 block text-xs font-medium text-ink">
                  Preferred Output Currency
                </label>
                <Input
                  id="settings-currency"
                  name="preferred_currency"
                  maxLength={3}
                  required
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                  placeholder="USD, INR, GBP, EUR..."
                />
              </div>

              <div>
                <label htmlFor="settings-work-mode" className="mb-1 block text-xs font-medium text-ink">
                  Default Work Arrangement
                </label>
                <Select
                  id="settings-work-mode"
                  name="default_work_mode"
                  value={workMode}
                  onChange={(e) => setWorkMode(e.target.value)}
                >
                  <option value="">Any arrangement</option>
                  <option value="onsite">On-site</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="remote">Remote</option>
                </Select>
              </div>

              <div>
                <label htmlFor="settings-target-postings" className="mb-1 block text-xs font-medium text-ink">
                  Default Target Postings
                </label>
                <Input
                  id="settings-target-postings"
                  name="default_target_postings"
                  type="number"
                  min={15}
                  max={250}
                  value={targetPostings}
                  onChange={(e) => setTargetPostings(e.target.value)}
                />
              </div>
            </div>

            <label
              htmlFor="settings-plan-approval"
              className="flex cursor-pointer items-center gap-2 rounded-md border border-line bg-subtle/60 px-3 py-2.5 text-xs text-ink-secondary"
            >
              <input
                id="settings-plan-approval"
                name="default_require_plan_approval"
                type="checkbox"
                checked={requirePlanApproval}
                onChange={(e) => setRequirePlanApproval(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-line-strong text-accent focus:ring-accent"
              />
              Enable optional pre-fetch Search Plan approval pause (HITL #2) by default
            </label>

            <div className="flex items-center gap-2 pt-1">
              <Button type="submit" disabled={saveMutation.isPending}>
                <Save className="h-3.5 w-3.5" />
                {saveMutation.isPending ? "Saving..." : "Save Preferences"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

