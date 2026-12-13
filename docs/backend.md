---
noteId: "38ed3780f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ Backend Documentation (`backend/`)

The TalentIQ backend is a modular, object-oriented Python application built with **FastAPI**, **LangGraph**, **LangChain**, **Google Gemini**, **Pydantic v2**, and **httpx**, serving both a REST API and an interactive CLI.

---

## 1. Directory Layout (`backend/`)

```text
backend/
├── main.py                              # Vercel zero-config FastAPI ASGI entrypoint (`app`)
├── vercel.json                          # Vercel function execution config (`maxDuration: 60`)
├── .vercelignore                        # Excludes .venv/, .env, data/, tests/, and caches
├── Dockerfile                           # Non-root Python 3.12-slim container
├── pyproject.toml                       # Dependencies, CLI entrypoints, pytest markers, Ruff
├── requirements.txt                     # Pinned production requirements (`uv export`)
├── uv.lock                              # Reproducible dependency lockfile
├── .env.example                         # Environment template
├── src/talentiq/
│   ├── core/
│   │   ├── config.py                    # Settings, FX/country tables, LLMGateway
│   │   ├── logging.py                   # SecretRedactingFilter + JSON/text log formatting
│   │   ├── schemas.py                   # Pydantic domain schemas & LLM output contracts
│   │   ├── state.py                     # TalentIQState & BatchWorkerState TypedDicts
│   │   └── store.py                     # PostgreSQL/SQLite pool & RunHistoryStore/SavedJobStore
│   ├── services/
│   │   ├── adzuna_client.py             # Adzuna Jobs API HTTP client with retries & validation
│   │   ├── deduper.py                   # 3-tier job posting deduplication
│   │   ├── salary_analyzer.py           # Period/FX salary normalization, IQR & segments
│   │   └── market_aggregator.py         # Deterministic skill, recency & employer aggregation
│   ├── prompts/
│   │   └── templates.py                 # PromptTemplates for Gemini nodes
│   ├── graph/
│   │   ├── workflow.py                  # TalentIQWorkflow compiling 13 nodes + checkpointer/store
│   │   ├── router.py                    # GraphRouter conditional edges & Send() fan-out
│   │   └── nodes/                       # 13 OOP node classes (1 class per file)
│   ├── formatters/
│   │   └── markdown.py                  # BriefFormatter producing Markdown reports
│   ├── cli/
│   │   └── runner.py                    # TalentIQCLI (`talentiq` / `talentiq-agent`)
│   └── web/
│       ├── app.py                       # TalentIQWebServer FastAPI routes & middleware
│       └── static/index.html            # Legacy standalone static fallback HTML
└── tests/
    ├── conftest.py                      # Isolates offline pytest runs from live .env DATABASE_URL
    ├── api/
    │   ├── test_api_security.py         # API validation, BYOK headers, CORS, Postgres/Vercel tests
    │   └── test_live_integration.py     # Live-marked tests (`-m live`) + offline health check
    ├── evals/
    │   └── test_brief_quality_evals.py  # Fixture-backed groundedness & calibration evals
    ├── fixtures/adzuna/
    │   ├── malformed_batch_response.json
    │   └── sample_search_response.json
    ├── graph/
    │   ├── test_graph_routing.py        # Router edges, Send() batching, SQLite recovery tests
    │   └── test_workflow_offline.py     # Mocked end-to-end HITL & error-isolation workflow tests
    └── unit/
        ├── test_api_resilience.py       # Adzuna resilience, normalization & calibration tests
        └── test_salary_and_dedupe.py    # Salary math, FX overrides, deduplication tests
```

---

## 2. FastAPI REST API (`backend/src/talentiq/web/app.py`)

`TalentIQWebServer` initializes the workflow, checkpointer, store, `RunHistoryStore`, and `SavedJobStore`, configures CORS (`localhost`/`127.0.0.1`, `*.vercel.app` regex, and `TALENTIQ_CORS_ORIGINS`), and registers the following routes:

