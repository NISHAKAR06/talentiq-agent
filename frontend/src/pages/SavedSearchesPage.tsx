import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookmarkPlus, Play, RotateCcw, Trash2 } from "lucide-react";
import { Badge, OutlookBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatDateShort, formatMoney } from "@/lib/utils";
import type { WorkMode } from "@/types/api";

interface SavedPreset {
  id: string;
  label: string;
  request: string;
  currency: string;
  work_mode: string;
}

export function SavedSearchesPage() {
  const navigate = useNavigate();
  const { userId, runs, activeRun, loadRunThread, startNewRun, isRunning } = useWorkspace();
  const storageKey = `talentiq_saved_filters_${userId}`;

  const [presets, setPresets] = useState<SavedPreset[]>([]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      setPresets(raw ? (JSON.parse(raw) as SavedPreset[]) : []);
    } catch {
      setPresets([]);
    }
  }, [storageKey]);
  const [label, setLabel] = useState("");
  const [request, setRequest] = useState("");
  const [currency, setCurrency] = useState("");
  const [workMode, setWorkMode] = useState("");

  const persistPresets = (next: SavedPreset[]) => {
    setPresets(next);
    localStorage.setItem(storageKey, JSON.stringify(next));
  };

  const handleAddPreset = (e: React.FormEvent) => {
    e.preventDefault();
    if (!request.trim()) return;
    const item: SavedPreset = {
      id: `${Date.now()}`,
      label: label.trim() || request.trim(),
      request: request.trim(),
      currency: currency.trim().toUpperCase(),
      work_mode: workMode,
    };
    persistPresets([item, ...presets]);
    setLabel("");
    setRequest("");
    setCurrency("");
    setWorkMode("");
  };

  return (
    <div className="space-y-5">
      {/* Saved Filter Presets */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Saved Filter Presets</CardTitle>
            <CardDescription>
              Store recurring hiring templates and run them with one click against live Adzuna &amp; Gemini
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleAddPreset} className="grid gap-3 md:grid-cols-12">
            <div className="md:col-span-3">
              <Input
                id="preset-label"
                name="preset_label"
                aria-label="Preset name"
                placeholder="Preset name (e.g. BLR Data)"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
              />
            </div>
            <div className="md:col-span-3">
              <Input
                id="preset-request"
                name="preset_request"
                aria-label="Hiring query"
                required
                placeholder="Hiring query (e.g. Data Analyst, Bangalore)"
                value={request}
                onChange={(e) => setRequest(e.target.value)}
              />
            </div>
            <div className="md:col-span-2">
              <Input
                id="preset-currency"
                name="preset_currency"
                aria-label="Preferred currency"
                maxLength={3}
                placeholder="Currency (INR)"
                value={currency}
                onChange={(e) => setCurrency(e.target.value.toUpperCase())}
              />
            </div>
            <div className="md:col-span-2">
              <Select
                id="preset-work-mode"
                name="preset_work_mode"
                aria-label="Work mode preference"
                value={workMode}
                onChange={(e) => setWorkMode(e.target.value)}
              >
                <option value="">Any mode</option>
                <option value="onsite">On-site</option>
                <option value="hybrid">Hybrid</option>
                <option value="remote">Remote</option>
              </Select>
            </div>
            <div className="md:col-span-2">
              <Button type="submit" className="w-full" aria-label="Save filter preset">
                <BookmarkPlus className="h-4 w-4 shrink-0" />
                <span>Save Preset</span>
              </Button>
            </div>
          </form>

          {presets.length === 0 ? (
            <p className="text-xs text-ink-muted">No saved presets for @{userId} yet.</p>
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {presets.map((p) => (
                <div
                  key={p.id}
                  className="flex items-center justify-between gap-2 rounded-md border border-line bg-subtle/40 px-3 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="truncate text-[13px] font-medium text-ink">{p.label}</div>
                    <div className="truncate text-xs text-ink-muted">
                      {p.request} {p.currency ? `· ${p.currency}` : ""} {p.work_mode ? `· ${p.work_mode}` : ""}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={isRunning}
                      onClick={async () => {
                        const res = await startNewRun({
                          request: p.request,
                          currency: p.currency,
                          work_mode: (p.work_mode as WorkMode) || null,
                          require_plan_approval: false,
                        });
                        if (res?.status === "completed") navigate("/report");
                      }}
                    >
                      <Play className="h-3 w-3" />
                      Run
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label="Delete preset"
                      onClick={() => persistPresets(presets.filter((item) => item.id !== p.id))}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-ink-muted" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Persisted Run History */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Executed Search History ({runs.length})</CardTitle>
            <CardDescription>
              Revisit any completed market brief or resume an interrupted LangGraph thread
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {runs.length === 0 ? (
            <div className="p-8 text-center text-[13px] text-ink-muted">
              No executed market scans recorded yet for @{userId}.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-line bg-subtle text-[11.5px] font-semibold uppercase tracking-wide text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Role / Query</th>
                    <th className="px-4 py-2.5">Location</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Outlook</th>
                    <th className="px-4 py-2.5 text-right">Relevant</th>
                    <th className="px-4 py-2.5 text-right">Median Pay</th>
                    <th className="px-4 py-2.5">Updated</th>
                    <th className="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {runs.map((run) => (
                    <tr
                      key={run.thread_id}
                      className={
                        run.thread_id === activeRun?.thread_id ? "bg-accent-soft/40" : "hover:bg-subtle/50"
                      }
                    >
                      <td className="px-4 py-3">
                        <div className="font-medium text-ink">{run.role || run.raw_request}</div>
                        <div className="font-mono text-[11px] text-ink-muted">{run.thread_id}</div>
                      </td>
                      <td className="px-4 py-3 text-ink-secondary">{run.location || "—"}</td>
                      <td className="px-4 py-3">
                        <Badge tone={run.status === "completed" ? "emerald" : "indigo"}>{run.status}</Badge>
                      </td>
                      <td className="px-4 py-3">
                        {run.hiring_outlook ? <OutlookBadge label={run.hiring_outlook} /> : "—"}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-secondary">
                        {run.relevant_postings_count}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {run.median_pay ? formatMoney(run.median_pay, run.currency || "USD") : "—"}
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-muted">{formatDateShort(run.updated_at)}</td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={isRunning}
                            onClick={async () => {
                              const loaded = await loadRunThread(run.thread_id);
                              if (loaded?.status === "completed") navigate("/report");
                            }}
                          >
                            {run.status === "interrupted" ? "Resume" : "Open"}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={isRunning}
                            title="Re-run this query live"
                            onClick={async () => {
                              await startNewRun({
                                request: run.raw_request || `${run.role}, ${run.location}`,
                                currency: run.currency || "",
                                require_plan_approval: false,
                              });
                            }}
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

