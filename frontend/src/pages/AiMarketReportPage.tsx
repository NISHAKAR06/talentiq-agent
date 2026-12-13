import { useState } from "react";
import { Check, Copy, Download, ShieldCheck } from "lucide-react";
import { Badge, ConfidenceBadge, OutlookBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { downloadTextFile } from "@/lib/utils";

export function AiMarketReportPage() {
  const { activeRun, setNewScanOpen } = useWorkspace();
  const [viewMode, setViewMode] = useState<"structured" | "markdown" | "json">("structured");
  const [copied, setCopied] = useState(false);

  const brief = activeRun?.brief;

  if (!brief) {
    return (
      <EmptyState
        title="No AI Market Report generated yet"
        description="Start a market scan to synthesize an evidence-backed report with calibrated confidence tags, recommendations, and full run provenance."
        actionLabel="Start Market Scan"
        onAction={() => setNewScanOpen(true)}
      />
    );
  }

  const markdownText = activeRun?.markdown || "";

  const handleCopyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(markdownText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard blocked; Download still works
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & View Switcher */}
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-4 p-5">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold text-ink">
                {brief.role} — {brief.location}
              </h2>
              <OutlookBadge label={brief.hiring_outlook.label} />
              <Badge tone="emerald">Report {activeRun?.status}</Badge>
            </div>
            <p className="mt-1 text-xs text-ink-muted">
              Generated {brief.generated_at} · Currency {brief.currency}/year · Thread{" "}
              <span className="font-mono">{activeRun?.thread_id}</span>
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex rounded-md border border-line bg-subtle p-0.5 text-xs font-medium">
              <button
                type="button"
                onClick={() => setViewMode("structured")}
                className={`rounded px-2.5 py-1 ${viewMode === "structured" ? "bg-white text-ink shadow-sm" : "text-ink-muted"}`}
              >
                Report
              </button>
              <button
                type="button"
                onClick={() => setViewMode("markdown")}
                className={`rounded px-2.5 py-1 ${viewMode === "markdown" ? "bg-white text-ink shadow-sm" : "text-ink-muted"}`}
              >
                Markdown
              </button>
              <button
                type="button"
                onClick={() => setViewMode("json")}
                className={`rounded px-2.5 py-1 ${viewMode === "json" ? "bg-white text-ink shadow-sm" : "text-ink-muted"}`}
              >
                JSON
              </button>
            </div>

            <Button size="sm" variant="secondary" onClick={handleCopyMarkdown}>
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy MD"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => downloadTextFile("talentiq_brief.md", markdownText, "text/markdown")}
            >
              <Download className="h-3.5 w-3.5" />
              Export
            </Button>
          </div>
        </CardContent>
      </Card>

      {viewMode === "markdown" ? (
        <Card>
          <CardHeader>
            <CardTitle>Markdown Export Preview</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="max-h-[70vh] overflow-auto rounded-md border border-line bg-subtle p-4 font-mono text-xs leading-relaxed text-ink">
              {markdownText}
            </pre>
          </CardContent>
        </Card>
      ) : viewMode === "json" ? (
        <Card>
          <CardHeader>
            <CardTitle>Validated Pydantic MarketBrief JSON</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="max-h-[70vh] overflow-auto rounded-md border border-line bg-subtle p-4 font-mono text-xs leading-relaxed text-ink">
              {JSON.stringify(brief, null, 2)}
            </pre>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Summary & Recommendations */}
          <div className="grid gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader>
                <div>
                  <CardTitle>Executive Market Analysis</CardTitle>
                  <CardDescription>AI synthesis grounded strictly in verified posting metrics</CardDescription>
                </div>
              </CardHeader>
              <CardContent className="space-y-4 text-[13.5px]">
                <p className="leading-relaxed text-ink-secondary">{brief.summary}</p>
                <div className="rounded-md border border-line bg-subtle/60 p-3.5">
                  <div className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                    Hiring Outlook ({brief.hiring_outlook.label})
                  </div>
                  <p className="mt-1 text-[13px] text-ink">{brief.hiring_outlook.reason}</p>
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <div>
                  <CardTitle>Client Recommendations</CardTitle>
                  <CardDescription>Actionable title, pay band, and lead skills</CardDescription>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-[13px]">
                <div>
                  <div className="text-xs font-medium text-ink-muted">Suggested Job Title</div>
                  <div className="mt-0.5 font-semibold text-ink">
                    {brief.recommendations.suggested_job_title}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-medium text-ink-muted">Recommended Salary Band</div>
                  <div className="mt-0.5 font-semibold text-ink tabular-nums">
                    {brief.recommendations.salary_band}
                  </div>
                </div>
                <div>
                  <div className="mb-1 text-xs font-medium text-ink-muted">Skills to Lead JD With</div>
                  <div className="flex flex-wrap gap-1.5">
                    {brief.recommendations.top_skills_to_lead.length === 0 ? (
                      <span className="text-xs text-ink-muted">Insufficient extracted skills</span>
                    ) : (
                      brief.recommendations.top_skills_to_lead.map((s) => (
                        <Badge key={s} tone="indigo">
                          {s}
                        </Badge>
                      ))
                    )}
                  </div>
                </div>
                <div className="rounded-md border border-line bg-subtle/60 p-3 text-xs text-ink-secondary">
                  <strong className="text-ink">Ad Positioning:</strong> {brief.recommendations.ad_positioning_note}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Evidence-Backed Key Findings */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Important Findings &amp; Evidence Counts</CardTitle>
                <CardDescription>
                  Confidence tags and supporting_postings calibrated deterministically by Python rules
                </CardDescription>
              </div>
            </CardHeader>
            <CardContent className="grid gap-3 md:grid-cols-2">
              {brief.insights.map((item, idx) => (
                <div key={`${item.category}-${idx}`} className="rounded-lg border border-line bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                      {item.category}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Badge tone="neutral" className="tabular-nums">
                        {item.supporting_postings} supporting postings
                      </Badge>
                      <ConfidenceBadge level={item.confidence} />
                    </div>
                  </div>
                  <p className="mt-2.5 text-[13.5px] leading-relaxed text-ink">{item.finding}</p>
                  {item.caveat && (
                    <p className="mt-2 text-xs italic text-ink-muted">Caveat: {item.caveat}</p>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Audit Trail & Data Provenance */}
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Run Audit Notes</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-ink-secondary">
                <div className="flex flex-wrap gap-3 tabular-nums">
                  <span>Raw fetched: <strong className="text-ink">{brief.run_notes.postings_fetched_raw}</strong></span>
                  <span>Deduped: <strong className="text-ink">{brief.run_notes.postings_deduped}</strong></span>
                  <span>Relevant: <strong className="text-ink">{brief.run_notes.postings_analysed}</strong></span>
                  <span>Search retries: <strong className="text-ink">{brief.run_notes.search_retries}/2</strong></span>
                </div>

                {brief.run_notes.questions_asked.length > 0 && (
                  <div className="space-y-1 rounded-md border border-line bg-subtle/60 p-3">
                    <div className="font-semibold text-ink">HITL Clarification Q&amp;A</div>
                    {brief.run_notes.questions_asked.map((q) => (
                      <div key={q}>
                        <span className="font-medium text-ink">Q:</span> {q}{" "}
                        <span className="font-medium text-accent">→ A:</span>{" "}
                        {brief.run_notes.answers_given[q] || "(none)"}
                      </div>
                    ))}
                  </div>
                )}

                {brief.run_notes.assumptions.length > 0 && (
                  <div>
                    <div className="mb-1 font-semibold text-ink">Assumptions &amp; Caveats</div>
                    <ul className="list-disc space-y-1 pl-4">
                      {brief.run_notes.assumptions.map((a) => (
                        <li key={a}>{a}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {brief.run_notes.api_errors.length > 0 && (
                  <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
                    <div className="mb-1 font-semibold">API Notices</div>
                    <ul className="list-disc space-y-1 pl-4">
                      {brief.run_notes.api_errors.map((err) => (
                        <li key={err}>{err}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  Data Provenance
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-ink-secondary">
                <div>
                  <div className="font-semibold text-ink">Retrieved Source Data</div>
                  <p className="mt-0.5">
                    {(brief.provenance?.retrieved_data || []).join(" ") ||
                      "Adzuna Jobs API raw job postings retrieved during this thread."}
                  </p>
                </div>
                <div>
                  <div className="font-semibold text-ink">Calculated Python Statistics</div>
                  <p className="mt-0.5">
                    {(brief.provenance?.calculated_statistics || []).join(" ") ||
                      "Deterministic deduplication, salary IQR, skill frequency, and confidence clamping."}
                  </p>
                </div>
                <div>
                  <div className="font-semibold text-ink">AI-Generated Interpretation</div>
                  <p className="mt-0.5">
                    {(brief.provenance?.ai_interpretation || []).join(" ") ||
                      "Gemini structured narrative constrained strictly to computed MarketMetrics."}
                  </p>
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

