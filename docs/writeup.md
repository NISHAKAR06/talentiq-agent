# TalentIQ (`talentiq-agent`) — Engineering Architecture & Implementation Write-Up

## Table of Contents

- [1. Project Introduction](#1-project-introduction)
- [2. Problem Statement](#2-problem-statement)
- [3. Project Objectives](#3-project-objectives)
- [4. Technology Stack](#4-technology-stack)
- [5. System Architecture](#5-system-architecture)
- [6. Complete Application Workflow](#6-complete-application-workflow)
- [7. LangGraph Implementation — Deep Technical Explanation](#7-langgraph-implementation--deep-technical-explanation)
- [8. AI and LLM Integration](#8-ai-and-llm-integration)
- [9. External API Integration](#9-external-api-integration)
- [10. Salary Analysis Engine](#10-salary-analysis-engine)
- [11. Data Processing and Deduplication](#11-data-processing-and-deduplication)
- [12. Human-in-the-Loop Architecture](#12-human-in-the-loop-architecture)
- [13. Backend API Design](#13-backend-api-design)
- [14. Error Handling and Reliability](#14-error-handling-and-reliability)
- [15. Security](#15-security)
- [16. Testing Strategy](#16-testing-strategy)
- [17. Project Structure](#17-project-structure)
- [18. Real-World Example (Illustrative Walkthrough)](#18-real-world-example-illustrative-walkthrough)
- [19. Technical Challenges and Solutions](#19-technical-challenges-and-solutions)
- [20. Limitations](#20-limitations)
- [21. Future Improvements](#21-future-improvements)
- [22. Conclusion](#22-conclusion)

---

## 1. Project Introduction

**TalentIQ** (`talentiq-agent`) is a human-in-the-loop job-market intelligence agent built in Python using LangGraph, LangChain, FastAPI, Google Gemini, and the Adzuna Jobs API. Given a plain-English hiring request such as `"Data Analyst, Bangalore"` or `"Engineer, Texas"`, the system determines whether the request is specific enough to query directly, pauses for user clarification or optional search-plan approval when needed, gathers live job postings, computes compensation and skill statistics in Python, and generates a structured brief in both JSON (`MarketBrief`) and Markdown.

I built TalentIQ because answering client hiring questions manually—such as competitive job volume, realistic salary bands, and top requested skills—is slow, repetitive, and easy to skew with anecdotal guesses. Unlike a simple job-search wrapper that just dumps raw search hits or passes raw text to an LLM prompt, TalentIQ separates semantic judgment from arithmetic: Gemini handles ambiguous intent, query formulation, batch relevance screening, and concise narrative synthesis, while deterministic Python handles deduplication, pay normalization, experience segmentation, percentile computation, confidence calibration, and checkpoint persistence.

Recruiters, talent acquisition partners, hiring managers, and customer success teams can use the output either as a quick directional brief or as a structured baseline before launching a hiring campaign.

---

## 2. Problem Statement

Traditional job-market research has several recurring friction points:

- **Repeated manual querying**: Teams search multiple job-title variations across regions and lookback windows by hand to avoid missing relevant roles.
- **Scattered and inconsistent compensation formats**: Postings mix hourly rates, monthly salaries, annual figures, zero lower bounds (`0 - 120000`), different currencies, and platform-estimated salaries alongside employer-disclosed numbers.
- **Unreliable AI arithmetic**: Asking an LLM directly to count skills or compute medians across 80–250 job descriptions produces silently wrong counts, hallucinated percentages, or mixed skill aliases (`Postgres` vs. `PostgreSQL`).
- **Context-window exhaustion**: Stuffing hundreds of full job postings into a single prompt degrades extraction accuracy or triggers token-limit failures.
- **Overconfident guesses on ambiguous inputs**: A generic request like `"Engineer, Texas"` spans software, civil, and mechanical engineering across dozens of metros. Guessing silently wastes API quota on the wrong labor market.

TalentIQ addresses these gaps by gating ambiguity with LangGraph `interrupt()`, bounding search expansion to at most 2 retries, processing large posting sets in `<=40`-item parallel `Send()` workers, computing every statistic deterministically in Python, and clamping LLM confidence labels against real posting counts.

---

## 3. Project Objectives

The codebase is organized around five practical engineering goals:

1. **Traceable, non-fabricated metrics**: Every count, percentile, employer ranking, and skill frequency traces back to deduplicated live postings retrieved during the run, with explicit provenance separating raw data, computed stats, and AI narrative.
2. **Interruptible workflows**: Long-running or ambiguous analyses pause cleanly in both CLI and HTTP API sessions via `PostgresSaver` or `SqliteSaver` and resume on the exact `thread_id` via `Command(resume=...)`.
3. **Graceful degradation under dirty external data**: One corrupted posting, HTTP 429 burst, timeout, or LLM worker failure must not discard valid postings or crash the graph.
4. **Thread persistence across requests**: Thread checkpoints are keyed by `thread_id` in PostgreSQL (`DATABASE_URL` / Neon) or SQLite (`SqliteSaver`), allowing interrupted HITL sessions to resume seamlessly across restarts and serverless invocations.
5. **Fast offline testability**: Every routing edge, API validation rule, salary edge case, evaluation invariant, and workflow path can be verified offline with `pytest -v` without live API keys.

---

## 4. Technology Stack

| Component | Package / Tool | Responsibility and Why Chosen |
| :--- | :--- | :--- |
| **Language & Typing** | Python 3.11–3.13, `pydantic`, `pydantic-settings` | Strong runtime schema validation, typed `TypedDict` graph state, environment validation |
| **Agent Orchestration** | `langgraph`, `langgraph-checkpoint-postgres`, `langgraph-checkpoint-sqlite` | Explicit `StateGraph` control, native `interrupt()` / `Command(resume=...)`, `Send()` map-reduce fan-out, PostgreSQL/SQLite checkpoint persistence, and `BaseStore` preference memory |
| **LLM Integration** | `langchain-core`, `langchain-google-genai` (Gemini 3.5/3.1/3.6 Flash family) | Unified `.with_structured_output()` and `.bind_tools()` interfaces with `.with_retry()` and `.with_fallbacks()` across real Gemini models |
| **Jobs Data Client** | `httpx`, `tenacity`, Adzuna Jobs API | Clean synchronous HTTP client with timeouts, automatic exponential backoff on HTTP 429/5xx/network errors, and free-tier global country endpoints |
| **Backend & Web UI** | `fastapi`, `uvicorn`, React 18, TypeScript, Vite, Tailwind, Recharts | Typed REST API with Pydantic validation, per-request BYOK header isolation, and a monochrome black-and-white 7-page SaaS UI |
| **CLI & Formatting** | `rich`, `argparse` | Clean interactive terminal prompts for clarification/approval/rejection pauses and Markdown output |
| **Persistence** | Neon PostgreSQL (`psycopg` / `psycopg_pool`), `sqlite3` WAL, JSON store | `PostgresSaver` / `PostgresStore` + `run_history` / `saved_jobs` in production, with automatic `SqliteSaver` + `workspace.db` + `preferences_store.json` fallback locally |
| **Tooling & Deployment** | `uv`, `pytest`, `ruff`, Docker, GitHub Actions | Reproducible dependency locking, offline/live test separation (`-m 'not live'`), static linting, and non-root container builds |

---

## 5. System Architecture

Requests enter through either the **CLI** (`backend/src/talentiq/cli/runner.py`) or the **FastAPI Web Server** (`backend/src/talentiq/web/app.py`, exported via `backend/main.py` for Vercel). HTTP requests pass through strict Pydantic payload validation before reaching `TalentIQWorkflow` (`backend/src/talentiq/graph/workflow.py`). `TalentIQWorkflow` wires 13 modular `BaseNode` classes (`backend/src/talentiq/graph/nodes/`), `GraphRouter` (`backend/src/talentiq/graph/router.py`), `LLMGateway` (`backend/src/talentiq/core/config.py`), `AdzunaClient` (`backend/src/talentiq/services/adzuna_client.py`), `PostingDeduplicator` (`backend/src/talentiq/services/deduper.py`), `SalaryAnalyzer` (`backend/src/talentiq/services/salary_analyzer.py`), `MarketAggregator` (`backend/src/talentiq/services/market_aggregator.py`), and `BriefFormatter` (`backend/src/talentiq/formatters/markdown.py`).

```mermaid
flowchart LR
    Client["React SPA (`frontend/`) / CLI"]
    API["TalentIQWebServer (`backend/main.py`)"]
    Graph["TalentIQWorkflow (LangGraph StateGraph)"]
    Check["PostgresSaver / SqliteSaver"]
    Store["PostgresStore / PersistentPreferencesStore"]
    Gemini["LLMGateway (Gemini Primary + Fallbacks)"]
    Adzuna["AdzunaClient (@tool search_jobs)"]
    Analytics["PostingDeduplicator + SalaryAnalyzer + MarketAggregator"]

    Client -->|"HTTP / JSON"| API
    Client -->|"Terminal"| Graph
    API --> Graph
    Graph <--> Check
    Graph <--> Store
    Graph --> Gemini
    Graph --> Adzuna
    Graph --> Analytics
```

---

## 6. Complete Application Workflow

1. **User submits request**: Via CLI (`uv run talentiq ...`) or `POST /api/runs` with a free-text `request` plus optional `seniority`, `work_mode`, `currency`, and `require_plan_approval`.
2. **Backend validates the request**: `TalentIQWebServer.start_run()` validates inputs through `StartRunRequest`, generates a unique `thread_id`, and invokes `TalentIQWorkflow`.
3. **Intake loads stored defaults (`intake_request`)**: `IntakeRequestNode` reads saved `preferred_currency` and `default_work_mode` from `PersistentPreferencesStore` for that user if not explicitly provided.
4. **Clarity check (`assess_request`)**: `AssessRequestNode` asks Gemini (`ClarificationAssessment`) whether role and geography are actionable.
5. **Conditional clarification (`clarify_with_user`)**: If `is_clear` is `False`, `GraphRouter.route_after_assess()` routes to `ClarifyWithUserNode`, which pauses via `interrupt()`, saves state in `SqliteSaver`, and resumes on `Command(resume=...)`. Vague answers such as `"anything"` are accepted without looping and logged in `RunNotes.assumptions`.
6. **Search planning (`plan_search`)**: `PlanSearchNode` builds a typed `SearchPlan` (title variants, location, `country_code`, lookback days, target postings, optional currency override).
7. **Optional human plan approval/edit/rejection (`approve_plan`)**: When `require_plan_approval` is `True`, `ApprovePlanNode` pauses via `interrupt()`. Users may approve, edit `SearchPlan` fields, or reject (`{"approved": false}`). Rejection routes straight to `merge_and_compute` without calling Adzuna.
8. **Live job retrieval and deduplication (`fetch_postings`)**: `FetchPostingsNode` gives Gemini the `@tool search_jobs` tool (`AdzunaClient.as_tool()`), caps tool executions (`max_tool_calls=6`), normalizes valid records while skipping malformed items, and deduplicates across 3 keys via `PostingDeduplicator`.
9. **Bounded retry loop (`broaden_search`)**: If deduplicated postings are `< min(15, target_postings)` and `retry_count < 2`, `BroadenSearchNode` relaxes titles, lookback days, or geography and loops back to `fetch_postings`.
10. **Parallel relevance screening & skill extraction (`prepare_analysis` -> `analyse_batch`)**: `GraphRouter.dispatch_batches()` chunks deduplicated postings into `<=40`-posting `Send()` tasks routed to `AnalyseBatchNode`, or skips directly to `merge_and_compute` when there are `0` postings.
11. **Deterministic aggregation & compensation math (`merge_and_compute`)**: `MergeAndComputeNode` calls `MarketAggregator.compute_metrics()` and `SalaryAnalyzer.summarize()`.
12. **Grounded narrative, confidence clamping & persistence (`write_brief` -> `save_preferences` -> `render_outputs`)**: `WriteBriefNode` generates `BriefNarrative` constrained by `MarketMetrics` (or builds a deterministic fallback summary if Gemini fails or plan was rejected), clamps `supporting_postings` and confidence labels, `SavePreferencesNode` writes user defaults to `Store`, and `RenderOutputsNode` renders Markdown with `BriefFormatter`.

---

## 7. LangGraph Implementation — Deep Technical Explanation

### Why LangGraph

A standard linear chain or single ReAct loop struggles with three requirements in this domain: pausing in the middle of execution across separate HTTP requests, enforcing hard loop limits (`<=2` search retries), and dispatching variable numbers of parallel map-reduce workers without overflowing prompt context. LangGraph solves all three natively on top of a typed state schema.

### Shared State (`backend/src/talentiq/core/state.py`)

`TalentIQState` (`TypedDict`) stores the entire graph lifecycle explicitly:

- **Intake & Preferences**: `user_id`, `raw_request`, `role`, `location`, `country_code`, `seniority`, `work_mode`, `currency`, `require_plan_approval`.
- **HITL #1 Clarification**: `is_clear`, `clarifying_questions`, and `clarifying_answers` (using `_merge_dicts` reducer so resume updates merge cleanly).
- **Search & Gathering**: `search_plan`, `plan_approved`, `retry_count`, `broadening_history` (`operator.add`), `raw_postings_count`, `raw_postings`, `total_api_reported_openings`, and `api_errors` (`operator.add`).
- **Map-Reduce Analysis**: `batch_annotations` (`operator.add`) and `computed_metrics`. Parallel workers receive a slim `BatchWorkerState` (`role`, `location`, `seniority`, `work_mode`, `batch_index`, `total_batches`, `postings`).
- **Outputs & Audit**: `market_brief`, `brief_markdown`, and `assumptions` (`operator.add`).

Because parallel `Send("analyse_batch", ...)` branches execute concurrently, `batch_annotations`, `api_errors`, and `assumptions` all use `Annotated[list[...], operator.add]` reducers so worker outputs accumulate without race conditions or overwriting sibling state.

### Workflow Graph (`backend/src/talentiq/graph/workflow.py` & `backend/src/talentiq/graph/router.py`)

```mermaid
flowchart TD
    START([START]) --> intake_request
    intake_request --> assess_request
    assess_request -->|"route_after_assess: !is_clear"| clarify_with_user
    assess_request -->|"route_after_assess: is_clear"| plan_search
    clarify_with_user --> plan_search
    plan_search -->|"route_after_plan: require_plan_approval"| approve_plan
    plan_search -->|"route_after_plan: !require_plan_approval"| fetch_postings
    approve_plan -->|"route_after_approve: plan_approved"| fetch_postings
    approve_plan -->|"route_after_approve: !plan_approved"| merge_and_compute
    fetch_postings -->|"route_after_fetch: len < min & retries < 2"| broaden_search
    broaden_search --> fetch_postings
    fetch_postings -->|"route_after_fetch: enough or retries >= 2"| prepare_analysis
    prepare_analysis -->|"dispatch_batches: postings > 0 (Send <=40)"| analyse_batch
    prepare_analysis -->|"dispatch_batches: postings == 0"| merge_and_compute
    analyse_batch --> merge_and_compute
    merge_and_compute --> write_brief
    write_brief --> save_preferences
    save_preferences --> render_outputs
    render_outputs --> END([END])
```

### Node Responsibilities

Each of the 13 graph nodes inherits from `BaseNode` (`src/talentiq/graph/nodes/base.py`) in its own module under `src/talentiq/graph/nodes/`:

- **Deterministic Python Nodes (7)**: `IntakeRequestNode`, `ClarifyWithUserNode`, `ApprovePlanNode`, `PrepareAnalysisNode`, `MergeAndComputeNode`, `SavePreferencesNode`, `RenderOutputsNode`.
- **LLM-Powered Nodes (6)**: `AssessRequestNode`, `PlanSearchNode`, `FetchPostingsNode`, `BroadenSearchNode`, `AnalyseBatchNode`, `WriteBriefNode`.

Keeping deterministic nodes strictly free of LLM calls lowers latency, avoids rate-limit pressure, and guarantees repeatable math and HITL state transitions.

### Interruption, Rejection, and Resumption

Both `ClarifyWithUserNode` and `ApprovePlanNode` call `langgraph.types.interrupt(payload)`. Because `TalentIQWorkflow` compiles with `SqliteSaver` (`data/talentiq.db`), LangGraph saves the exact node checkpoint under `{"configurable": {"thread_id": thread_id}}`. Even if the FastAPI worker restarts between HTTP requests, calling `POST /api/runs/{thread_id}/resume` with `Command(resume=payload)` picks up cleanly from the interrupted node. When `ApprovePlanNode` receives `{"approved": False}` (or `"reject"` / `"cancel"` / `False`), `route_after_approve()` transitions directly to `merge_and_compute`, and `WriteBriefNode` generates a clear cancellation brief with `0` external API calls.

---

## 8. AI and LLM Integration

`LLMGateway` (`src/talentiq/core/config.py`) builds `ChatGoogleGenerativeAI` instances lazily via `require_gemini_api_key()` with a 45-second request timeout and automatic real-model failover across:

1. `GEMINI_PRIMARY_MODEL` (`gemini-3.5-flash-lite`)
2. `GEMINI_FALLBACK_MODEL` (`gemini-3.1-flash-lite`)
3. `GEMINI_TERTIARY_MODEL` (`gemini-3.6-flash`)

### Structured Outputs and Validation

Every structured Gemini call flows through `LLMGateway.structured(schema)`:

```python
primary = (
    self.build_chat(self._settings.gemini_primary_model, temperature=temperature)
    .with_structured_output(schema)
    .pipe(_validate_structured_output(schema))
    .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
)
```

`_validate_structured_output(schema)` checks that the model did not return `None` and validates it against the Pydantic model before `.with_retry()` runs. If both retries and fallback models still fail at runtime, nodes handle the failure gracefully instead of crashing state:

- `AssessRequestNode` falls back to a safe clarification pause asking for role and location.
- `PlanSearchNode` builds a minimal baseline `SearchPlan`.
- `BroadenSearchNode` increments `retry_count` and widens lookback/location deterministically.
- `AnalyseBatchNode` logs a concise notice into `api_errors` and leaves `batch_annotations` empty for that slice so sibling batches still merge.
- `WriteBriefNode` invokes `_deterministic_fallback_narrative()` using only verified `MarketMetrics` numbers.

### Separating Retrieved Data, Calculated Stats, and AI Interpretation

`MarketBrief` (`src/talentiq/core/schemas.py`) carries an explicit `DataProvenance` block (`retrieved_data`, `calculated_statistics`, `ai_interpretation`), and `BriefFormatter.to_markdown()` labels sections explicitly. Moreover, `WriteBriefNode.calibrate_insights()` enforces evidence bounds deterministically:

- `compensation` insights clamp `eff_count = min(raw_support, metrics.salary.disclosed_count)` — preserving `0` rather than inflating `0` to `disclosed_count`.
- `demand`, `skills`, and `competition` insights clamp `eff_count = min(raw_support, metrics.relevant_postings_count)`.
- Confidence labels (`High` / `Medium` / `Low`) are downgraded automatically if Gemini claims a higher confidence tag than the calibrated `eff_count` justifies.

---

## 9. External API Integration

`AdzunaClient` (`src/talentiq/services/adzuna_client.py`) handles live job retrieval:

- **Endpoint**: `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` with `app_id`, `app_key`, `what`, optional `where`, `results_per_page` (`1..50`), `max_days_old` (`1..180`), and `sort_by=relevance`.
- **Tool Calling Without Context Bloat**: `AdzunaClient.as_tool()` exposes `@tool search_jobs`. When `FetchPostingsNode` runs tool calls, full normalized `RawPosting` records are stored in `TalentIQState["raw_postings"]`, while only a compact summary (`status`, `error`, `total_available`, `returned_count`, `skipped_malformed`, `sample_titles`) returns inside `ToolMessage` to Gemini.
- **Retries and Timeouts**: `_request_page()` uses `httpx.Client(timeout=15.0)` and `@retry` (`tenacity`) on HTTP `429`, `5xx`, `httpx.TimeoutException`, and `httpx.TransportError` up to 3 attempts with exponential backoff (`1s` to `8s`).
- **Defensive Normalization**: `_safe_float()`, `_safe_int()`, and `_safe_str()` reject booleans, `NaN`/`Inf`, negative bounds, non-numeric strings (`"negotiable"`), and unexpected JSON types (e.g., string `company` or non-list `location.area`). `fetch_postings()` wraps each item individually so one corrupt record is logged and skipped without losing valid postings on the same page.

Simplified API request/response example (credentials omitted):

```text
GET https://api.adzuna.com/v1/api/jobs/in/search/1?what=Data+Analyst&where=Bangalore&results_per_page=50&max_days_old=30&sort_by=relevance&app_id=***&app_key=***
```

```json
{
  "count": 211,
  "results": [
    {
      "id": "123456789",
      "title": "Senior Data Analyst",
      "company": { "display_name": "Acme Analytics" },
      "location": { "display_name": "Bangalore", "area": ["India", "Karnataka", "Bangalore"] },
      "salary_min": 1200000,
      "salary_max": 1600000,
      "salary_is_predicted": "0",
      "created": "2026-12-10T10:00:00Z",
      "redirect_url": "https://www.adzuna.in/land/ad/123456789",
      "description": "Requires SQL, Python, and Power BI..."
    }
  ]
}
```

---

## 10. Salary Analysis Engine

`SalaryAnalyzer` (`src/talentiq/services/salary_analyzer.py`) computes every compensation figure deterministically:

1. **Predicted-Pay Exclusion**: Any posting with `salary_is_predicted=True` increments `predicted_excluded_count` and is excluded from disclosed percentiles.
2. **Bound Validation**: Non-finite or `<= 0` bounds (`salary_min <= 0` or `salary_max <= 0`) are ignored cleanly (`zero_bound_cleaned`) rather than pulling down averages or medians. Single-bound disclosures use the valid bound directly; two-bound disclosures use the midpoint.
3. **Period Normalization (`_annualize_value`)**: Converts likely hourly (`* 2080`) and monthly (`* 12`) amounts into annual native currency using currency-tier thresholds (`INR`: `<= 1,500` hourly, `<= 150,000` monthly; `PLN/ZAR/BRL/MXN`: `<= 500` hourly, `<= 40,000` monthly; other currencies like `USD/GBP/EUR`: `<= 300` hourly, `<= 12,000` monthly).
4. **Configurable Currency Conversion**: Uses `Settings.get_exchange_rates()`, merging static reference rates (`DEFAULT_USD_EXCHANGE_RATES` per 1 USD) with optional `TALENTIQ_FX_RATES` JSON overrides, and records whether `fx_rate_source` was `"static_reference"` or `"env_configured"`.
5. **Outlier Screening**: Drops records outside `$2,000 – $2,000,000` USD annual equivalent (`outliers_dropped`). When `disclosed_count >= 8`, checks for extreme Tukey skew beyond `3.0 × IQR` and logs a notice while keeping the median and IQR intact.
6. **Percentiles & Sample-Size Validation**: Linearly interpolates `min_pay`, `p25_pay`, `median_pay`, `p75_pay`, and `max_pay`. Labels `sample_size_status` as `"none"` (`0`), `"insufficient"` (`1–4`), `"moderate"` (`5–14`), or `"sufficient"` (`>= 15`), and explicitly warns in `assumptions` when `< 5` disclosed postings make percentiles directional only.
7. **Experience-Level Segmentation**: Classifies disclosed postings by title keywords (`Entry / Junior`, `Mid-Level`, `Senior / Lead`, `Unspecified`) into `ExperienceSalarySegment` entries showing disclosed count and median (plus P25/P75 when `>= 2` postings exist in that segment).

---

## 11. Data Processing and Deduplication

- **Three-Key Deduplication (`PostingDeduplicator` in `src/talentiq/services/deduper.py`)**: Sequentially removes duplicates across Adzuna `id`, canonicalized `redirect_url` (stripping query tracking tokens via `urllib.parse.urlparse`), and punctuation-normalized `(title, company, location)` fingerprints.
- **Batch Merge & Skill Deduplication (`MarketAggregator` in `src/talentiq/services/market_aggregator.py`)**: Maps `BatchAnalysisOutput` annotations back to deduplicated postings. Postings marked `is_relevant=False` are filtered out; unannotated postings (for example, if a batch worker failed) are retained conservatively and noted in `assumptions`. Skill names are mapped through `SKILL_ALIASES` (so `"Postgres"`, `"psql"`, and `"PostgreSQL"` collapse into `"PostgreSQL"`), stored in a per-posting `set` so each skill counts at most once per posting, and ranked by `share_pct`.

---

## 12. Human-in-the-Loop Architecture

Human oversight prevents wasted searches and ensures search queries match actual recruiting constraints:

1. **Missing-Information Clarification (`ClarifyWithUserNode`)**: Triggered when `is_clear=False` (e.g., `"Engineer, Texas"`). Presents 1–3 targeted questions. Answers are normalized from dicts, lists, or strings and saved via `_merge_dicts`. Empty or vague answers (`"any"`, `"not sure"`, `"skip"`) do not loop endlessly—the node logs an explicit ambiguity assumption and moves forward.
2. **Pre-Fetch Plan Approval, Edit, or Rejection (`ApprovePlanNode`)**: When enabled (`require_plan_approval=True`), pauses after `PlanSearchNode` so the user can inspect `title_variants`, `location`, `max_days_old`, and `target_postings`. Users can approve as-is, modify parameters (validated back into `SearchPlan`), or reject the plan to cancel before any Adzuna HTTP call is made.

---

## 13. Backend API Design (`backend/src/talentiq/web/app.py`)

Verified directly from `TalentIQWebServer._register_routes()`:

| Method | Path | Request Body | Response / Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | — | `200` (API JSON when `VERCEL` is set, else `frontend/dist/index.html` or static fallback) |
| `GET` | `/api/health` | — | `200` `{"status": "ok", "database": "postgres"\|"sqlite", "server_keys_configured": bool, ...}` |
| `GET` | `/api/runs` | Query: `user_id`, `limit` | `200` Persisted run history summaries from `RunHistoryStore` |
| `POST` | `/api/runs` | `StartRunRequest`: `request`, `user_id`, `seniority`, `work_mode`, `currency`, `require_plan_approval` | `200` (`interrupted` or `completed` + `thread_id`, `brief`, `markdown`, `postings`), `400` missing credentials, `422` validation error, `500` opaque `error_id` |
| `GET` | `/api/runs/{thread_id}` | — | `200` Current checkpoint status + serialized `postings`, `404` unknown thread |
| `POST` | `/api/runs/{thread_id}/resume` | `ResumeRunRequest`: `{"payload": ...}` | `200` (`interrupted` or `completed`), `400` missing credentials, `500` opaque `error_id` |
| `GET` | `/api/preferences/{user_id}` | — | `200` Saved preferences for validated `user_id`, `422` invalid `user_id` |
| `PUT` | `/api/preferences/{user_id}` | `UpdatePreferencesRequest` | `200` Persists preferences into `LangGraph Store` (`PostgresStore` or `PersistentPreferencesStore`) |
| `GET` | `/api/jobs/search` | Query: `query`, `location`, `country`, `max_days_old`, `page`, `results_per_page` | `200` Live deduplicated Adzuna postings with deterministic `experience_level` |
| `GET` / `POST` / `DELETE` | `/api/saved-jobs/{user_id}` | `SaveJobRequest` (`SavedPosting`) | `200` PostgreSQL or SQLite-backed saved job bookmarks via `SavedJobStore` |

---

## 14. Error Handling and Reliability

- **Implemented Safeguards**:
  - Tenacity exponential retries on Adzuna 429/5xx/network errors + per-record malformed-item skipping.
  - Gemini `.with_retry()` + non-empty Pydantic validation + 3-model failover (`gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite` -> `gemini-3.6-flash`).
  - Try/except fallback paths in every LLM graph node so failed external/LLM steps record concise notices in `RunNotes.api_errors` instead of corrupting state.
  - Structured logging via `configure_logging()` (`src/talentiq/core/logging.py`) paired with `SecretRedactingFilter` scrubbing configured API keys and `Bearer` headers.
  - Sanitized FastAPI `500` responses returning only a generated `error_id` reference instead of raw tracebacks.
- **Recommended Future Safeguards**: Distributed circuit-breaker metrics and dead-letter persistence for failed background batches.

---

## 15. Security

Verified safeguards implemented in `backend/src/talentiq/web/app.py`, `backend/src/talentiq/core/config.py`, and `backend/src/talentiq/core/logging.py`:

- **Input Validation**: `StartRunRequest`, `ResumeRunRequest`, `UpdatePreferencesRequest`, and `SaveJobRequest` enforce `ConfigDict(extra="forbid")`, strict `user_id` regex (`^[a-zA-Z0-9._-]{1,64}$`), bounded request lengths, and 3-letter ISO currency validation.
- **Secret Hygiene, BYOK Isolation & Error Sanitization**: `Settings` marks `gemini_api_key`, `adzuna_app_*`, and `database_url` with `Field(repr=False)`, `SecretRedactingFilter` scrubs configured and per-request BYOK header keys from log records, browser BYOK credentials stay in `localStorage` and travel per request via HTTPS headers (never saved to PostgreSQL/SQLite), `.env` and `*.pdf` are gitignored, and HTTP `500` responses expose only an opaque `error_id` reference.
- **Access Control Scope**: Endpoints run without login/OAuth tokens so local and public BYOK deployments work seamlessly; multi-tenant private data isolation would require an external OAuth/JWT authentication layer before public exposure.

---

## 16. Testing Strategy

Tests are split cleanly via `pytest` markers (`backend/pyproject.toml`):

- **Offline Suite (`uv run pytest -v`, default `addopts = "-m 'not live'"`)**: Runs **35 tests** completely offline across `backend/tests/api/`, `backend/tests/evals/`, `backend/tests/graph/`, `backend/tests/unit/`, and `backend/tests/fixtures/adzuna/` using `conftest.py` isolation, mocked `httpx.Client` responses, fake LangChain runnables (`RunnableLambda`), and mocked/temp-dir SQLite & Postgres stores.
- **Live Integration Suite (`uv run pytest -v -m live`)**: Runs `3` `@pytest.mark.live` tests in `backend/tests/api/test_live_integration.py` against real Gemini and Adzuna APIs when `.env` credentials are present.
- **Static Linting (`uv run ruff check src tests main.py`)**: Verifies clean imports and code style across `src/`, `tests/`, and `main.py`.

Actual observed offline run result after reorganizing tests: **35 passed, 3 deselected in 7.70s**, with **Ruff exit code 0**.

---

## 17. Project Structure

- `backend/src/talentiq/core/`: `config.py`, `logging.py`, `schemas.py`, `state.py`, `store.py` (`PersistentPreferencesStore`, `RunHistoryStore`, `SavedJobStore`).
- `backend/src/talentiq/services/`: `adzuna_client.py`, `deduper.py`, `salary_analyzer.py`, `market_aggregator.py`.
- `backend/src/talentiq/prompts/`: `templates.py`.
- `backend/src/talentiq/graph/`: `workflow.py`, `router.py`, and `nodes/` (`base.py` + 13 modular node classes).
- `backend/src/talentiq/formatters/`: `markdown.py`.
- `backend/src/talentiq/cli/`: `runner.py`.
- `backend/src/talentiq/web/`: `app.py` (REST API + built React SPA fallback), `static/index.html`.
- `backend/tests/`: Organized offline tests across `api/`, `evals/`, `fixtures/adzuna/`, `graph/`, and `unit/` plus marked live tests (`api/test_live_integration.py`).
- `frontend/`: Monochrome black-and-white React + TypeScript + Vite + Tailwind CSS + Recharts + React Router + TanStack Query SaaS workspace (`Dashboard`, `JobDiscovery`, `MarketIntelligence`, `SalaryInsights`, `AiMarketReport`, `SavedSearches`, `Settings`, plus `ApiKeysModal`).
- `docs/`: Technical documentation suite (`agent.md`, `architecture.md`, `backend.md`, `database.md`, `events.md`, `frontend.md`, `schema.sql`, `writeup.md`, `writeup.txt`).
- `backend/Dockerfile`, `backend/.dockerignore`, `.github/workflows/ci.yml`: Containerization and CI pipeline.

---

## 18. Real-World Example (Illustrative Walkthrough)

Suppose workspace `alice` requests `"Python Backend Engineer, Bangalore"` (note: the walk-through below illustrates expected runtime behavior rather than quoting a captured live run):

1. `POST /api/runs` validates the payload, creates thread `web-...`, and starts `TalentIQWorkflow`.
2. `IntakeRequestNode` checks `Store` under `("preferences", "alice")`. Finding no saved currency yet, it leaves `currency=""`.
3. `AssessRequestNode` parses `role="Python Backend Engineer"`, `location="Bangalore"`, `country_code="in"`, and sets `is_clear=True` (skipping `clarify_with_user`).
4. `PlanSearchNode` builds a `SearchPlan` with variants such as `["Python Backend Engineer", "Backend Software Engineer"]`, `location="Bangalore"`, `country_code="in"`, `currency="INR"`, and `target_postings=60`.
5. If `require_plan_approval=True`, execution pauses at `ApprovePlanNode`; Alice inspects or adjusts the titles and resumes via `POST /api/runs/{thread_id}/resume`.
6. `FetchPostingsNode` lets Gemini invoke `search_jobs` against `api.adzuna.com/v1/api/jobs/in/search/1..2`. `PostingDeduplicator` removes duplicate cross-posted listings.
7. `GraphRouter.dispatch_batches()` fans out chunks of up to 40 postings to parallel `AnalyseBatchNode` workers, which reject irrelevant roles (e.g., Frontend or QA roles) and normalize `"Postgres"` -> `"PostgreSQL"`.
8. `MergeAndComputeNode` computes deterministic metrics: exact `relevant_postings_count`, `SalaryAnalyzer` INR annual statistics (`min`, `p25`, `median`, `p75`, `max`, `sample_size_status`, `ExperienceSalarySegment` breakdown by Junior/Mid/Senior), top hiring companies, and top skills.
9. `WriteBriefNode` synthesizes executive narrative and recommendations grounded strictly to `MarketMetrics`, clamps confidence tags, `SavePreferencesNode` stores `"preferred_currency": "INR"` for `alice`, and `BriefFormatter` renders the final Markdown + JSON response.

---

## 19. Technical Challenges and Solutions

- **Python `from __future__ import annotations` Breaking LangGraph Store Injection**: LangGraph inspects node function signatures at compile time to inject `BaseStore`. With postponed annotations enabled, stringified `BaseStore | None` annotations failed automatic injection. Solving this in `BaseNode.safe_get_store()` (using explicit constructor injection plus `langgraph.config.get_store()` fallback) restored reliable `Store` access across every node.
- **Overclaiming Salary Evidence on `0` Supporting Postings**: `WriteBriefNode.calibrate_insights()` previously used `min(supporting_postings, disclosed_count) or disclosed_count`, which replaced `0` supporting postings with the full disclosed salary count. Removing the `or` fallback and coercing invalid counts safely guarantees `0` stays `0` with `Low` confidence.
- **Context Explosion in Tool Calling & Large Markets**: Returning full job descriptions from `search_jobs` or sending 200+ postings in one prompt exceeded token limits and hurt extraction quality. Returning compact `ToolMessage` summaries (`sample_titles` + counts) while keeping `RawPosting` objects in graph state, combined with `<=40`-item `Send()` batches, resolved both issues.
- **Open Access With Browser BYOK**: The backend supports optional browser-supplied credentials without login/OAuth tokens; multi-tenant private workspaces require an external OAuth2/JWT authentication layer.

---

## 20. Limitations

- **Truncated Job Descriptions**: Adzuna search snippets (~500 characters) omit skills listed near the bottom of long job posts.
- **Employer Pay Disclosure Bias**: Predicted salaries are excluded (`salary_is_predicted=True`), leaving many markets with `< 15` (or `< 5`) disclosed salaries and `Medium`/`Low` compensation confidence.
- **Static FX Defaults and Heuristic Period Detection**: Without `TALENTIQ_FX_RATES` configured, currency conversion uses a static reference snapshot, and daily contractor rates can be misclassified by numeric annualization cutoffs.
- **Pre-Relevance Volume Check**: `route_after_fetch()` evaluates raw deduplicated volume (`< 15`) before relevance screening, so `>= 15` noisy postings will not trigger search broadening.
- **Single-Node SQLite Persistence & Synchronous HTTP**: Local SQLite stores and blocking `graph.invoke()` HTTP handlers are designed for single-instance deployment rather than multi-node horizontal scaling or SSE streaming.

---

## 21. Future Improvements *(Planned / Not Yet Implemented)*

- **Full Job Description Fetching**: Retrieve full posting pages via permitted ATS/publisher APIs to eliminate snippet-truncation bias in skill extraction.
- **Live FX Provider**: Refresh daily FX rates from an external currency endpoint with cached TTL fallback.
- **SSE Progress Streaming & Background Workers**: Stream node transitions over Server-Sent Events and offload large searches to a task queue.
- **OAuth2/JWT User Authentication**: Add external OIDC/OAuth2 identity providers on top of the existing Neon PostgreSQL persistence layer (`PostgresSaver` + `PostgresStore`) for multi-user private accounts.
- **Skill-Gap Comparison & Embedding Deduplication**: Compare target job descriptions against a candidate profile and merge near-duplicate repostings using semantic similarity.

---

## 22. Conclusion

Building TalentIQ reinforced a core engineering lesson for agentic systems: **treat the LLM as a bounded semantic component inside a deterministic software architecture, never as the database or calculator**. Splitting the graph into single-responsibility OOP nodes, validating external APIs and structured model responses defensively, adding dual PostgreSQL/SQLite persistence with per-request BYOK credential isolation, and organizing offline unit, routing, and fixture-backed evaluation tests turned the prototype workflow into a clean, verifiable platform ready for Vercel and container deployment.
