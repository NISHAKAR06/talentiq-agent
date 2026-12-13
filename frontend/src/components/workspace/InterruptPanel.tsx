import React, { useEffect, useState } from "react";
import { PauseCircle, Play, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { InterruptPayload } from "@/types/api";

export function InterruptPanel({
  threadId,
  interrupt,
  busy,
  onResume,
}: {
  threadId: string;
  interrupt: InterruptPayload;
  busy: boolean;
  onResume: (payload: unknown) => Promise<unknown>;
}) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [titles, setTitles] = useState("");
  const [location, setLocation] = useState("");
  const [daysOld, setDaysOld] = useState("30");
  const [targetPostings, setTargetPostings] = useState("60");

  useEffect(() => {
    if (interrupt.type === "clarification") {
      const init: Record<string, string> = {};
      interrupt.questions.forEach((q) => {
        init[q] = "";
      });
      setAnswers(init);
    } else if (interrupt.type === "plan_approval") {
      const plan = interrupt.search_plan;
      setTitles((plan.title_variants || []).join(", "));
      setLocation(plan.location || "");
      setDaysOld(String(plan.max_days_old ?? 30));
      setTargetPostings(String(plan.target_postings ?? 60));
    }
  }, [interrupt]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (interrupt.type === "clarification") {
      await onResume(answers);
      return;
    }
    await onResume({
      title_variants: titles
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      location: location.trim(),
      max_days_old: Math.max(7, Math.min(180, Number(daysOld) || 30)),
      target_postings: Math.max(15, Math.min(250, Number(targetPostings) || 60)),
    });
  };

  return (
    <Card className="border-indigo-200 border-l-4 border-l-accent bg-surface">
      <CardHeader>
        <div className="flex items-center gap-2.5">
          <PauseCircle className="h-5 w-5 text-accent" />
          <div>
            <CardTitle>
              {interrupt.type === "clarification"
                ? "Clarification Needed Before Searching"
                : "Review Search Plan Before Fetching"}
            </CardTitle>
            <CardDescription>
              {interrupt.type === "clarification"
                ? interrupt.message ||
                  `LangGraph paused thread ${threadId} so we target the right role and geography.`
                : interrupt.search_plan.rationale}
            </CardDescription>
          </div>
        </div>
        <Badge tone="indigo">HITL Checkpoint · {threadId}</Badge>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {interrupt.type === "clarification" ? (
            <div className="grid gap-3 md:grid-cols-2">
              {interrupt.questions.map((question, idx) => (
                <div key={question} className="space-y-1.5">
                  <label className="block text-xs font-medium text-ink">
                    {idx + 1}. {question}
                  </label>
                  <Input
                    required
                    value={answers[question] ?? ""}
                    onChange={(e) => setAnswers((prev) => ({ ...prev, [question]: e.target.value }))}
                    placeholder="Enter specific role, city, or preference..."
                  />
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-ink">
                  Job Title Variants (comma-separated)
                </label>
                <Input
                  required
                  value={titles}
                  onChange={(e) => setTitles(e.target.value)}
                  placeholder="e.g. Backend Engineer, Python Engineer"
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Location</label>
                  <Input
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    placeholder="City or blank for country-wide"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Lookback (days)</label>
                  <Input
                    type="number"
                    min={7}
                    max={180}
                    value={daysOld}
                    onChange={(e) => setDaysOld(e.target.value)}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-ink">Target Postings</label>
                  <Input
                    type="number"
                    min={15}
                    max={250}
                    value={targetPostings}
                    onChange={(e) => setTargetPostings(e.target.value)}
                  />
                </div>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Button type="submit" disabled={busy}>
              <Play className="h-3.5 w-3.5" />
              {interrupt.type === "clarification" ? "Resume Search" : "Approve & Gather Postings"}
            </Button>
            {interrupt.type === "plan_approval" && (
              <Button
                type="button"
                variant="secondary"
                disabled={busy}
                onClick={() =>
                  onResume({
                    approved: false,
                    reason: "Rejected by user during search plan review.",
                  })
                }
              >
                <XCircle className="h-3.5 w-3.5 text-rose-600" />
                Reject &amp; Cancel Search
              </Button>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

