import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatMoney } from "@/lib/utils";

export function SalaryInsightsPage() {
  const { activeRun, runs, setNewScanOpen, loadRunThread } = useWorkspace();
  const brief = activeRun?.brief;

  if (!brief) {
    return (
      <EmptyState
        title="No salary dataset loaded"
        description="Run a TalentIQ market scan to compute disclosed annual compensation percentiles, sample validation, and experience-level benchmarks."
        actionLabel="Start Market Scan"
        onAction={() => setNewScanOpen(true)}
      />
    );
  }

  const sal = brief.metrics.salary;
  const hasPay = sal.disclosed_count > 0 && sal.min_pay !== null && sal.max_pay !== null;
  const span = hasPay ? Math.max(1, (sal.max_pay || 0) - (sal.min_pay || 0)) : 1;
  const p25Pct = hasPay ? (((sal.p25_pay || 0) - (sal.min_pay || 0)) / span) * 100 : 0;
  const p75Pct = hasPay ? (((sal.p75_pay || 0) - (sal.min_pay || 0)) / span) * 100 : 0;
  const medPct = hasPay ? (((sal.median_pay || 0) - (sal.min_pay || 0)) / span) * 100 : 0;

  const comparableRuns = runs.filter((r) => r.status === "completed" && r.median_pay !== null);

  return (
    <div className="space-y-5">
      {/* Sample-Size & Disclosure Integrity Notice */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-white px-4 py-3 text-[13px] shadow-card">
        <div className="flex items-center gap-2.5">
          {sal.sample_size_status === "sufficient" ? (
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          ) : sal.sample_size_status === "moderate" ? (
            <AlertTriangle className="h-4 w-4 text-amber-600" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-rose-600" />
          )}
          <div>
            <span className="font-medium text-ink">
              Sample reliability: <span className="uppercase">{sal.sample_size_status}</span>
            </span>
            <span className="ml-2 text-ink-muted">
              ({sal.disclosed_count} employer-disclosed vs. {sal.predicted_excluded_count} estimated/predicted excluded)
            </span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="indigo">
            {sal.currency} · {sal.period}
          </Badge>
          <Badge tone="neutral">FX: {sal.fx_rate_source}</Badge>
        </div>
      </div>

      {/* Compensation Metrics Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <div className="text-xs font-medium text-ink-muted">Median Annual Salary</div>
            <div className="mt-1.5 text-2xl font-semibold text-ink tabular-nums">
              {hasPay ? formatMoney(sal.median_pay, sal.currency) : "Undisclosed"}
            </div>
            <p className="mt-1 text-xs text-ink-muted">
              50th percentile across {sal.disclosed_count} disclosed postings
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="text-xs font-medium text-ink-muted">Minimum Disclosed</div>
            <div className="mt-1.5 text-2xl font-semibold text-ink tabular-nums">
              {hasPay ? formatMoney(sal.min_pay, sal.currency) : "—"}
            </div>
            <p className="mt-1 text-xs text-ink-muted">Normalized annual floor (&gt; 0)</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="text-xs font-medium text-ink-muted">Maximum Disclosed</div>
            <div className="mt-1.5 text-2xl font-semibold text-ink tabular-nums">
              {hasPay ? formatMoney(sal.max_pay, sal.currency) : "—"}
            </div>
            <p className="mt-1 text-xs text-ink-muted">Outliers &gt;$2M USD annual excluded</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="text-xs font-medium text-ink-muted">Employer Disclosure Rate</div>
            <div className="mt-1.5 text-2xl font-semibold text-ink tabular-nums">
              {sal.disclosure_rate_pct.toFixed(1)}%
            </div>
            <p className="mt-1 text-xs text-ink-muted tabular-nums">
              {sal.disclosed_count} of {sal.total_relevant_count} relevant · {sal.predicted_excluded_count} estimates dropped
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Spread Range + Experience Segment Chart */}
      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader>
            <div>
              <CardTitle>Salary Distribution &amp; Middle 50% (IQR)</CardTitle>
              <CardDescription>
                Non-predicted employer pay normalized to {sal.currency} / {sal.period}
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-5">
            {!hasPay ? (
              <p className="text-[13px] text-ink-muted">
                No employer-disclosed, non-predicted compensation data was found in the retrieved postings.
                Predicted Adzuna estimates ({sal.predicted_excluded_count}) were intentionally excluded.
              </p>
            ) : (
              <>
                <div className="rounded-lg border border-line bg-subtle/60 p-4">
                  <div className="mb-3 flex justify-between text-xs text-ink-secondary">
                    <span>Full Min–Max Range</span>
                    <span className="font-medium text-accent">Highlighted: P25–P75 IQR</span>
                  </div>
                  <div className="relative h-3.5 overflow-hidden rounded-full bg-slate-200">
                    <div
                      className="absolute bottom-0 top-0 rounded-full bg-indigo-500/80"
                      style={{
                        left: `${p25Pct}%`,
                        width: `${Math.max(3, p75Pct - p25Pct)}%`,
                      }}
                    />
                    <div
                      className="absolute -top-0.5 bottom-0 w-1 rounded bg-ink"
                      style={{ left: `${medPct}%` }}
                      title={`Median: ${formatMoney(sal.median_pay, sal.currency)}`}
                    />
                  </div>
                  <div className="mt-3 grid grid-cols-5 gap-1 text-center text-[11px] tabular-nums">
                    <div>
                      <div className="text-ink-muted">Min</div>
                      <div className="font-medium text-ink">{formatMoney(sal.min_pay, sal.currency)}</div>
                    </div>
                    <div>
                      <div className="text-ink-muted">P25</div>
                      <div className="font-medium text-ink">{formatMoney(sal.p25_pay, sal.currency)}</div>
                    </div>
                    <div>
                      <div className="font-semibold text-accent">Median</div>
                      <div className="font-semibold text-ink">{formatMoney(sal.median_pay, sal.currency)}</div>
                    </div>
                    <div>
                      <div className="text-ink-muted">P75</div>
                      <div className="font-medium text-ink">{formatMoney(sal.p75_pay, sal.currency)}</div>
                    </div>
                    <div>
                      <div className="text-ink-muted">Max</div>
                      <div className="font-medium text-ink">{formatMoney(sal.max_pay, sal.currency)}</div>
                    </div>
                  </div>
                </div>

                {sal.sample_size_status === "insufficient" && (
                  <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                    Thin sample warning: fewer than 5 disclosed salaries were retrieved. Treat percentiles as
                    directional only.
                  </p>
                )}
              </>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader>
            <div>
              <CardTitle>Experience-Level Compensation Breakdown</CardTitle>
              <CardDescription>
                Median annual pay segmented by posting title seniority ({sal.currency}/year)
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-72">
            {sal.experience_segments.length === 0 ? (
              <div className="flex h-full items-center justify-center text-sm text-ink-muted">
                No disclosed salaries available for experience segmentation.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sal.experience_segments} margin={{ top: 8, right: 16, left: 10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EDF5" vertical={false} />
                  <XAxis dataKey="level" tick={{ fill: "#64748D", fontSize: 12 }} axisLine={false} tickLine={false} />
                  <YAxis
                    tick={{ fill: "#64748D", fontSize: 11.5 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v: number) => `${Math.round(v / 1000)}k`}
                  />
                  <Tooltip
                    formatter={(val: number, name: string) => [formatMoney(val, sal.currency), name]}
                    contentStyle={{ borderColor: "#E5EDF5", borderRadius: "8px", fontSize: "12px" }}
                  />
                  <Bar dataKey="median_pay" name="Median Pay" fill="#4F46E5" radius={[4, 4, 0, 0]} maxBarSize={48} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Role & Location Comparison Across Executed Runs */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Salary Comparison by Role &amp; Location</CardTitle>
            <CardDescription>
              Historical comparison across your executed TalentIQ market scans (verified runs only)
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {comparableRuns.length === 0 ? (
            <div className="p-6 text-center text-xs text-ink-muted">
              Complete scans across additional roles or locations to compare benchmarks side-by-side.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-line bg-subtle text-[11.5px] font-semibold uppercase tracking-wide text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Role</th>
                    <th className="px-4 py-2.5">Location</th>
                    <th className="px-4 py-2.5 text-right">Relevant Postings</th>
                    <th className="px-4 py-2.5 text-right">Median Annual Pay</th>
                    <th className="px-4 py-2.5">Currency / Period</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {comparableRuns.map((run) => (
                    <tr
                      key={run.thread_id}
                      onClick={() => loadRunThread(run.thread_id)}
                      className={`cursor-pointer hover:bg-subtle/60 ${
                        run.thread_id === activeRun?.thread_id ? "bg-accent-soft/50" : ""
                      }`}
                    >
                      <td className="px-4 py-3 font-medium text-ink">{run.role || run.raw_request}</td>
                      <td className="px-4 py-3 text-ink-secondary">{run.location || "—"}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-secondary">
                        {run.relevant_postings_count}
                      </td>
                      <td className="px-4 py-3 text-right font-semibold tabular-nums text-ink">
                        {formatMoney(run.median_pay, run.currency || "USD")}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-ink-muted">
                        {run.currency || "USD"} / annual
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

