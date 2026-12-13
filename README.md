# TalentIQ (`talentiq-agent`)

**TalentIQ** is a human-in-the-loop (HITL) talent market intelligence agent built with **LangGraph**, **LangChain**, **FastAPI**, **Google Gemini**, and the **Adzuna Jobs API**. Given a hiring request (such as `"Data Analyst, Bangalore"` or `"Engineer, Texas"`), it clarifies ambiguous requirements when needed, gathers live job postings via tool calling, performs deterministic compensation and skill analysis, and outputs an evidence-backed **Talent Market Brief** in **JSON** and **Markdown**.

For a full engineering deep-dive covering architecture decisions, LangGraph state mechanics, security controls, database persistence, and design trade-offs, see [`docs/writeup.md`](docs/writeup.md) alongside [`docs/architecture.md`](docs/architecture.md), [`docs/backend.md`](docs/backend.md), [`docs/database.md`](docs/database.md), [`docs/frontend.md`](docs/frontend.md), [`docs/agent.md`](docs/agent.md), [`docs/events.md`](docs/events.md), [`docs/schema.sql`](docs/schema.sql), and [`docs/writeup.txt`](docs/writeup.txt).

---

## 1. Project Overview

Hiring managers and recruiters often spend hours manually sampling job boards to answer core planning questions: *How competitive is this role? What salary band is realistic? Which skills actually lead employer demand?*

TalentIQ automates that workflow while keeping humans in control at high-leverage decision points and preventing LLM hallucination on quantitative metrics:

- Semantic tasks (clarity check, search query planning, batch relevance filtering, executive narrative) run through **Google Gemini** with strict **Pydantic** structured outputs.
- Quantitative and stateful operations (deduplication, period/FX salary normalization, experience-level segmentation, percentile math, skill frequency counting, confidence-tag capping, HITL pauses, and checkpoint persistence) run deterministically in Python.

---

## 2. Architecture

```mermaid
flowchart TD
    UI["React SaaS App (frontend/src/) / CLI"] --> API["FastAPI Server (backend/src/talentiq/web/app.py)"]
    API --> WF["TalentIQWorkflow (PostgresSaver/SqliteSaver + Store + RunHistory + SavedJobs)"]

    WF --> START([START]) --> intake["IntakeRequestNode (deterministic)"]
    intake --> assess["AssessRequestNode (Gemini structured)"]
    assess -->|ambiguous| clarify["ClarifyWithUserNode (HITL #1 interrupt)"]
    assess -->|clear| plan["PlanSearchNode (Gemini structured)"]
    clarify -->|"Command(resume=...)"| plan
    plan -->|"require_plan_approval=True"| approve["ApprovePlanNode (HITL #2 interrupt)"]
    plan -->|"require_plan_approval=False"| fetch["FetchPostingsNode (Gemini @tool search_jobs)"]
    approve -->|"Approved / Edited"| fetch
    approve -->|"Rejected"| merge["MergeAndComputeNode (deterministic math)"]
    fetch -->|"raw < 15 & retries < 2"| broaden["BroadenSearchNode (Gemini structured)"]
    broaden --> fetch
    fetch -->|"raw >= 15 OR retries >= 2"| prep["PrepareAnalysisNode (deterministic)"]
    prep -->|"Send() <=40/batch"| batch["AnalyseBatchNode (Gemini worker)"]
    prep -->|"0 postings"| merge
    batch --> merge
    merge --> write["WriteBriefNode (Gemini + confidence clamping)"]
    write --> prefs["SavePreferencesNode (LangGraph Store)"]
    prefs --> render["RenderOutputsNode (BriefFormatter)"]
    render --> END([END])
```

---

