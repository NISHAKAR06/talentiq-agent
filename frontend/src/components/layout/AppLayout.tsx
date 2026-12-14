import React, { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  BarChart3,
  Bookmark,
  Briefcase,
  CircleDollarSign,
  Download,
  FileText,
  KeyRound,
  LayoutDashboard,
  Menu,
  Plus,
  Search,
  Settings as SettingsIcon,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorBanner, LoadingPanel } from "@/components/ui/states";
import { InterruptPanel } from "@/components/workspace/InterruptPanel";
import { ApiKeysModal } from "@/components/workspace/ApiKeysModal";
import { NewRunModal } from "@/components/workspace/NewRunModal";
import { useWorkspace } from "@/context/WorkspaceContext";
import { cn, downloadTextFile } from "@/lib/utils";

const NAV_GROUPS = [
  {
    label: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard },
      { to: "/report", label: "AI Market Report", icon: FileText },
    ],
  },
  {
    label: "Explore",
    items: [
      { to: "/jobs", label: "Job Discovery", icon: Briefcase },
      { to: "/intelligence", label: "Market Intelligence", icon: BarChart3 },
      { to: "/salary", label: "Salary Insights", icon: CircleDollarSign },
    ],
  },
  {
    label: "Workspace",
    items: [
      { to: "/saved", label: "Saved Searches", icon: Bookmark },
      { to: "/settings", label: "Settings", icon: SettingsIcon },
    ],
  },
];

const ROUTE_TITLES: Record<string, string> = {
  "/": "Dashboard",
  "/jobs": "Job Discovery",
  "/intelligence": "Market Intelligence",
  "/salary": "Salary Insights",
  "/report": "AI Market Report",
  "/saved": "Saved Searches",
  "/settings": "Settings",
};

export function AppLayout() {
  const { pathname } = useLocation();
  const {
    activeRun,
    isRunning,
    runStatusText,
    runError,
    clearRunError,
    startNewRun,
    resumeActiveRun,
    setNewScanOpen,
    hasConfiguredKeys,
    setApiKeysModalOpen,
    preferences,
  } = useWorkspace();

  const [quickQuery, setQuickQuery] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const brief = activeRun?.brief;
  const pageTitle = ROUTE_TITLES[pathname] || "Workspace";

  const handleQuickRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (quickQuery.trim().length < 2) return;
    await startNewRun({
      request: quickQuery.trim(),
      currency: preferences.preferred_currency || "",
      work_mode: preferences.default_work_mode || null,
      require_plan_approval: preferences.default_require_plan_approval ?? true,
    });
    setQuickQuery("");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-sidebar text-zinc-300">
      <div className="flex h-14 items-center justify-between border-b border-zinc-800 px-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-white text-ink">
            <BarChart3 className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold tracking-tight text-white">TalentIQ</span>
        </div>
        <button
          type="button"
          className="rounded p-1 text-zinc-400 hover:bg-zinc-800 hover:text-white lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="p-3">
        <button
          type="button"
          onClick={() => {
            setMobileMenuOpen(false);
            setNewScanOpen(true);
          }}
          className="flex w-full items-center justify-center gap-2 rounded-md bg-white px-3 py-2 text-[13px] font-medium text-ink transition-colors hover:bg-zinc-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
        >
          <Plus className="h-4 w-4" />
          New Market Scan
        </button>
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-2" aria-label="Main navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="mb-1.5 px-2.5 text-[10.5px] font-semibold uppercase tracking-wider text-zinc-400">
              {group.label}
            </div>
            <div className="space-y-0.5">
              {group.items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                      isActive
                        ? "bg-zinc-800 text-white"
                        : "text-zinc-400 hover:bg-zinc-800/60 hover:text-zinc-200"
                    )
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      {/* Desktop fixed dark sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-zinc-800 lg:block">
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile navigation drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/50"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative z-50 h-full w-64">{sidebarContent}</aside>
        </div>
      )}

      {/* Main workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-surface px-4 lg:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              className="rounded-md border border-line p-1.5 text-ink-secondary hover:bg-subtle lg:hidden"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-sm">
              <span className="hidden text-ink-muted sm:inline">TalentIQ</span>
              <span className="hidden text-ink-muted/60 sm:inline">/</span>
              <h1 className="truncate font-semibold text-ink">{pageTitle}</h1>
            </div>
            {brief && (
              <Badge tone="indigo" className="hidden md:inline-flex">
                {brief.role} · {brief.location} ({brief.currency})
              </Badge>
            )}
          </div>

          <div className="flex items-center gap-2">
            <form onSubmit={handleQuickRun} className="hidden items-center gap-1.5 md:flex">
              <div className="relative w-64">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted" />
                <Input
                  id="header-quick-scan"
                  name="quick_scan"
                  aria-label="Quick scan role and location"
                  value={quickQuery}
                  onChange={(e) => setQuickQuery(e.target.value)}
                  placeholder="Quick scan: Role, Location..."
                  className="h-8 pl-8 text-xs"
                />
              </div>
              <Button type="submit" size="sm" variant="secondary" disabled={isRunning || quickQuery.trim().length < 2}>
                Run
              </Button>
            </form>

            {brief && (
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  aria-label="Export Markdown brief"
                  onClick={() =>
                    downloadTextFile(
                      "talentiq_brief.md",
                      activeRun?.markdown || "",
                      "text/markdown"
                    )
                  }
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>MD</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  aria-label="Export JSON brief"
                  onClick={() =>
                    downloadTextFile(
                      "talentiq_brief.json",
                      JSON.stringify(brief, null, 2),
                      "application/json"
                    )
                  }
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>JSON</span>
                </Button>
              </div>
            )}

            <button
              type="button"
              onClick={() => setApiKeysModalOpen(true)}
              aria-label="Configure API Keys"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-white px-2.5 text-xs font-medium text-ink shadow-sm transition-colors hover:bg-subtle focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
            >
              <KeyRound className="h-3.5 w-3.5 text-ink-muted" />
              <span className="hidden sm:inline">API Keys</span>
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  hasConfiguredKeys ? "bg-ink" : "border border-zinc-400 bg-transparent"
                )}
              />
            </button>
          </div>
        </header>

        <main className="min-w-0 flex-1 space-y-5 p-4 lg:p-6">
          {runError && <ErrorBanner message={runError} onDismiss={clearRunError} />}
          {isRunning && <LoadingPanel message={runStatusText || "Running analysis…"} />}
          {activeRun?.status === "interrupted" && activeRun.interrupt && !isRunning && (
            <InterruptPanel
              threadId={activeRun.thread_id}
              interrupt={activeRun.interrupt}
              busy={isRunning}
              onResume={(payload) => resumeActiveRun(payload)}
            />
          )}
          <Outlet />
        </main>
      </div>

      <NewRunModal />
      <ApiKeysModal />
    </div>
  );
}

