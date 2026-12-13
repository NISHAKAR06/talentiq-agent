import { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { formatCompactNumber } from "@/lib/utils";

export function MarketIntelligencePage() {
  const { activeRun, setNewScanOpen } = useWorkspace();
  const brief = activeRun?.brief;
  const postings = useMemo(() => activeRun?.postings || [], [activeRun]);

  const relevantPostings = useMemo(
    () => postings.filter((p) => p.is_relevant !== false),
    [postings]
  );

  const funnelData = useMemo(() => {
    if (!brief) return [];
    const m = brief.metrics;
    return [
      { stage: "Raw Fetched", count: m.raw_postings_fetched },
      { stage: "Deduplicated", count: m.deduped_postings_count },
      { stage: "Relevant", count: m.relevant_postings_count },
      { stage: "Disclosed Pay", count: m.salary.disclosed_count },
    ];
  }, [brief]);

  const locationDistribution = useMemo(() => {
    const counts = new Map<string, number>();
    relevantPostings.forEach((p) => {
      const loc = (p.location || "Unspecified").trim();
      counts.set(loc, (counts.get(loc) || 0) + 1);
    });
    return Array.from(counts.entries())
      .map(([location, count]) => ({ location, count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 8);
  }, [relevantPostings]);

  const experienceDistribution = useMemo(() => {
    const counts = new Map<string, number>();
    relevantPostings.forEach((p) => {
      const lvl = p.experience_level || "Unspecified";
      counts.set(lvl, (counts.get(lvl) || 0) + 1);
    });
    return ["Entry / Junior", "Mid-Level", "Senior / Lead", "Unspecified"]
      .filter((k) => counts.has(k))
      .map((level) => ({ level, count: counts.get(level) || 0 }));
  }, [relevantPostings]);

  if (!brief) {
    return (
      <EmptyState
        title="No market intelligence loaded"
        description="Execute a TalentIQ market scan to inspect skill demand, employer competition, location spread, and experience-level distribution."
        actionLabel="Start Market Scan"
        onAction={() => setNewScanOpen(true)}
      />
    );
  }

  const m = brief.metrics;

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-12">
        {/* Skill Demand Analysis */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <div>
              <CardTitle>Skill Demand &amp; Trending Technologies</CardTitle>
              <CardDescription>
                Canonicalized technical skills counted at most once per relevant posting
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-80">
            {m.top_skills.length === 0 ? (
              <div className="flex h-full items-center justify-center text-sm text-ink-muted">
                No recurring skills extracted from retrieved posting snippets.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={m.top_skills.slice(0, 10)}
                  layout="vertical"
                  margin={{ top: 4, right: 20, left: 20, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4E4E7" horizontal={false} />
                  <XAxis type="number" tick={{ fill: "#71717A", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                  <YAxis
                    type="category"
                    dataKey="skill"
                    width={120}
                    tick={{ fill: "#09090B", fontSize: 12 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(value: number, _name, item) => [
                      `${value} postings (${item?.payload?.share_pct ?? 0}%)`,
                      "Mentions",
                    ]}
                    contentStyle={{ borderColor: "#E4E4E7", borderRadius: "8px", fontSize: "12px" }}
                  />
                  <Bar dataKey="posting_count" fill="#18181B" radius={[0, 4, 4, 0]} maxBarSize={22} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        {/* Pipeline Funnel & Demand by Role */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <div>
              <CardTitle>Market Demand &amp; Screening Funnel</CardTitle>
              <CardDescription>
                Role: {brief.role} · {formatCompactNumber(m.total_api_reported_openings)} total Adzuna openings
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={funnelData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E4E4E7" vertical={false} />
                <XAxis dataKey="stage" tick={{ fill: "#71717A", fontSize: 11.5 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: "#71717A", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                <Tooltip contentStyle={{ borderColor: "#E4E4E7", borderRadius: "8px", fontSize: "12px" }} />
                <Bar dataKey="count" name="Postings" fill="#27272A" radius={[4, 4, 0, 0]} maxBarSize={44} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Location Distribution, Experience Distribution & Top Employers */}
      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Job Distribution by Location</CardTitle>
              <CardDescription>Computed across relevant postings</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {locationDistribution.length === 0 ? (
              <p className="text-xs text-ink-muted">No location records available.</p>
            ) : (
              locationDistribution.map((item) => {
                const pct = relevantPostings.length
                  ? Math.round((item.count / relevantPostings.length) * 100)
                  : 0;
                return (
                  <div key={item.location} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="truncate font-medium text-ink">{item.location}</span>
                      <span className="tabular-nums text-ink-muted">
                        {item.count} ({pct}%)
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-subtle">
                      <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(4, pct)}%` }} />
                    </div>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Experience-Level Distribution</CardTitle>
              <CardDescription>Title-classified seniority breakdown</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="h-64">
            {experienceDistribution.length === 0 ? (
              <div className="flex h-full items-center justify-center text-xs text-ink-muted">
                No posting records available.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={experienceDistribution} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4E4E7" vertical={false} />
                  <XAxis dataKey="level" tick={{ fill: "#71717A", fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: "#71717A", fontSize: 12 }} axisLine={false} tickLine={false} allowDecimals={false} />
                  <Tooltip contentStyle={{ borderColor: "#E4E4E7", borderRadius: "8px", fontSize: "12px" }} />
                  <Bar dataKey="count" name="Postings" fill="#52525B" radius={[4, 4, 0, 0]} maxBarSize={42} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Top Hiring Employers</CardTitle>
              <CardDescription>Employer competition share</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {m.top_employers.length === 0 ? (
              <p className="text-xs text-ink-muted">No disclosed employer counts available.</p>
            ) : (
              m.top_employers.map((emp) => (
                <div
                  key={emp.company}
                  className="flex items-center justify-between rounded-md border border-line bg-subtle/40 px-3 py-2 text-xs"
                >
                  <span className="truncate font-medium text-ink">{emp.company}</span>
                  <span className="ml-2 shrink-0 font-mono tabular-nums text-ink-secondary">
                    {emp.posting_count} {emp.posting_count === 1 ? "post" : "posts"}
                  </span>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

