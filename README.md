# TalentIQ (`talentiq-agent`)

**TalentIQ** is a human-in-the-loop (HITL) talent market intelligence agent built with **LangGraph**, **LangChain**, **Google Gemini**, and the **Adzuna Jobs API**. Given a hiring request (such as `"Data Analyst, Bangalore"` or `"Engineer, Texas"`), it gathers live job postings, clarifies ambiguous inputs when needed, analyzes compensation, skills, and employer demand, and generates an evidence-backed **Talent Market Brief** in both **JSON** and **Markdown**.

---

## Key Capabilities

- **Explicit LangGraph `StateGraph` (`TalentIQState`)**: Separates semantic reasoning (Gemini) from quantitative math (deterministic Python) across typed graph nodes and conditional edges.
- **Human-in-the-Loop Interrupts & Checkpointing**:
  - **Clarification Gate (HITL #1)**: Ambiguous requests (e.g., `"Engineer, Texas"`) pause via LangGraph `interrupt()` with 1–3 targeted questions and resume on the same thread via `Command(resume=...)` using `SqliteSaver`. Clear requests (e.g., `"Data Analyst, Bangalore"`) skip the pause automatically.
  - **Search Plan Review (HITL #2, optional)**: Toggleable pre-fetch pause allowing users to inspect or edit `title_variants`, `location`, `max_days_old`, and `target_postings` before querying the live jobs API.
- **Model-Driven `@tool` Calling & Bounded Broadening**: Exposes Adzuna search as a LangChain `@tool` (`search_jobs`) bound via `bind_tools`. If deduplicated volume falls below threshold (`<15`), `broaden_search` relaxes title variants, lookback window, and geography up to **2 retries** before continuing honestly with available supply.
- **Parallel Batch Analysis (`Send` API)**: Chunks large markets (`>200` postings) into `<=40`-posting slices using LangGraph's `Send` API for parallel relevance screening and canonical skill extraction, staying within context limits.
- **Auditable Python Metrics & Salary Normalization**:
  - Three-key deduplication (`id`, canonical URL without tracking parameters, and `(title, company, location)`).
  - Excludes predicted salaries (`salary_is_predicted`) from disclosed compensation stats, ignores non-positive (`<=0`) bounds, annualizes hourly (`×2080`) and monthly (`×12`) figures, converts currencies via reference FX rates, and computes exact `min`, `p25`, `median`, `p75`, `max`, and `disclosure_rate_pct`.
  - Merges skill spelling variants (e.g., `Postgres` / `PostgreSQL`, `PowerBI` / `Power BI`, `JS` / `JavaScript`) and counts each skill **at most once per relevant posting**.
- **Grounded Pydantic Output & Multi-Model Reliability**: Outputs a validated `MarketBrief` via `with_structured_output`, backed by retries and a real Gemini fallback chain (`gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` → `gemini-3.6-flash`), plus deterministic confidence-tag capping in Python.
- **Cross-Run Memory (`LangGraph Store`)**: Persists user preferences (`currency`, `work_mode`) across runs via `PersistentPreferencesStore`.

---

## Architecture

```mermaid
flowchart TD
    START([START]) --> intake[intake_request]
    intake --> assess[assess_request]
    assess -->|ambiguous| clarify["clarify_with_user (interrupt)"]
    assess -->|clear| plan[plan_search]
    clarify -->|"Command(resume=...)"| plan
    plan -->|"require_plan_approval=True"| approve["approve_plan (interrupt)"]
    plan -->|"require_plan_approval=False"| fetch[fetch_postings]
    approve -->|"Command(resume=...)"| fetch
    fetch -->|"too few & retries < 2"| broaden[broaden_search]
    broaden --> fetch
    fetch -->|"enough OR retries >= 2"| prep[prepare_analysis]
    prep -->|"Send() <=40/batch"| batch[analyse_batch]
    batch --> merge[merge_and_compute]
    merge --> write[write_brief]
    write --> prefs[save_preferences]
    prefs --> render[render_outputs]
    render --> END([END])
```

### OOP Node Architecture (7 Deterministic + 6 LLM-Powered)

`TalentIQWorkflow` (`src/talentiq/graph/workflow.py`) wires 13 dedicated `BaseNode` subclasses—one class per file under `src/talentiq/graph/nodes/`—so LLM calls are used only where semantic judgment is needed while state transitions, HITL interrupts, deduplication, salary statistics, and persistence run deterministically in Python:

| Graph Node | OOP Class | File (`src/talentiq/graph/nodes/`) | Execution Mode | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| `intake_request` | `IntakeRequestNode` | [`intake_request.py`](src/talentiq/graph/nodes/intake_request.py) | Deterministic Python | Loads saved user preferences (`currency`, `work_mode`) from `PersistentPreferencesStore` |
| `assess_request` | `AssessRequestNode` | [`assess_request.py`](src/talentiq/graph/nodes/assess_request.py) | LLM (`LLMGateway.structured`) | Evaluates role/location clarity into `ClarificationAssessment` & Adzuna country code |
| `clarify_with_user` | `ClarifyWithUserNode` | [`clarify_with_user.py`](src/talentiq/graph/nodes/clarify_with_user.py) | Deterministic Python (HITL #1) | Pauses via LangGraph `interrupt()` with 1–3 clarifying questions and logs answers |
| `plan_search` | `PlanSearchNode` | [`plan_search.py`](src/talentiq/graph/nodes/plan_search.py) | LLM (`LLMGateway.structured`) | Produces typed `SearchPlan` (title variants, geography, lookback, target count, currency) |
| `approve_plan` | `ApprovePlanNode` | [`approve_plan.py`](src/talentiq/graph/nodes/approve_plan.py) | Deterministic Python (HITL #2) | Optional pre-fetch `interrupt()` allowing users to review or override `SearchPlan` |
| `fetch_postings` | `FetchPostingsNode` | [`fetch_postings.py`](src/talentiq/graph/nodes/fetch_postings.py) | LLM + `@tool` (`AdzunaClient`) | Calls `@tool search_jobs` via `LLMGateway.with_tools()` and deduplicates via `PostingDeduplicator` |
| `broaden_search` | `BroadenSearchNode` | [`broaden_search.py`](src/talentiq/graph/nodes/broaden_search.py) | LLM (`LLMGateway.structured`) | Relaxes title variants, lookback window, and location when supply `< 15` (max 2 retries) |
| `prepare_analysis` | `PrepareAnalysisNode` | [`prepare_analysis.py`](src/talentiq/graph/nodes/prepare_analysis.py) | Deterministic Python | Records search-scarcity caveats before `GraphRouter.dispatch_batches()` fan-out |
| `analyse_batch` | `AnalyseBatchNode` | [`analyse_batch.py`](src/talentiq/graph/nodes/analyse_batch.py) | LLM (`LLMGateway.structured`) | Parallel `Send()` worker (`<=40` postings/batch) for relevance filtering & canonical skills |
| `merge_and_compute` | `MergeAndComputeNode` | [`merge_and_compute.py`](src/talentiq/graph/nodes/merge_and_compute.py) | Deterministic Python | Aggregates batches, normalizes pay (`SalaryAnalyzer`), and ranks skills (`MarketAggregator`) |
| `write_brief` | `WriteBriefNode` | [`write_brief.py`](src/talentiq/graph/nodes/write_brief.py) | LLM (`LLMGateway.structured`) | Synthesizes `BriefNarrative` & enforces Python confidence-tag bounds into `MarketBrief` |
| `save_preferences` | `SavePreferencesNode` | [`save_preferences.py`](src/talentiq/graph/nodes/save_preferences.py) | Deterministic Python | Persists `currency` and `work_mode` defaults to `LangGraph Store` |
| `render_outputs` | `RenderOutputsNode` | [`render_outputs.py`](src/talentiq/graph/nodes/render_outputs.py) | Deterministic Python | Formats validated `MarketBrief` JSON into Markdown via `BriefFormatter` |

### Confidence Tag Thresholds

| Confidence Tag   | Demand / Skills / Competition                 | Disclosed Compensation (Non-Predicted) |
| :--------------- | :-------------------------------------------- | :------------------------------------- |
| **High**   | `>= 30` relevant postings                   | `>= 15` postings with disclosed pay  |
| **Medium** | `10–29` relevant postings                  | `5–14` postings with disclosed pay  |
| **Low**    | `< 10` relevant postings (directional only) | `< 5` postings with disclosed pay    |

---

## Setup & Installation

### Prerequisites

- **Python**: `3.11` – `3.13`
- **Package Manager**: [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- **API Keys**:
  - A **Google Gemini API key**
  - Free **Adzuna Jobs API** credentials (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`) from [developer.adzuna.com](https://developer.adzuna.com/)

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/NISHAKAR06/talentiq-agent.git
cd talentiq-agent

# Option A: uv (recommended)
uv sync

# Option B: standard pip
python -m venv .venv
pip install -r requirements.txt
pip install -e .
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
```

Update `.env` with your credentials (`.env` is gitignored and must never be committed):

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_PRIMARY_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite
GEMINI_TERTIARY_MODEL=gemini-3.6-flash

ADZUNA_APP_ID=your_adzuna_app_id_here
ADZUNA_APP_KEY=your_adzuna_app_key_here

TALENTIQ_DB_PATH=data/talentiq.db
```

---

## Usage

### Interactive CLI

```bash
# Clear request (skips clarifying pause)
uv run talentiq "Data Analyst, Bangalore"

# Ambiguous request (triggers Step 2 HITL pause)
uv run talentiq "Engineer, Texas"

# Optional flags: pre-fetch plan approval, target currency, work mode, and artifact export
uv run talentiq "Engineer, Texas" --approve-plan --currency USD --work-mode hybrid --output-dir samples/my_run
```

### Minimal Prototype Web UI (FastAPI)

Start the local server:

```bash
uv run uvicorn talentiq.web.app:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser. The prototype demo UI supports:

- Quick-example chips (`Data Analyst, Bangalore` and `Engineer, Texas`)
- Inline handling of both LangGraph `interrupt()` pauses (Clarify Scope & Search Plan Review)
- Workspace profile indicator backed by `LangGraph Store`
- `Brief Report`, `Markdown`, and `JSON Data` views with `.md`/`.json` export

| Method   | Endpoint                         | Description                                                         |
| :------- | :------------------------------- | :------------------------------------------------------------------ |
| `GET`  | `/`                            | Serves the prototype demo UI                                        |
| `GET`  | `/api/health`                  | Health check (`{"status": "ok"}`)                                 |
| `GET`  | `/api/preferences/{user_id}`   | Reads saved `LangGraph Store` preferences                         |
| `POST` | `/api/runs`                    | Starts a new graph thread; returns `interrupted` or `completed` |
| `POST` | `/api/runs/{thread_id}/resume` | Resumes a paused thread with `Command(resume=...)`                |

---

## Testing & Sample Outputs

Run the full test suite (`17` unit, resilience, routing, and live Gemini/Adzuna integration tests):

```bash
uv run pytest -v
```

| Test Suite                          | Coverage                                                                                                                    |
| :---------------------------------- | :-------------------------------------------------------------------------------------------------------------------------- |
| `tests/test_salary_and_dedupe.py` | 3-key deduplication, hourly/monthly/zero-bound salary math, predicted-pay exclusion, once-per-posting skill merging         |
| `tests/test_graph_routing.py`     | Conditional edges, `>200`-posting `Send()` batching, 0-posting skip routing, `PersistentPreferencesStore` round-trips |
| `tests/test_api_resilience.py`    | Adzuna HTTP 429 retry recovery, timeout error handling, unsupported country codes, 215-posting aggregation, vague answers   |
| `tests/test_live_integration.py`  | FastAPI endpoints + live Gemini & Adzuna runs (clear flow, HITL interrupt/resume, niche broadening `<=2` retries)         |

### Included Sample Runs (`samples/`)

- [`samples/clear_data_analyst_bangalore/`](samples/clear_data_analyst_bangalore/): `"Data Analyst, Bangalore"` — skips clarification (`questions_asked: []`), analyzes 62 relevant live postings in `INR`.
- [`samples/ambiguous_engineer_texas/`](samples/ambiguous_engineer_texas/): `"Engineer, Texas"` — triggers Step 2 `interrupt()`, captures clarifying Q&A, resumes via `Command(resume=...)`, analyzes 93 relevant live postings in `USD`.

---

## Project Structure

```text
talentiq-agent/
├── .env.example                          # Environment variable template (Gemini + Adzuna + SQLite path)
├── .gitignore                            # Excludes .env, .venv/, data/, *.db, and local artifacts
├── pyproject.toml                        # Package metadata, dependencies, CLI entrypoints (talentiq.cli.runner:main)
├── requirements.txt                      # Pinned runtime dependencies for pip users
├── uv.lock                               # Locked dependency graph for uv
├── README.md
├── docs/
│   └── writeup.md                        # 1-page architecture, HITL, failure modes, and roadmap notes
├── samples/
│   ├── clear_data_analyst_bangalore/     # Clear flow sample ("Data Analyst, Bangalore")
│   │   ├── brief.json
│   │   ├── brief.md
│   │   └── transcript.md
│   └── ambiguous_engineer_texas/         # Ambiguous HITL sample ("Engineer, Texas")
│       ├── brief.json
│       ├── brief.md
│       └── transcript.md
├── src/talentiq/
│   ├── __init__.py                       # Package exports (MarketBrief, TalentIQWorkflow, build_talentiq_graph)
│   ├── core/                             # Configuration, typed schemas, state reducers, and persistent memory
│   │   ├── __init__.py
│   │   ├── config.py                     # Settings, LLMGateway (multi-model Gemini fallback), FX & country maps
│   │   ├── schemas.py                    # Pydantic schemas (ClarificationAssessment, SearchPlan, MarketBrief)
│   │   ├── state.py                      # TypedDict TalentIQState & BatchWorkerState
│   │   └── store.py                      # PersistentPreferencesStore (LangGraph BaseStore)
│   ├── services/                         # External API client & deterministic domain analytics
│   │   ├── __init__.py
│   │   ├── adzuna_client.py              # AdzunaClient & @tool search_jobs with tenacity retries
│   │   ├── deduper.py                    # PostingDeduplicator (ID / canonical URL / fingerprint)
│   │   ├── salary_analyzer.py            # SalaryAnalyzer (period & FX normalization, median & P25-P75 IQR)
│   │   └── market_aggregator.py          # MarketAggregator (batch merge, skill aliases, confidence rules)
│   ├── prompts/                          # Centralized system prompt templates
│   │   ├── __init__.py
│   │   └── templates.py                  # PromptTemplates for the 6 LLM-powered nodes
│   ├── graph/                            # OOP LangGraph orchestration, routing, and modular nodes
│   │   ├── __init__.py
│   │   ├── router.py                     # GraphRouter (conditional routing & Send() batch dispatcher)
│   │   ├── workflow.py                   # TalentIQWorkflow (SqliteSaver + PersistentPreferencesStore)
│   │   └── nodes/                        # One dedicated BaseNode class per file (7 deterministic + 6 LLM)
│   │       ├── __init__.py
│   │       ├── base.py                   # BaseNode shared Store helper & interface
│   │       ├── intake_request.py         # IntakeRequestNode (deterministic)
│   │       ├── assess_request.py         # AssessRequestNode (LLM structured)
│   │       ├── clarify_with_user.py      # ClarifyWithUserNode (deterministic HITL #1 interrupt)
│   │       ├── plan_search.py            # PlanSearchNode (LLM structured)
│   │       ├── approve_plan.py           # ApprovePlanNode (deterministic HITL #2 interrupt)
│   │       ├── fetch_postings.py         # FetchPostingsNode (LLM tool-calling + dedupe)
│   │       ├── broaden_search.py         # BroadenSearchNode (LLM structured retry plan)
│   │       ├── prepare_analysis.py       # PrepareAnalysisNode (deterministic scarcity caveat)
│   │       ├── analyse_batch.py          # AnalyseBatchNode (LLM structured parallel Send worker)
│   │       ├── merge_and_compute.py      # MergeAndComputeNode (deterministic math & aggregation)
│   │       ├── write_brief.py            # WriteBriefNode (LLM narrative + confidence clamping)
│   │       ├── save_preferences.py       # SavePreferencesNode (deterministic Store write)
│   │       └── render_outputs.py         # RenderOutputsNode (deterministic Markdown render)
│   ├── formatters/                       # Output rendering layer
│   │   ├── __init__.py
│   │   └── markdown.py                   # BriefFormatter (MarketBrief -> Markdown report)
│   ├── cli/                              # Interactive terminal interface
│   │   ├── __init__.py
│   │   └── runner.py                     # TalentIQCLI interactive HITL runner & artifact exporter
│   └── web/                              # Prototype FastAPI backend & browser UI
│       ├── __init__.py
│       ├── app.py                        # TalentIQWebServer (FastAPI routes + LangGraph lifecycle)
│       └── static/
│           └── index.html                # Minimal prototype demo UI
└── tests/
    ├── test_api_resilience.py
    ├── test_graph_routing.py
    ├── test_live_integration.py
    └── test_salary_and_dedupe.py
```

---

## Known Limitations

- **Snippet-Truncated Job Descriptions**: Adzuna search responses return truncated descriptions (~500 characters), which can undercount technical skills mentioned only later in full job posts.
- **Pay Disclosure Bias**: Compensation percentiles exclude Adzuna-predicted estimates (`RawPosting.salary_is_predicted = True` / Adzuna flag `"1"`) and non-positive (`<= 0`) bounds, so markets with low employer pay transparency yield `Medium` or `Low` compensation confidence.
- **Static FX, Currency Coverage & Period Heuristics**: Hourly/monthly-to-annual normalization (`SalaryAnalyzer._annualize_value`) uses currency-specific cutoff heuristics (e.g., daily contractor rates can be misclassified), values outside `$2k–$2M` USD annual equivalent are dropped as outliers, and cross-currency conversion uses the static `USD_EXCHANGE_RATES` table across 13 currencies (all logged in `RunNotes.assumptions`).
- **Pre-Relevance Volume Gate**: `GraphRouter.route_after_fetch` evaluates deduplicated raw posting volume (`< min(15, target_postings)`) before `AnalyseBatchNode` runs LLM relevance screening, so if an initial search returns `>= 15` noisy/off-target listings, `broaden_search` does not re-trigger even if relevant count ends up low.
- **Supported Adzuna Markets**: Searches target the 19 country codes in `COUNTRY_CURRENCY` (`in`, `us`, `gb`, `ca`, `au`, `de`, `fr`, `nl`, `at`, `be`, `ch`, `es`, `it`, `pl`, `nz`, `sg`, `za`, `br`, `mx`); unsupported countries return a graceful `RunNotes.api_errors` entry rather than falling back to fabricated data.
- **Synchronous Execution in Prototype Web UI**: In the FastAPI prototype demo (`POST /api/runs` and `POST /api/runs/{thread_id}/resume`), `graph.invoke(...)` blocks until completion or `interrupt()` rather than streaming node-by-node progress via SSE.
- **Free-Tier Gemini Rate Limits**: Tight RPM quotas on certain Gemini Flash models (`5` RPM on `gemini-3.6-flash`) are mitigated by defaulting to `gemini-3.5-flash-lite` with retries and automatic failover to `gemini-3.1-flash-lite` and `gemini-3.6-flash`, though heavy parallel `Send()` fan-outs can still hit upstream rate limits under burst traffic.
