import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bookmark,
  BookmarkCheck,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Search,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { EmptyState, ErrorBanner } from "@/components/ui/states";
import { useWorkspace } from "@/context/WorkspaceContext";
import { api } from "@/lib/api";
import { formatDateShort, formatMoney } from "@/lib/utils";
import type { JobPosting } from "@/types/api";

type SourceMode = "run" | "live" | "saved";

const PAGE_SIZE = 10;

export function JobDiscoveryPage() {
  const queryClient = useQueryClient();
  const { userId, activeRun, health, preferences } = useWorkspace();

  const [sourceMode, setSourceMode] = useState<SourceMode>("run");
  const [roleQuery, setRoleQuery] = useState(activeRun?.brief?.role || "");
  const [locationQuery, setLocationQuery] = useState(activeRun?.brief?.location || "");
  const [countryQuery, setCountryQuery] = useState(
    activeRun?.brief?.country_code || preferences.default_country_code || "us"
  );
  const [livePostings, setLivePostings] = useState<JobPosting[]>([]);
  const [liveTotal, setLiveTotal] = useState<number | null>(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);

  // Client filters
  const [textFilter, setTextFilter] = useState("");
  const [expFilter, setExpFilter] = useState("");
  const [companyFilter, setCompanyFilter] = useState("");
  const [jobTypeFilter, setJobTypeFilter] = useState("");
  const [minSalaryFilter, setMinSalaryFilter] = useState("");
  const [sortBy, setSortBy] = useState<"relevance" | "salary_desc" | "date_desc" | "title">("relevance");
  const [page, setPage] = useState(1);
  const [selectedJob, setSelectedJob] = useState<JobPosting | null>(null);

  const savedJobsQuery = useQuery({
    queryKey: ["savedJobs", userId],
    queryFn: () => api.listSavedJobs(userId),
  });
  const savedJobs = savedJobsQuery.data?.jobs || [];
  const savedIds = useMemo(() => new Set(savedJobs.map((j) => j.id)), [savedJobs]);

  const toggleSaveMutation = useMutation({
    mutationFn: async (job: JobPosting) => {
      if (savedIds.has(job.id)) {
        return api.removeSavedJob(userId, job.id);
      }
      return api.saveJob(userId, job);
    },
    onSuccess: (res, job) => {
      if (res.status === "deleted" && sourceMode === "saved" && selectedJob?.id === job.id) {
        setSelectedJob(null);
      }
      queryClient.invalidateQueries({ queryKey: ["savedJobs", userId] });
    },
  });

  const switchSourceMode = (mode: SourceMode) => {
    setSourceMode(mode);
    setPage(1);
    setSelectedJob(null);
  };

  const handleDirectSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roleQuery.trim()) return;
    setLiveLoading(true);
    setLiveError(null);
    switchSourceMode("live");
    try {
      const res = await api.searchJobs({
        query: roleQuery.trim(),
        location: locationQuery.trim(),
        country: countryQuery,
        results_per_page: 50,
      });
      if (res.status === "error" && res.postings.length === 0) {
        setLiveError(res.error || "Adzuna search returned an error.");
      } else if (res.error) {
        setLiveError(res.error);
      }
      setLivePostings(res.postings || []);
      setLiveTotal(res.total_available);
    } catch (err) {
      setLiveError(err instanceof Error ? err.message : "Failed to query live Adzuna jobs.");
    } finally {
      setLiveLoading(false);
    }
  };

  const baseList: JobPosting[] = useMemo(() => {
    if (sourceMode === "saved") return savedJobs;
    if (sourceMode === "live") return livePostings;
    return activeRun?.postings || [];
  }, [sourceMode, savedJobs, livePostings, activeRun]);

  const filteredJobs = useMemo(() => {
    const minSal = Number(minSalaryFilter) || 0;
    const term = textFilter.trim().toLowerCase();
    const compTerm = companyFilter.trim().toLowerCase();

    const rows = baseList.filter((job) => {
      if (term) {
        const hay = `${job.title} ${job.company} ${job.location} ${job.description}`.toLowerCase();
        if (!hay.includes(term)) return false;
      }
      if (expFilter && job.experience_level !== expFilter) return false;
      if (compTerm && !job.company.toLowerCase().includes(compTerm)) return false;
      if (jobTypeFilter) {
        const typeStr = `${job.contract_time || ""} ${job.contract_type || ""}`.toLowerCase();
        if (!typeStr.includes(jobTypeFilter.toLowerCase())) return false;
      }
      if (minSal > 0) {
        const upper = job.salary_max ?? job.salary_min ?? 0;
        if (upper < minSal) return false;
      }
      return true;
    });

    const sorted = [...rows];
    if (sortBy === "salary_desc") {
      sorted.sort((a, b) => (b.salary_max ?? b.salary_min ?? -1) - (a.salary_max ?? a.salary_min ?? -1));
    } else if (sortBy === "date_desc") {
      sorted.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
    } else if (sortBy === "title") {
      sorted.sort((a, b) => a.title.localeCompare(b.title));
    }
    return sorted;
  }, [baseList, textFilter, expFilter, companyFilter, jobTypeFilter, minSalaryFilter, sortBy]);

  const totalPages = Math.max(1, Math.ceil(filteredJobs.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedJobs = filteredJobs.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const countries = health?.supported_countries || ["us", "in", "gb", "ca", "au", "de", "sg"];

  useEffect(() => {
    if (page > totalPages) {
      setPage(1);
    }
  }, [page, totalPages]);

  useEffect(() => {
    if (activeRun?.brief?.role) setRoleQuery(activeRun.brief.role);
    if (activeRun?.brief?.location) setLocationQuery(activeRun.brief.location);
    if (activeRun?.brief?.country_code) setCountryQuery(activeRun.brief.country_code);
  }, [activeRun?.thread_id, activeRun?.brief?.role, activeRun?.brief?.location, activeRun?.brief?.country_code]);

  return (
    <div className="space-y-5">
      {/* Live Adzuna Search Toolbar */}
      <Card>
        <CardHeader className="flex-col items-stretch gap-3 sm:flex-row sm:items-center">
          <div>
            <CardTitle>Live Adzuna Job Search</CardTitle>
            <CardDescription>
              Inspect postings from the active market brief or run a live query by role, location, and country
            </CardDescription>
          </div>
          <div className="flex w-full rounded-md border border-line bg-subtle p-0.5 text-xs font-medium sm:w-auto sm:shrink-0">
            <button
              type="button"
              onClick={() => switchSourceMode("run")}
              className={`flex-1 whitespace-nowrap rounded px-2.5 py-1.5 text-center sm:flex-initial sm:py-1 ${
                sourceMode === "run" ? "bg-white text-ink shadow-sm" : "text-ink-muted"
              }`}
            >
              Active Run ({activeRun?.postings?.length ?? 0})
            </button>
            <button
              type="button"
              onClick={() => switchSourceMode("live")}
              className={`flex-1 whitespace-nowrap rounded px-2.5 py-1.5 text-center sm:flex-initial sm:py-1 ${
                sourceMode === "live" ? "bg-white text-ink shadow-sm" : "text-ink-muted"
              }`}
            >
              Live Search ({livePostings.length})
            </button>
            <button
              type="button"
              onClick={() => switchSourceMode("saved")}
              className={`flex-1 whitespace-nowrap rounded px-2.5 py-1.5 text-center sm:flex-initial sm:py-1 ${
                sourceMode === "saved" ? "bg-white text-ink shadow-sm" : "text-ink-muted"
              }`}
            >
              Saved ({savedJobs.length})
            </button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleDirectSearch} className="grid gap-3 md:grid-cols-12">
            <div className="md:col-span-5">
              <label htmlFor="job-role-query" className="mb-1 block text-xs font-medium text-ink">
                Role / Keywords
              </label>
              <Input
                id="job-role-query"
                name="role_query"
                value={roleQuery}
                onChange={(e) => setRoleQuery(e.target.value)}
                placeholder="e.g. Data Analyst, Python Backend Engineer"
              />
            </div>
            <div className="md:col-span-4">
              <label htmlFor="job-location-query" className="mb-1 block text-xs font-medium text-ink">
                Location
              </label>
              <Input
                id="job-location-query"
                name="location_query"
                value={locationQuery}
                onChange={(e) => setLocationQuery(e.target.value)}
                placeholder="e.g. Bangalore, Austin TX (optional)"
              />
            </div>
            <div className="md:col-span-1">
              <label htmlFor="job-country-query" className="mb-1 block text-xs font-medium text-ink">
                Country
              </label>
              <Select
                id="job-country-query"
                name="country_query"
                value={countryQuery}
                onChange={(e) => setCountryQuery(e.target.value)}
              >
                {countries.map((cc) => (
                  <option key={cc} value={cc}>
                    {cc.toUpperCase()}
                  </option>
                ))}
              </Select>
            </div>
            <div className="flex items-end md:col-span-2">
              <Button type="submit" className="w-full" disabled={liveLoading || !roleQuery.trim()}>
                <Search className="h-3.5 w-3.5" />
                {liveLoading ? "Searching..." : "Search Jobs"}
              </Button>
            </div>
          </form>

          {liveError && <ErrorBanner message={liveError} onDismiss={() => setLiveError(null)} />}

          {/* Table Filter Controls */}
          <div className="grid gap-2.5 border-t border-line pt-3 sm:grid-cols-2 lg:grid-cols-6">
            <Input
              id="jobs-filter-keyword"
              name="filter_keyword"
              aria-label="Filter by keyword"
              placeholder="Filter keyword..."
              value={textFilter}
              onChange={(e) => { setTextFilter(e.target.value); setPage(1); }}
            />
            <Select
              id="jobs-filter-experience"
              name="filter_experience"
              aria-label="Filter by experience level"
              value={expFilter}
              onChange={(e) => { setExpFilter(e.target.value); setPage(1); }}
            >
              <option value="">All experience levels</option>
              <option value="Entry / Junior">Entry / Junior</option>
              <option value="Mid-Level">Mid-Level</option>
              <option value="Senior / Lead">Senior / Lead</option>
              <option value="Unspecified">Unspecified</option>
            </Select>
            <Input
              id="jobs-filter-company"
              name="filter_company"
              aria-label="Filter by company"
              placeholder="Filter company..."
              value={companyFilter}
              onChange={(e) => { setCompanyFilter(e.target.value); setPage(1); }}
            />
            <Select
              id="jobs-filter-job-type"
              name="filter_job_type"
              aria-label="Filter by job type"
              value={jobTypeFilter}
              onChange={(e) => { setJobTypeFilter(e.target.value); setPage(1); }}
            >
              <option value="">All job types</option>
              <option value="full_time">Full-time</option>
              <option value="part_time">Part-time</option>
              <option value="permanent">Permanent</option>
              <option value="contract">Contract</option>
            </Select>
            <Input
              id="jobs-filter-min-salary"
              name="filter_min_salary"
              aria-label="Minimum disclosed salary"
              type="number"
              min={0}
              placeholder="Min salary..."
              value={minSalaryFilter}
              onChange={(e) => { setMinSalaryFilter(e.target.value); setPage(1); }}
            />
            <Select
              id="jobs-sort-by"
              name="sort_by"
              aria-label="Sort job postings"
              value={sortBy}
              onChange={(e) => { setSortBy(e.target.value as typeof sortBy); setPage(1); }}
            >
              <option value="relevance">Sort: Default</option>
              <option value="salary_desc">Sort: Highest salary</option>
              <option value="date_desc">Sort: Newest</option>
              <option value="title">Sort: Title A–Z</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      {/* Results Table */}
      {filteredJobs.length === 0 ? (
        <EmptyState
          title="No matching job postings in this view"
          description={
            sourceMode === "run" && !activeRun?.postings?.length
              ? "Run a Market Scan or use the Live Adzuna Search bar above to load real job postings."
              : sourceMode === "saved"
              ? "Bookmark postings from any search to save them to your SQLite workspace."
              : "Adjust your filters or search query to inspect available postings."
          }
        />
      ) : (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>
                Showing {pagedJobs.length} of {filteredJobs.length} Postings
              </CardTitle>
              {sourceMode === "live" && liveTotal !== null && (
                <CardDescription>{liveTotal.toLocaleString()} total matches reported by Adzuna</CardDescription>
              )}
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-line bg-subtle text-[11.5px] font-semibold uppercase tracking-wide text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Role &amp; Skills</th>
                    <th className="px-4 py-2.5">Company</th>
                    <th className="px-4 py-2.5">Location</th>
                    <th className="px-4 py-2.5">Experience</th>
                    <th className="px-4 py-2.5 text-right">Disclosed Pay</th>
                    <th className="px-4 py-2.5">Posted</th>
                    <th className="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {pagedJobs.map((job) => {
                    const isSaved = savedIds.has(job.id);
                    const payText =
                      job.salary_min || job.salary_max
                        ? `${formatMoney(job.salary_min ?? job.salary_max, job.currency)}${
                            job.salary_max && job.salary_min && job.salary_max !== job.salary_min
                              ? ` – ${Math.round(job.salary_max).toLocaleString()}`
                              : ""
                          }`
                        : "Undisclosed";

                    return (
                      <tr
                        key={job.id}
                        className="cursor-pointer hover:bg-subtle/60"
                        onClick={() => setSelectedJob(job)}
                      >
                        <td className="max-w-xs px-4 py-3">
                          <div className="font-medium text-ink">{job.title}</div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {job.is_relevant === false && <Badge tone="rose">Filtered Off-Target</Badge>}
                            {(job.skills || []).slice(0, 4).map((s) => (
                              <Badge key={s} tone="neutral" className="text-[10.5px]">
                                {s}
                              </Badge>
                            ))}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-ink-secondary">{job.company}</td>
                        <td className="px-4 py-3 text-ink-secondary">{job.location}</td>
                        <td className="px-4 py-3">
                          <Badge tone="neutral">{job.experience_level || "Unspecified"}</Badge>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums">
                          <span className="font-medium text-ink">{payText}</span>
                          {job.salary_is_predicted && (
                            <div className="text-[11px] text-amber-700">Estimated (excluded)</div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs text-ink-muted">
                          {formatDateShort(job.created_at)}
                        </td>
                        <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={isSaved ? "Remove bookmark" : "Save job"}
                              onClick={() => toggleSaveMutation.mutate(job)}
                            >
                              {isSaved ? (
                                <BookmarkCheck className="h-4 w-4 text-accent" />
                              ) : (
                                <Bookmark className="h-4 w-4 text-ink-muted" />
                              )}
                            </Button>
                            {job.redirect_url && (
                              <a
                                href={job.redirect_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-ink-muted hover:bg-subtle hover:text-ink"
                                aria-label="Open external job listing"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between border-t border-line px-4 py-3 text-xs text-ink-muted">
              <span className="tabular-nums">
                Page {safePage} of {totalPages}
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={safePage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  Prev
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Selected Posting Snippet Inspector */}
      {selectedJob && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>{selectedJob.title}</CardTitle>
              <CardDescription>
                {selectedJob.company} · {selectedJob.location} ·{" "}
                {selectedJob.contract_time || selectedJob.contract_type || "Standard listing"}
              </CardDescription>
            </div>
            <Button size="sm" variant="secondary" onClick={() => setSelectedJob(null)}>
              Close
            </Button>
          </CardHeader>
          <CardContent className="space-y-3 text-[13.5px]">
            <p className="leading-relaxed text-ink-secondary">
              {selectedJob.description || "No snippet text provided by Adzuna for this posting."}
            </p>
            {selectedJob.relevance_reason && (
              <div className="rounded-md bg-subtle px-3 py-2 text-xs text-ink-secondary">
                <strong className="text-ink">LLM Screening Note:</strong> {selectedJob.relevance_reason}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

