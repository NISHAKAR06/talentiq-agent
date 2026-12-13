import { useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  Briefcase,
  CircleDollarSign,
  Cpu,
  Layers,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge, OutlookBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatCompactNumber, formatDateShort, formatMoney } from "@/lib/utils";

export function DashboardPage() {
  const navigate = useNavigate();
  const { activeRun, runs, setNewScanOpen, loadRunThread, isRunning } = useWorkspace();

  const brief = activeRun?.brief;
  const metrics = brief?.metrics;

  const recencyData = metrics
    ? [
        { window: "≤ 7 days", count: metrics.recency.last_7_days },
        { window: "8–30 days", count: metrics.recency.days_8_to_30 },
        { window: "> 30 days", count: metrics.recency.older_than_30_days },
        { window: "Unknown", count: metrics.recency.unknown_date },
      ]
    : [];

  const topSkill = metrics?.top_skills?.[0];

  return (
    <div className="space-y-5">
      {!brief ? (
        <EmptyState
          title="No active market analysis loaded"
          description="Launch a guided market scan below (or use Quick Scan on desktop) — such as 'Data Analyst, Bangalore' or 'Engineer, Texas' — to populate real market KPIs, compensation stats, and job listings."
          actionLabel="Start Market Scan"
          onAction={() => setNewScanOpen(true)}
        />
      ) : (
        <>
          {/* KPI Strip */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>Total Jobs Discovered</span>
                  <Layers className="h-4 w-4 text-accent" />
                </div>
                <div className="mt-2 text-2xl font-semibold tracking-tight text-ink tabular-nums">
                  {formatCompactNumber(
                    metrics?.total_api_reported_openings ?? metrics?.raw_postings_fetched
                  )}
                </div>
                <p className="mt-1 text-xs text-ink-muted tabular-nums">
                  {formatCompactNumber(metrics?.raw_postings_fetched)} fetched ·{" "}
                  {formatCompactNumber(metrics?.deduped_postings_count)} deduped
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>Relevant Opportunities</span>
                  <Briefcase className="h-4 w-4 text-emerald-600" />
                </div>
                <div className="mt-2 text-2xl font-semibold tracking-tight text-ink tabular-nums">
                  {formatCompactNumber(metrics?.relevant_postings_count)}
                </div>
                <p className="mt-1 text-xs text-ink-muted">
                  Verified across{" "}
                  <span className="font-medium text-ink">{brief.location || "target region"}</span>
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>Median Annual Salary</span>
                  <CircleDollarSign className="h-4 w-4 text-indigo-600" />
                </div>
                <div className="mt-2 text-2xl font-semibold tracking-tight text-ink tabular-nums">
                  {metrics?.salary.disclosed_count
                    ? formatMoney(metrics.salary.median_pay, metrics.salary.currency)
                    : "Undisclosed"}
                </div>
                <p className="mt-1 text-xs text-ink-muted tabular-nums">
                  {metrics?.salary.disclosed_count || 0} disclosed ({metrics?.salary.disclosure_rate_pct ?? 0}%) ·{" "}
                  {metrics?.salary.sample_size_status}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-xs font-medium text-ink-muted">
                  <span>Top Demanded Skill</span>
                  <Cpu className="h-4 w-4 text-amber-600" />
                </div>
                <div className="mt-2 truncate text-2xl font-semibold tracking-tight text-ink">
                  {topSkill ? topSkill.skill : "None extracted"}
                </div>
                <p className="mt-1 text-xs text-ink-muted tabular-nums">
                  {topSkill
                    ? `${topSkill.posting_count} postings (${topSkill.share_pct.toFixed(1)}% share)`
                    : "From retrieved postings"}
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Charts & Recent Market Analysis */}
          <div className="grid gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-5">
              <CardHeader>
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <Activity className="h-4 w-4 text-accent" />
                    Job Market Activity
                  </CardTitle>
                  <CardDescription>
                    Posting recency distribution across {metrics?.relevant_postings_count ?? 0} relevant listings
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={recencyData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EDF5" vertical={false} />
                    <XAxis dataKey="window" tick={{ fill: "#64748D", fontSize: 12 }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fill: "#64748D", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        borderColor: "#E5EDF5",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" name="Postings" fill="#4F46E5" radius={[4, 4, 0, 0]} maxBarSize={44} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card className="lg:col-span-7">
              <CardHeader>
                <div>
                  <CardTitle>Recent Market Analysis</CardTitle>
                  <CardDescription>
                    {brief.role} · {brief.location} · Generated {brief.generated_at}
                  </CardDescription>
                </div>
                <OutlookBadge label={brief.hiring_outlook.label} />
              </CardHeader>
              <CardContent className="space-y-4">
                <p className="text-[13.5px] leading-relaxed text-ink-secondary">{brief.summary}</p>
                <div className="rounded-md border border-line bg-subtle/60 p-3 text-xs text-ink-secondary">
                  <span className="font-semibold text-ink">Hiring Outlook: </span>
                  {brief.hiring_outlook.reason}
                </div>

                <div>
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                      Most Demanded Skills
                    </span>
                    <button
                      type="button"
                      onClick={() => navigate("/intelligence")}
                      className="text-xs font-medium text-accent hover:underline"
                    >
                      View full breakdown →
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(metrics?.top_skills || []).slice(0, 8).map((skill) => (
                      <Badge key={skill.skill} tone="neutral" className="tabular-nums">
                        {skill.skill} · {skill.posting_count} ({skill.share_pct.toFixed(1)}%)
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap gap-2 pt-1">
                  <Button size="sm" onClick={() => navigate("/report")}>
                    Open AI Market Report
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => navigate("/jobs")}>
                    Inspect {activeRun?.postings?.length ?? 0} Postings
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      {/* Recent Searches Table */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Recent Searches</CardTitle>
            <CardDescription>Persisted LangGraph workflow runs stored in SQLite</CardDescription>
          </div>
          <Button size="sm" variant="ghost" onClick={() => navigate("/saved")}>
            Manage Saved Searches
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          {runs.length === 0 ? (
            <div className="p-6 text-center text-[13px] text-ink-muted">
              No saved market scans yet. Click <strong>New Market Scan</strong> in the sidebar to run one.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-line bg-subtle text-[11.5px] font-semibold uppercase tracking-wide text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Request / Role</th>
                    <th className="px-4 py-2.5">Location</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Relevant</th>
                    <th className="px-4 py-2.5 text-right">Median Pay</th>
                    <th className="px-4 py-2.5">Updated</th>
                    <th className="px-4 py-2.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {runs.slice(0, 6).map((run) => (
                    <tr key={run.thread_id} className="hover:bg-subtle/50">
                      <td className="px-4 py-3 font-medium text-ink">
                        {run.role || run.raw_request}
                      </td>
                      <td className="px-4 py-3 text-ink-secondary">{run.location || "—"}</td>
                      <td className="px-4 py-3">
                        <Badge tone={run.status === "completed" ? "emerald" : "indigo"}>
                          {run.status}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-secondary">
                        {run.relevant_postings_count}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {run.median_pay ? formatMoney(run.median_pay, run.currency || "USD") : "—"}
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-muted">
                        {formatDateShort(run.updated_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={isRunning}
                          onClick={async () => {
                            await loadRunThread(run.thread_id);
                          }}
                        >
                          {run.status === "interrupted" ? "Resume" : "Load"}
                        </Button>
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