| Method | Path | Request / Query | Response / Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | — | Returns API JSON (`{"service": "TalentIQ API", ...}`) when `VERCEL` is set, built `frontend/dist/index.html`, or static fallback |
| `GET` | `/api/health` | — | Returns `status`, active `database` (`postgres` or `sqlite`), `server_keys_configured`, `supported_countries`, and `country_currency` |
| `GET` | `/api/runs` | `?user_id=...&limit=30` | Lists persisted run summaries from `RunHistoryStore` ordered by `updated_at DESC` |
| `POST` | `/api/runs` | `StartRunRequest` | Starts a new LangGraph thread; returns `interrupted` or `completed` (`brief`, `markdown`, `postings`) |
| `GET` | `/api/runs/{thread_id}` | Path `thread_id` | Reads persisted LangGraph checkpoint state and active interrupts (`404` if missing) |
| `POST` | `/api/runs/{thread_id}/resume` | `ResumeRunRequest` | Resumes an interrupted HITL thread via `Command(resume=payload)` and updates `RunHistoryStore` |
| `GET` | `/api/preferences/{user_id}` | Validated `user_id` | Reads user defaults from `LangGraph Store` (`("preferences", user_id)`, `"defaults"`) |
| `PUT` | `/api/preferences/{user_id}` | `UpdatePreferencesRequest` | Saves user currency, country, work mode, approval preference, and target posting count |
| `GET` | `/api/jobs/search` | `?query=&location=&country=&max_days_old=&page=&results_per_page=` | Executes direct deduplicated Adzuna search without running Gemini synthesis |
| `GET` | `/api/saved-jobs/{user_id}` | Validated `user_id` | Lists bookmarked `SavedPosting` records ordered by `saved_at DESC` |
| `POST` | `/api/saved-jobs/{user_id}` | `SaveJobRequest` | Bookmarks a `SavedPosting` preserving `experience_level`, `skills`, and relevance metadata |
| `DELETE` | `/api/saved-jobs/{user_id}/{posting_id}` | Path IDs | Deletes a saved job bookmark |

### Request Validation & Error Handling
- `StartRunRequest`, `ResumeRunRequest`, `UpdatePreferencesRequest`, and `SaveJobRequest` use `ConfigDict(extra="forbid")`.
- `user_id` is validated against `^[a-zA-Z0-9._-]{1,64}$` (`validate_user_id`); invalid IDs return HTTP `422`.
- Missing Gemini/Adzuna credentials return HTTP `400` via `_ensure_credentials()` so the client UI can open the API Keys modal cleanly.
- Unexpected LangGraph execution errors are logged with an opaque `error_id` (`uuid4().hex[:8]`) and return HTTP `500` without leaking tracebacks or secrets.

### Per-Request BYOK Headers
`TalentIQWebServer._effective_settings(request)` accepts optional HTTPS headers:
- `X-Gemini-Api-Key`
- `X-Adzuna-App-Id`
- `X-Adzuna-App-Key`

When present, they are registered with `register_redacted_secrets()` (so `SecretRedactingFilter` masks them in logs), copied into a request-scoped `Settings` instance, and executed against a request-scoped workflow compiled with the shared checkpointer and Store—never mutated globally or persisted to any database.

---

## 3. Core Services (`backend/src/talentiq/services/`)

### `AdzunaClient` (`adzuna_client.py`)
- Calls `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` via `httpx.Client` with `tenacity` retries on HTTP `429`, `5xx`, timeouts, and transport failures.
- Validates country codes against `COUNTRY_CURRENCY` (19 supported markets).
- `normalize_posting()` validates each listing individually, skipping missing IDs/titles, rejecting negative salaries, coercing `salary_is_predicted` flags (`"1"`/`true`), and extracting company, location, and URL safely so one bad record never crashes a batch.

### `PostingDeduplicator` (`deduper.py`)
Removes duplicate listings using three cascading keys:
1. Exact `(country_code, id)`
2. Normalized canonical `redirect_url` (scheme/host/path without query noise)
3. Normalized `(title, company, location)` fingerprint

### `SalaryAnalyzer` (`salary_analyzer.py`)
- Excludes predicted salaries (`salary_is_predicted == True`) and non-positive bounds (`<= 0`).
- Annualizes hourly (`<= 250` -> `× 2080`) and monthly (`<= 25000` for non-INR or regional monthly heuristics -> `× 12`) figures.
- Converts across currencies using `Settings.get_exchange_rates()` (`DEFAULT_USD_EXCHANGE_RATES` static reference snapshot or `TALENTIQ_FX_RATES` JSON overrides).
- Computes `min`, `p25`, `median`, `p75`, `max`, `disclosure_rate_pct`, `sample_size_status` (`none`, `insufficient` `< 5`, `moderate` `5–14`, `sufficient` `>= 15`), and title-based experience segmentation (`Entry / Junior`, `Mid-Level`, `Senior / Lead`, `Unspecified`).

### `MarketAggregator` (`market_aggregator.py`)
- Filters batch annotations (`is_relevant == True`), tracks recency buckets (`<= 7 days`, `8–30 days`, `> 30 days`, `unknown`), aggregates top employers, counts canonical skills **once per posting** (`SKILL_ALIASES`), and assembles `MarketMetrics`.

---

## 4. Configuration & Running (`backend/.env.example`)

```bash
cd backend
uv sync --locked
uv run uvicorn talentiq.web.app:app --reload --port 8000
```

Run tests and linting:
```bash
cd backend
uv run ruff check src tests main.py
uv run pytest -v          # 35 offline mocked & eval tests
uv run pytest -v -m live  # 3 live Gemini/Adzuna integration tests
```