## 3. Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Orchestration** | LangGraph (`StateGraph`, `interrupt`, `Command`, `Send`, `PostgresSaver`/`SqliteSaver`, `BaseStore`) | Stateful workflow, HITL checkpointing, parallel map-reduce workers, cross-run preference memory |
| **LLM & Schemas** | LangChain (`langchain-google-genai`), Google Gemini 3.x, Pydantic v2 | Multi-model structured outputs (`with_structured_output`), retry/fallback chains, tool calling (`@tool`) |
| **External Data** | Adzuna Jobs API via `httpx` + `tenacity` | Live job posting search with exponential backoff on HTTP 429/5xx/timeouts |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS, Recharts, Lucide, React Router, TanStack Query | Monochrome black-and-white (`#09090B` / `#FAFAFA`) B2B analytics UI + browser BYOK `ApiKeysModal` across 7 pages (`Dashboard`, `Job Discovery`, `Market Intelligence`, `Salary Insights`, `AI Market Report`, `Saved Searches`, `Settings`) |
| **Backend & Validation** | FastAPI, Uvicorn, Pydantic, `psycopg` | Typed REST endpoints, strict request validation, sanitized error responses, PostgreSQL (`DATABASE_URL`) or SQLite persistence, and SPA serving |
| **CLI & Formatting** | Rich, `argparse`, custom `BriefFormatter` | Interactive terminal runner, sample exporter, structured JSON + Markdown rendering |
| **Quality & CI** | `pytest`, `ruff`, Docker, GitHub Actions | Offline mocked & eval test suite (`35` tests across `api/`, `evals/`, `graph/`, `unit/`), marked live integration tests (`3` tests), automated lint/test CI |

---

## 4. Workflow Explanation

1. **Intake & Memory Load (`intake_request`)**: Normalizes input fields and reads prior user preferences (`preferred_currency`, `default_work_mode`) from `PersistentPreferencesStore`.
2. **Clarity Assessment & HITL #1 (`assess_request` → `clarify_with_user`)**: Gemini checks whether both role specialization and geography are specific enough. Ambiguous inputs pause via `interrupt()` with 1–3 questions and resume on the same thread via `Command(resume=...)`. Clear inputs skip clarification.
3. **Search Planning & HITL #2 (`plan_search` → `approve_plan`)**: Gemini creates a typed `SearchPlan` (1–4 title variants, location, `country_code`, lookback days, target count). When `require_plan_approval=True`, execution pauses so the user can approve, edit, or **reject** the plan. Rejected plans short-circuit directly to `merge_and_compute` without hitting external APIs.
4. **Tool-Driven Fetch & Bounded Broadening (`fetch_postings` ↔ `broaden_search`)**: Gemini invokes `@tool search_jobs` (`AdzunaClient`), which validates records individually, deduplicates across ID / canonical URL / `(title, company, location)`, and tracks API errors. If deduplicated volume is `< min(15, target_postings)`, `broaden_search` relaxes queries up to **2 retries**.
5. **Parallel Map-Reduce (`prepare_analysis` → `Send("analyse_batch")` → `merge_and_compute`)**: `GraphRouter.dispatch_batches()` chunks postings into `<=40`-item slices processed in parallel. Python then merges annotations, filters irrelevant roles, deduplicates skills once per posting (`SKILL_ALIASES`), normalizes pay (`SalaryAnalyzer`), computes sample sufficiency & experience segments, and prepares exact `MarketMetrics`.
6. **Grounded Brief & Output (`write_brief` → `save_preferences` → `render_outputs`)**: Gemini writes the executive summary and recommendations anchored to `MarketMetrics`, Python clamps `supporting_postings` and confidence tags (`High` / `Medium` / `Low`) without inflating zero evidence, preferences are saved to `Store`, and `BriefFormatter` produces client-ready Markdown alongside JSON `MarketBrief` + `DataProvenance`.

---

## 5. LangGraph Node Descriptions (`backend/src/talentiq/graph/nodes/`)

