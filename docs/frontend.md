---
noteId: "393cb710f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ Frontend Documentation (`frontend/`)

The TalentIQ web UI is a single-page application (SPA) built inside `frontend/` using **React 18**, **TypeScript**, **Vite**, **Tailwind CSS**, **Recharts**, **Lucide React**, **React Router v7**, and **TanStack Query v5**.

---

## 1. Visual Design System (Monochrome Black & White)

Tokens are configured in `frontend/tailwind.config.ts`, `frontend/index.html`, and `frontend/src/index.css`:

| Token | Hex | Usage |
| :--- | :--- | :--- |
| `canvas` | `#FAFAFA` | Application background |
| `surface` | `#FFFFFF` | Cards, tables, and modal surfaces |
| `subtle` | `#F4F4F5` | Table headers, secondary panels, segmented tabs |
| `sidebar` | `#09090B` | Fixed left navigation rail & mobile drawer |
| `ink` | `#09090B` / `#3F3F46` / `#71717A` | Primary headings, secondary body copy, muted captions |
| `line` | `#E4E4E7` / `#D4D4D8` | 1px hairline borders & input outlines |
| `accent` | `#111111` / `#27272A` | Primary CTA buttons & focus rings |

- **Typography:** `Inter` UI sans-serif + `JetBrains Mono` monospace (`tabular-nums` enforced across KPI cards, tables, and salary bands).
- **Charts:** All Recharts bar charts render strictly monochrome fills (`#18181B`, `#27272A`, `#52525B`) with `#E4E4E7` gridlines and `#FFFFFF` tooltips.
- **Badges:** High confidence/completed states render solid black (`bg-zinc-900 text-white`), medium states render zinc tint (`bg-zinc-100 text-ink`), and warnings/low confidence use dashed monochrome borders (`border-dashed border-zinc-400`).

---

## 2. Directory Layout (`frontend/`)

```text
frontend/
├── index.html                               # Inter + JetBrains Mono fonts, monochrome body classes
├── package.json                             # Dependencies & build/typecheck scripts
├── tailwind.config.ts                       # Monochrome design tokens
├── tsconfig.json                            # Strict TypeScript (`noUnusedLocals: true`)
├── vite.config.ts                           # Dev server port 5173 + `/api` proxy -> 127.0.0.1:8000
├── vercel.json                              # SPA rewrites (`/((?!assets/|api/).*)` -> `/index.html`)
├── .env.example                             # `VITE_API_BASE_URL` documentation
└── src/
    ├── App.tsx                              # QueryClient + WorkspaceProvider + BrowserRouter routes
    ├── types/api.ts                         # TypeScript interfaces matching FastAPI Pydantic models
    ├── lib/
    │   ├── api.ts                           # Typed fetch client (`VITE_API_BASE_URL` + JSON check)
    │   ├── credentials.ts                   # Browser-only localStorage API key helpers & headers
    │   └── utils.ts                         # `cn()`, `formatMoney()`, `formatCompactNumber()`, export helper
    ├── context/WorkspaceContext.tsx         # Shared run state, preferences, BYOK modal & HITL handlers
    ├── components/
    │   ├── layout/AppLayout.tsx             # Sidebar, mobile drawer, Quick Scan, MD/JSON export, API Keys button
    │   ├── ui/                              # `Badge`, `Button`, `Card`, `Input`, `Select`, `EmptyState`, banners
    │   └── workspace/
    │       ├── ApiKeysModal.tsx             # New-user BYOK onboarding & credential management modal
    │       ├── InterruptPanel.tsx           # Inline HITL #1 (clarification) & HITL #2 (plan review) UI
    │       └── NewRunModal.tsx              # Guided scan launcher with quick query chips
    └── pages/                               # 7 application routes
```

---

## 3. Application Pages & Routes

| Route | Component | Capabilities |
| :--- | :--- | :--- |
| `/` | `DashboardPage` | 4 KPI cards (`Total Jobs`, `Relevant`, `Median Annual Salary`, `Top Skill`), recency Recharts bar chart, market outlook summary, and recent searches table |
| `/jobs` | `JobDiscoveryPage` | Switches across `Active Run`, `Live Search` (`GET /api/jobs/search`), and SQLite/Postgres `Saved` bookmarks; filter by keyword, experience, company, job type, min salary; sort (resets to page 1); row snippet inspector |
| `/intelligence` | `MarketIntelligencePage` | Horizontal skill demand bar chart, demand/screening funnel chart, experience-level bar chart, location distribution, and top hiring employers |
| `/salary` | `SalaryInsightsPage` | Sample sufficiency & FX provenance notice, Min/P25/Median/P75/Max cards, IQR range spread bar, experience-level pay chart, and cross-run role/location comparison |
| `/report` | `AiMarketReportPage` | Hiring outlook header, narrative summary, recommendations, evidence-calibrated insights with supporting posting counts, audit notes, provenance, plus `Report` / `Markdown` / `JSON` viewer and copy/export actions |
| `/saved` | `SavedSearchesPage` | Create/delete workspace-scoped filter presets (`localStorage`), one-click live preset runner, and persisted execution history (`Open` or `Re-run`) |
| `/settings` | `SettingsPage` | Workspace `user_id` switcher (`pattern="[a-zA-Z0-9._\-]{1,64}"` compliant with Chrome `/v` flag), default country (auto-syncs currency), currency, work mode, target postings, and HITL #2 toggle |

---

## 4. State, API Integration & BYOK Flow

### `WorkspaceContext` (`frontend/src/context/WorkspaceContext.tsx`)
- Restores the latest persisted run automatically via `GET /api/runs` + `GET /api/runs/{thread_id}` on load or workspace switch.
- Clears `activeRun`, `runError`, and triggers re-queries cleanly when switching `user_id`.
- Manages `startNewRun()`, `resumeActiveRun()`, and `loadRunThread()`.

### Browser-Only API Keys (`ApiKeysModal` + `credentials.ts`)
- On initial load (after `GET /api/health`), if the browser has no saved `talentiq_api_keys` in `localStorage` and hasn't dismissed the prompt (`talentiq_api_keys_dismissed`), `ApiKeysModal` opens automatically.
- Users enter **Gemini API Key**, **Adzuna App ID**, and **Adzuna App Key**, toggle visibility (`Show keys` / `Hide keys`), clear saved keys, or skip using server defaults when `/api/health` reports `server_keys_configured: true`.
- `api.ts` merges `X-Gemini-Api-Key`, `X-Adzuna-App-Id`, and `X-Adzuna-App-Key` into outgoing requests, resolves `VITE_API_BASE_URL` cleanly, and throws a descriptive error if an unconfigured endpoint returns HTML instead of `application/json`.

---

## 5. Development & Production Commands

```bash
cd frontend
npm install
npm run dev       # Starts Vite on http://localhost:5173 (proxies /api -> 127.0.0.1:8000)
npm run typecheck # Runs tsc --noEmit
npm run build     # Builds production bundle into frontend/dist/
```
