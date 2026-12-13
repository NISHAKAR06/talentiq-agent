import React, { useEffect, useState } from "react";
import { SlidersHorizontal, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useWorkspace } from "@/context/WorkspaceContext";
import type { WorkMode } from "@/types/api";

const PRESETS = [
  "Data Analyst, Bangalore",
  "Engineer, Texas",
  "Senior Python Backend Engineer, Austin TX",
  "Product Manager, London",
];

export function NewRunModal() {
  const { newScanOpen, setNewScanOpen, startNewRun, isRunning, preferences } = useWorkspace();
  const [request, setRequest] = useState("");
  const [seniority, setSeniority] = useState("");
  const [workMode, setWorkMode] = useState<string>("");
  const [currency, setCurrency] = useState("");
  const [requirePlanApproval, setRequirePlanApproval] = useState(true);

  useEffect(() => {
    if (newScanOpen) {
      setCurrency(preferences.preferred_currency || "");
      setWorkMode(preferences.default_work_mode || "");
      setRequirePlanApproval(preferences.default_require_plan_approval ?? true);
    }
  }, [newScanOpen, preferences]);

  if (!newScanOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (request.trim().length < 2) return;
    await startNewRun({
      request: request.trim(),
      seniority: seniority || null,
      work_mode: (workMode as WorkMode) || null,
      currency: currency.trim().toUpperCase(),
      require_plan_approval: requirePlanApproval,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="new-scan-title"
    >
      <div className="w-full max-w-xl rounded-lg border border-line bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-accent" />
            <h2 id="new-scan-title" className="text-[15px] font-semibold text-ink">
              New Market Intelligence Scan
            </h2>
          </div>
          <button
            type="button"
            onClick={() => setNewScanOpen(false)}
            className="rounded-md p-1 text-ink-muted hover:bg-subtle hover:text-ink"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          <div>
            <label htmlFor="modal-hiring-request" className="mb-1.5 block text-xs font-medium text-ink">
              Hiring Request (Role &amp; Location)
            </label>
            <Input
              id="modal-hiring-request"
              name="hiring_request"
              required
              minLength={2}
              value={request}
              onChange={(e) => setRequest(e.target.value)}
              placeholder="e.g. Senior Backend Engineer, Bangalore"
              autoFocus
            />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setRequest(preset)}
                  className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-[11px] font-medium text-ink-secondary hover:border-indigo-300 hover:bg-accent-soft hover:text-accent"
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="modal-seniority" className="mb-1 block text-xs font-medium text-ink">
                Seniority
              </label>
              <Select
                id="modal-seniority"
                name="seniority"
                value={seniority}
                onChange={(e) => setSeniority(e.target.value)}
              >
                <option value="">Any level</option>
                <option value="junior">Junior / Entry</option>
                <option value="mid">Mid-level</option>
                <option value="senior">Senior</option>
                <option value="lead">Lead / Staff</option>
              </Select>
            </div>
            <div>
              <label htmlFor="modal-work-mode" className="mb-1 block text-xs font-medium text-ink">
                Work Mode
              </label>
              <Select
                id="modal-work-mode"
                name="work_mode"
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
              <label htmlFor="modal-currency" className="mb-1 block text-xs font-medium text-ink">
                Target Currency
              </label>
              <Input
                id="modal-currency"
                name="currency"
                maxLength={3}
                value={currency}
                onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                placeholder="Auto (USD, INR...)"
              />
            </div>
          </div>

          <label
            htmlFor="modal-plan-approval"
            className="flex cursor-pointer items-center gap-2 rounded-md border border-line bg-subtle/60 px-3 py-2 text-xs text-ink-secondary"
          >
            <input
              id="modal-plan-approval"
              name="require_plan_approval"
              type="checkbox"
              checked={requirePlanApproval}
              onChange={(e) => setRequirePlanApproval(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-line-strong text-accent focus:ring-accent"
            />
            Pause to review &amp; edit SearchPlan before querying live Adzuna postings (HITL #2)
          </label>

          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" variant="secondary" onClick={() => setNewScanOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={isRunning || request.trim().length < 2}>
              {isRunning ? "Running..." : "Start Market Scan"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

