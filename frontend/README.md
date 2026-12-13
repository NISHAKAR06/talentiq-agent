---
noteId: "f7283940f70d11f1985a79868454ac47"
tags: []

---

# TalentIQ Frontend (`frontend/`)

React + TypeScript single-page application for **TalentIQ**, providing a black-and-white B2B job market analytics interface connected to the FastAPI + LangGraph backend.

---

## 1. Tech Stack

- **Framework & Tooling:** React 18, TypeScript (`strict`, `noUnusedLocals`), Vite 6
- **Styling:** Tailwind CSS 3 (pure monochrome `#FAFAFA` / `#FFFFFF` / `#09090B` / `#E4E4E7` palette, `Inter` + `JetBrains Mono` fonts, `tabular-nums`)
- **State & Routing:** React Router v7, TanStack Query v5, `WorkspaceContext`
- **Charts & Icons:** Recharts, Lucide React

---

## 2. Folder Structure

```text
frontend/
├── .env.example                             # Optional VITE_API_BASE_URL configuration template
├── vercel.json                              # Vercel Vite build + SPA rewrite (`/((?!assets/|api/).*)`)
├── index.html                               # Fonts, title, monochrome body classes
├── package.json                             # Dependencies and npm scripts
├── package-lock.json                        # Locked dependency tree
├── postcss.config.js
├── tailwind.config.ts                       # Monochrome black-and-white theme tokens
├── tsconfig.json                            # TypeScript compiler configuration
├── vite.config.ts                           # Dev server (port 5173) + `/api` proxy -> 127.0.0.1:8000
└── src/
    ├── App.tsx                              # QueryClient, WorkspaceProvider, and 7 routes
    ├── main.tsx                             # React DOM entrypoint
    ├── index.css                            # Tailwind layers & `.tabular-nums`
    ├── vite-env.d.ts                        # Vite env declarations (`VITE_API_BASE_URL`)
    ├── types/api.ts                         # TypeScript contracts matching FastAPI schemas
    ├── lib/
    │   ├── api.ts                           # Typed fetch client with BYOK headers & non-JSON guard
    │   ├── credentials.ts                   # Browser localStorage API key helpers
    │   └── utils.ts                         # Formatting & file download helpers
    ├── context/
    │   └── WorkspaceContext.tsx             # Active run, run history, preferences, HITL & BYOK modal state
    ├── components/
    │   ├── layout/AppLayout.tsx             # Monochrome sidebar, mobile drawer, Quick Scan, MD/JSON export, API Keys trigger
    │   ├── ui/                              # `Badge`, `Button`, `Card`, `Input`, `Select`, `EmptyState`, banners
    │   └── workspace/
    │       ├── ApiKeysModal.tsx             # New-visitor Bring-Your-Own-Keys modal
    │       ├── InterruptPanel.tsx           # Inline HITL #1 clarification & HITL #2 SearchPlan edit/approve/reject
    │       └── NewRunModal.tsx              # Guided Market Scan launcher
    └── pages/
        ├── DashboardPage.tsx                # `/` — KPI cards, posting recency chart, market outlook, recent runs
        ├── JobDiscoveryPage.tsx             # `/jobs` — Active Run / Live Search / Saved tabs, filters, sort, pagination
        ├── MarketIntelligencePage.tsx       # `/intelligence` — Skill demand, funnel, experience, locations, employers
        ├── SalaryInsightsPage.tsx           # `/salary` — Disclosed vs. excluded stats, IQR range, experience pay chart
        ├── AiMarketReportPage.tsx           # `/report` — Findings, calibrated evidence counts, Markdown/JSON viewer & export
        ├── SavedSearchesPage.tsx            # `/saved` — Saved filter presets + executed run history
        └── SettingsPage.tsx                 # `/settings` — Workspace `user_id`, country, currency, work mode, HITL toggle
```

---

## 3. Environment Variables

Copy `.env.example` if overriding the API origin locally:

```env
# Leave empty in local development (Vite proxies `/api/*` to `http://127.0.0.1:8000`)
# Set in Vercel to your deployed FastAPI backend URL (no trailing slash):
VITE_API_BASE_URL=
```

### Browser API Credentials (`ApiKeysModal`)
On first visit with empty browser storage (`talentiq_api_keys`), the **Configure API Keys** modal opens automatically so users can enter:
- **Gemini API Key** (`X-Gemini-Api-Key`)
- **Adzuna App ID** (`X-Adzuna-App-Id`)
- **Adzuna App Key** (`X-Adzuna-App-Key`)

Keys remain only in browser `localStorage`, travel per request via HTTPS headers, and are never stored in PostgreSQL/SQLite. If the backend reports `server_keys_configured: true` on `GET /api/health`, users may optionally skip to use server-configured credentials.

---

## 4. Local Development

Prerequisites: **Node.js 20+** and the FastAPI backend running on port `8000`.

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` automatically to `http://127.0.0.1:8000` (configured in `vite.config.ts`).

### Verification Commands

```bash
cd frontend
npm run typecheck   # tsc --noEmit
npm run build       # tsc -b && vite build -> outputs into frontend/dist/
npm run preview     # Preview built dist/ bundle locally
```

---

## 5. Deploying Independently on Vercel

1. Create a Vercel project with **Root Directory** set to `frontend`.
2. Vercel auto-detects Vite using `vercel.json` (`buildCommand: npm run build`, `outputDirectory: dist`, SPA rewrite `/((?!assets/|api/).*)` → `/index.html`).
3. Under **Settings → Environment Variables**, add:
   - **Name:** `VITE_API_BASE_URL`
   - **Value:** `https://<your-deployed-backend>.vercel.app` *(exact backend URL, no trailing `/` — set as **Config**; Vite embeds `VITE_*` variables into the bundle at build time)*
4. Trigger a **Redeploy** (with Build Cache disabled) whenever `VITE_API_BASE_URL` changes.