| Graph Node | OOP Class | File | Execution Mode | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| `intake_request` | `IntakeRequestNode` | [`intake_request.py`](backend/src/talentiq/graph/nodes/intake_request.py) | Deterministic Python | Loads saved user currency & work mode from `PersistentPreferencesStore` |
| `assess_request` | `AssessRequestNode` | [`assess_request.py`](backend/src/talentiq/graph/nodes/assess_request.py) | LLM (`LLMGateway.structured`) | Evaluates clarity into `ClarificationAssessment` with fallback pause on LLM failure |
| `clarify_with_user` | `ClarifyWithUserNode` | [`clarify_with_user.py`](backend/src/talentiq/graph/nodes/clarify_with_user.py) | Deterministic Python (HITL #1) | Pauses via `interrupt()`, normalizes user answers, logs vague answers |
| `plan_search` | `PlanSearchNode` | [`plan_search.py`](backend/src/talentiq/graph/nodes/plan_search.py) | LLM (`LLMGateway.structured`) | Generates typed `SearchPlan` and applies user currency overrides |
| `approve_plan` | `ApprovePlanNode` | [`approve_plan.py`](backend/src/talentiq/graph/nodes/approve_plan.py) | Deterministic Python (HITL #2) | Optional pre-fetch pause supporting approval, edits, or rejection (`approved: false`) |
| `fetch_postings` | `FetchPostingsNode` | [`fetch_postings.py`](backend/src/talentiq/graph/nodes/fetch_postings.py) | LLM + `@tool` (`AdzunaClient`) | Binds `search_jobs` via `with_tools()`, guards args, deduplicates via `PostingDeduplicator` |
| `broaden_search` | `BroadenSearchNode` | [`broaden_search.py`](backend/src/talentiq/graph/nodes/broaden_search.py) | LLM (`LLMGateway.structured`) | Relaxes title variants, lookback window, and geography (max 2 retries) |
| `prepare_analysis` | `PrepareAnalysisNode` | [`prepare_analysis.py`](backend/src/talentiq/graph/nodes/prepare_analysis.py) | Deterministic Python | Logs limited-supply assumption when 2 retries finish below threshold |
| `analyse_batch` | `AnalyseBatchNode` | [`analyse_batch.py`](backend/src/talentiq/graph/nodes/analyse_batch.py) | LLM (`LLMGateway.structured`) | Parallel `Send()` worker (`<=40`/batch) isolating failures cleanly via `api_errors` |
| `merge_and_compute` | `MergeAndComputeNode` | [`merge_and_compute.py`](backend/src/talentiq/graph/nodes/merge_and_compute.py) | Deterministic Python | Runs `MarketAggregator` & `SalaryAnalyzer` (IQR, experience segments, FX/period math) |
| `write_brief` | `WriteBriefNode` | [`write_brief.py`](backend/src/talentiq/graph/nodes/write_brief.py) | LLM (`LLMGateway.structured`) | Synthesizes `BriefNarrative`, clamps confidence/counts, provides non-fabricated fallback |
| `save_preferences` | `SavePreferencesNode` | [`save_preferences.py`](backend/src/talentiq/graph/nodes/save_preferences.py) | Deterministic Python | Writes resolved `currency` & `work_mode` to `LangGraph Store` |
| `render_outputs` | `RenderOutputsNode` | [`render_outputs.py`](backend/src/talentiq/graph/nodes/render_outputs.py) | Deterministic Python | Renders validated `MarketBrief` + `DataProvenance` to Markdown via `BriefFormatter` |

### Confidence Tag Thresholds

| Confidence Tag | Demand / Skills / Competition | Disclosed Compensation (Non-Predicted) |
| :--- | :--- | :--- |
| **High** | `>= 30` relevant postings | `>= 15` postings with disclosed pay |
| **Medium** | `10–29` relevant postings | `5–14` postings with disclosed pay |
| **Low** | `< 10` relevant postings (directional only) | `< 5` postings with disclosed pay (`insufficient` sample) |

---

## 6. API Documentation (`backend/src/talentiq/web/app.py`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | — | Returns API JSON on `VERCEL`, else serves built `frontend/dist/index.html` or static fallback |
| `GET` | `/api/health` | — | Liveness check (`database`: `postgres`\|`sqlite`, `server_keys_configured`) + country/currency map |
| `GET` | `/api/runs` | — | Lists persisted run history summaries (`user_id`, `limit`) |
| `POST` | `/api/runs` | Starts a new graph thread (`X-Gemini-Api-Key` / `X-Adzuna-App-*` headers supported); returns `interrupted` or `completed` |
| `GET` | `/api/runs/{thread_id}` | Inspects thread state (`404` if not found) |
| `POST` | `/api/runs/{thread_id}/resume` | Resumes a paused HITL thread with `Command(resume=payload)` |
| `GET` | `/api/preferences/{user_id}` | Reads saved `LangGraph Store` defaults for a validated `user_id` |
| `PUT` | `/api/preferences/{user_id}` | Updates saved user preferences (`preferred_currency`, `default_country_code`, work mode, target count) |
| `GET` | `/api/jobs/search` | Direct deduplicated live Adzuna job search for the Job Discovery page |
| `GET` / `POST` / `DELETE` | `/api/saved-jobs/{user_id}` | Reads, bookmarks, or removes saved postings (`SavedPosting`, preserving `experience_level` & `skills`) in PostgreSQL or SQLite |

When `DATABASE_URL` is configured (e.g. Neon PostgreSQL), `PostgresSaver`, `PostgresStore`, `RunHistoryStore`, and `SavedJobStore` share a `psycopg_pool` (`prepare_threshold=0`). Locally without `DATABASE_URL`, SQLite splits LangGraph checkpoints (`data/talentiq.db`) from workspace history/saved jobs (`data/workspace.db`) using WAL mode, `busy_timeout=10000`, and `open_healthy_sqlite()` recovery.

**Example `POST /api/runs` Request:**

```json
{
  "request": "Python Backend Engineer, Bangalore",
  "work_mode": "hybrid",
  "currency": "INR",
  "require_plan_approval": true
}
```

---

## 7. Environment Setup

Inside `backend/`, copy `.env.example` to `.env` (`.env` is gitignored and must never be committed):

```bash
cd backend
cp .env.example .env
```

```env
# Required for live Gemini + Adzuna runs
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_PRIMARY_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite
GEMINI_TERTIARY_MODEL=gemini-3.6-flash

ADZUNA_APP_ID=your_adzuna_app_id_here
ADZUNA_APP_KEY=your_adzuna_app_key_here

# Optional Persistence, CORS & Compensation Settings
TALENTIQ_DB_PATH=data/talentiq.db
# DATABASE_URL=postgresql://user:password@ep-example-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require
TALENTIQ_LOG_LEVEL=INFO
TALENTIQ_LOG_JSON=false
# TALENTIQ_FX_RATES={"INR":84.5,"EUR":0.93}
# TALENTIQ_CORS_ORIGINS=https://your-custom-domain.com
```

---

## 8. Installation Instructions

Prerequisites: **Python 3.11–3.13**, **Node.js 20+**, and [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`.

```bash
git clone https://github.com/NISHAKAR06/talentiq-agent.git
cd talentiq-agent

# 1. Backend setup (recommended: uv)
cd backend
uv sync

# Option B for backend: standard pip
python -m venv .venv
pip install -r requirements.txt
pip install -e .

# 2. Frontend setup (React + Vite + Tailwind)
cd ../frontend
npm install
```

---

## 9. Running Locally

### Backend API Server

```bash
cd backend
uv run uvicorn talentiq.web.app:app --reload --port 8000
```

### React Frontend (Dev Mode with `/api` Proxy)

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173` during development (Vite proxies `/api` to `http://127.0.0.1:8000`), or run `npm run build` in `frontend/` and open `http://127.0.0.1:8000` directly from FastAPI. The application provides 7 pages: **Dashboard**, **Job Discovery**, **Market Intelligence**, **Salary Insights**, **AI Market Report**, **Saved Searches**, and **Settings**, plus inline HITL clarification and search-plan approval/edit/rejection controls.

### Interactive CLI

```bash
cd backend
uv run talentiq "Data Analyst, Bangalore"
uv run talentiq "Engineer, Texas" --approve-plan --currency USD --work-mode hybrid --output-dir ../samples/my_run
```

---

## 10. Running Tests & Linting

By default, `pytest` runs only the **offline** mocked suite (`addopts = "-m 'not live'"` in `backend/pyproject.toml`) so CI and local reviewers need zero external API keys:

```bash
# Backend offline unit, validation, resilience, eval, and workflow test suite (35 tests) + Ruff lint
cd backend
uv run ruff check src tests main.py
uv run pytest -v

# Live Gemini + Adzuna integration tests (requires real .env keys)
uv run pytest -v -m live

# Frontend TypeScript check + production Vite build
cd ../frontend
npm run build
```

| Test Suite | Scope |
| :--- | :--- |
| [`backend/tests/api/test_api_security.py`](backend/tests/api/test_api_security.py) | `422` payload validation (`extra="forbid"`, currency, `user_id`), BYOK `X-*` headers, `PUT /api/preferences`, `/api/runs`, `/api/saved-jobs`, `404`, sanitized `500`, `SecretRedactingFilter` |
| [`backend/tests/api/test_live_integration.py`](backend/tests/api/test_live_integration.py) | Offline FastAPI health/UI check + `3` `@pytest.mark.live` real Gemini/Adzuna runs |
| [`backend/tests/evals/test_brief_quality_evals.py`](backend/tests/evals/test_brief_quality_evals.py) | Offline groundedness, deduplication, predicted-pay exclusion, and confidence calibration evals using `backend/tests/fixtures/adzuna/` |
| [`backend/tests/graph/test_workflow_offline.py`](backend/tests/graph/test_workflow_offline.py) | Offline mocked end-to-end LangGraph runs: clear flow + `Send()` partial failure isolation, HITL clarify + plan edit, HITL plan rejection, API/LLM fallback |
| [`backend/tests/graph/test_graph_routing.py`](backend/tests/graph/test_graph_routing.py) | Conditional edges (including `route_after_approve`), `>200` `Send()` batching, `0`-posting route, `PersistentPreferencesStore`, `open_healthy_sqlite()` |
| [`backend/tests/unit/test_api_resilience.py`](backend/tests/unit/test_api_resilience.py) | Adzuna 429 retries, timeouts, malformed postings/JSON skipped cleanly, `WriteBriefNode.calibrate_insights()` zero-evidence regression suite, `>200`-posting aggregation, vague answers |
| [`backend/tests/unit/test_salary_and_dedupe.py`](backend/tests/unit/test_salary_and_dedupe.py) | 3-key deduplication, hourly/monthly/zero-bound math, predicted-salary exclusion, `<5` sample validation, experience segmentation, configurable FX overrides, once-per-posting skill merging |

---

## 11. Security & Deployment Notes

### Security Controls
- **Strict Payload Validation**: `StartRunRequest` and `ResumeRunRequest` use Pydantic `ConfigDict(extra="forbid")`, regex-checked `user_id` (`^[a-zA-Z0-9._-]{1,64}$`), bounded request lengths, and 3-letter ISO currency validation.
- **BYOK Request Isolation & Secret Hygiene**: Secrets stay in gitignored `.env`, use `Field(repr=False)` in `Settings`, and browser-supplied `X-Gemini-Api-Key` / `X-Adzuna-App-*` HTTPS headers are scoped per request and scrubbed via `SecretRedactingFilter` (never saved to PostgreSQL/SQLite). HTTP `500` handlers return only an opaque `error_id` reference.
- **Open Access Model**: Endpoints do not enforce login/OAuth tokens so local and BYOK deployments work seamlessly; place behind an authenticating reverse proxy or add OAuth2/JWT before hosting private multi-tenant accounts.

### Vercel (Separate Backend & Frontend Projects — No Docker Used)

Vercel deploys `backend/` and `frontend/` directly using its managed Python and Node runtimes (Vercel **does not** use `backend/Dockerfile`):

1. **Backend Project (`Root Directory = backend`):**
   - Uses [`backend/main.py`](backend/main.py), [`backend/vercel.json`](backend/vercel.json) (`maxDuration: 60` via zero-config FastAPI detection), [`backend/.vercelignore`](backend/.vercelignore), and [`backend/requirements.txt`](backend/requirements.txt).
   - Set environment variables in Vercel: `DATABASE_URL` (Neon / Supabase PostgreSQL), plus optional `GEMINI_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` (leave these 3 unset for strict visitor BYOK mode), `TALENTIQ_LOG_JSON=true`, and optional `TALENTIQ_CORS_ORIGINS`.
   - When `DATABASE_URL` is configured, `PostgresSaver`, `PostgresStore`, `RunHistoryStore`, and `SavedJobStore` all persist to PostgreSQL over a shared `psycopg_pool` (`prepare_threshold=0` for Neon PgBouncer poolers). If `DATABASE_URL` is omitted on Vercel, `Settings` falls back to ephemeral `/tmp/talentiq_data/talentiq.db`.
2. **Frontend Project (`Root Directory = frontend`):**
   - Uses [`frontend/vercel.json`](frontend/vercel.json) (Vite build + SPA rewrite `/((?!assets/|api/).*)` -> `/index.html`) and [`frontend/.env.example`](frontend/.env.example).
   - Set `VITE_API_BASE_URL` in Vercel (Config) to your deployed backend URL (for example `https://talentiq-backend.vercel.app`, no trailing slash) and redeploy.

### Docker (For Container Hosts / Local Containers)

Build and run with your `.env` file:

```bash
docker build -t talentiq-agent:latest ./backend
docker run --rm -p 8000:8000 --env-file backend/.env -v talentiq_data:/app/data talentiq-agent:latest
```

The container runs under a non-root `talentiq` user, persists SQLite checkpoints and preferences under `/app/data`, and includes a `HEALTHCHECK` against `/api/health`.

### GitHub Actions CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs `uv sync --locked`, `uv run ruff check src tests`, and the offline `uv run pytest -v` suite on pushes and pull requests to `main`.

---

## 12. Project Structure

```text
talentiq-agent/
├── .github/workflows/ci.yml              # Automated backend Ruff/pytest + frontend build CI
├── .gitignore                            # Excludes .env, .venv/, node_modules/, dist/, *.tsbuildinfo, data/, *.db, *.pdf
├── README.md                             # Project documentation
├── docs/
│   ├── agent.md                          # 13-node LangGraph state, router & calibration spec
│   ├── architecture.md                   # End-to-end system architecture & Mermaid diagrams
│   ├── backend.md                        # FastAPI routes, BYOK headers & service docs
│   ├── database.md                       # Neon PostgreSQL & SQLite/JSON persistence design
│   ├── demo_script.md                    # Walkthrough script
│   ├── events.md                         # HTTP outcomes, HITL interrupts & audit logging
│   ├── frontend.md                       # Monochrome React SPA, 7 pages & BYOK flow
│   ├── schema.sql                        # PostgreSQL/SQLite schema definitions
│   ├── writeup.md                        # Comprehensive 22-section engineering write-up
│   └── writeup.txt                       # Plain-text engineering summary
├── samples/
│   ├── clear_data_analyst_bangalore/     # Clear CLI run (brief.json, brief.md, transcript.md)
│   └── ambiguous_engineer_texas/         # Ambiguous HITL CLI run (brief.json, brief.md, transcript.md)
├── backend/
│   ├── .dockerignore
│   ├── .env.example                      # Environment variable template
│   ├── .vercelignore                     # Excludes local .venv, caches, tests & SQLite data on Vercel
│   ├── Dockerfile                        # Non-root Python 3.12-slim container (not used by Vercel)
│   ├── main.py                           # Vercel FastAPI ASGI entrypoint
│   ├── vercel.json                       # Vercel backend maxDuration configuration
│   ├── pyproject.toml                    # Backend dependencies, CLI scripts, pytest markers, Ruff
│   ├── requirements.txt                  # Pinned runtime dependencies
│   ├── uv.lock                           # Locked backend dependency graph
│   ├── src/talentiq/
│   │   ├── core/                         # config, logging, schemas, state, PostgreSQL/SQLite stores
│   │   ├── services/                     # AdzunaClient, PostingDeduplicator, SalaryAnalyzer, MarketAggregator
│   │   ├── prompts/                      # PromptTemplates
│   │   ├── graph/                        # GraphRouter, TalentIQWorkflow, 13 modular node files
│   │   ├── formatters/                   # BriefFormatter
│   │   ├── cli/                          # TalentIQCLI
│   │   └── web/                          # TalentIQWebServer (FastAPI REST API + SPA fallback)
│   └── tests/
│       ├── conftest.py                   # Isolates offline tests from live .env DATABASE_URL
│       ├── api/                          # Security, BYOK, Vercel & live-marked API tests
│       ├── evals/                        # Fixture-backed groundedness & calibration evals
│       ├── fixtures/adzuna/              # Static offline Adzuna JSON payloads
│       ├── graph/                        # Routing, Send() batching & mocked workflow tests
│       └── unit/                         # Resilience, salary math & deduplication tests
└── frontend/
    ├── .env.example                      # VITE_API_BASE_URL for separate Vercel frontend deploys
    ├── README.md                         # Frontend setup, design tokens & Vercel guide
    ├── vercel.json                       # Vercel Vite SPA rewrite (`/((?!assets/|api/).*)`)
    ├── index.html                        # Inter + JetBrains Mono fonts, monochrome body classes
    ├── package.json                      # React 18, TypeScript, Vite, Tailwind, Recharts, Router, TanStack Query
    ├── package-lock.json                 # Locked npm dependency tree
    ├── postcss.config.js
    ├── tailwind.config.ts                # Monochrome black-and-white tokens (#FAFAFA, #09090B, #E4E4E7)
    ├── tsconfig.json
    ├── vite.config.ts                    # Dev proxy for /api -> http://127.0.0.1:8000
    └── src/
        ├── App.tsx                       # Root router & providers
        ├── main.tsx
        ├── index.css
        ├── vite-env.d.ts                 # Vite env types (VITE_API_BASE_URL)
        ├── types/api.ts                  # Typed contracts matching FastAPI/Pydantic schemas
        ├── lib/                          # api.ts, credentials.ts (BYOK localStorage), utils.ts
        ├── context/WorkspaceContext.tsx  # Shared run state, preferences, BYOK modal & HITL resume
        ├── components/                   # ui/, AppLayout, ApiKeysModal, InterruptPanel, NewRunModal
        └── pages/                        # Dashboard, JobDiscovery, MarketIntelligence, SalaryInsights, AiMarketReport, SavedSearches, Settings
```

---

## 13. Known Limitations

- **Snippet-Truncated Job Descriptions**: Adzuna search responses return truncated descriptions (~500 characters), which can undercount skills listed later in full job descriptions.
- **Pay Disclosure Bias**: Compensation percentiles exclude Adzuna-predicted salaries (`RawPosting.salary_is_predicted = True`) and non-positive (`<= 0`) bounds; disclosed counts `< 5` are marked `sample_size_status = "insufficient"` and flagged as directional only.
- **Static FX Reference Default & Heuristic Annualization**: Unless `TALENTIQ_FX_RATES` is configured, cross-currency normalization uses `DEFAULT_USD_EXCHANGE_RATES`, and `SalaryAnalyzer._annualize_value()` uses numeric cutoff heuristics (day-rate contractor pay can be misclassified).
- **Pre-Relevance Raw Volume Gate**: `GraphRouter.route_after_fetch()` checks deduplicated raw count (`< min(15, target_postings)`) before `AnalyseBatchNode` runs LLM relevance screening, so `>= 15` noisy raw postings do not trigger `broaden_search`.
- **SQLite Default Without `DATABASE_URL`**: When `DATABASE_URL` is unset, `SqliteSaver` and `PersistentPreferencesStore` target single-node deployments (and `/tmp` on Vercel); production multi-replica or serverless deployments should configure PostgreSQL (`DATABASE_URL`).
- **Synchronous Web Execution**: `POST /api/runs` and `POST /api/runs/{thread_id}/resume` wait for `graph.invoke(...)` rather than streaming node-by-node updates over SSE.
- **Supported Adzuna Markets & Free-Tier Gemini Quotas**: Searches support the 19 configured country codes in `COUNTRY_CURRENCY`, and parallel `Send()` bursts remain subject to upstream Gemini/Adzuna rate limits.
