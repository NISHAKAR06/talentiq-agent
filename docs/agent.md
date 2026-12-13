---
noteId: "39517790f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ Agent Specification (LangGraph & Gemini)

TalentIQ uses a **13-node LangGraph `StateGraph`** (`TalentIQWorkflow` in `backend/src/talentiq/graph/workflow.py`) to separate qualitative reasoning (**6 LLM-powered nodes**) from deterministic validation, math, and human checkpoints (**7 Python nodes**).

---

## 1. Shared Graph State (`backend/src/talentiq/core/state.py`)

### `TalentIQState`
| Field | Reducer | Role |
| :--- | :--- | :--- |
| `user_id`, `raw_request`, `role`, `location`, `country_code`, `seniority`, `work_mode`, `currency`, `require_plan_approval` | Replace | Intake parameters & user preferences |
| `is_clear`, `clarifying_questions` | Replace | Clarity decision & 1–3 questions for HITL #1 |
| `clarifying_answers` | `_merge_dicts` | Maps question -> user response across `Command(resume=...)` |
| `search_plan`, `plan_approved`, `retry_count` | Replace | Draft/approved `SearchPlan` and retry counter (`<= 2`) |
| `broadening_history` | `operator.add` | Cumulative log of relaxed search rounds |
| `raw_postings_count`, `raw_postings`, `total_api_reported_openings` | Replace | Raw count, deduplicated `RawPosting` list, and API total openings |
| `api_errors`, `assumptions` | `operator.add` | Non-fatal API/LLM errors and audit caveats appended across nodes & parallel branches |
| `batch_annotations` | `operator.add` | Combined `PostingAnnotation` outputs from parallel `Send()` workers |
| `computed_metrics` | Replace | Exact Python-calculated `MarketMetrics` object |
| `market_brief`, `brief_markdown` | Replace | Validated `MarketBrief` object & Markdown string |

### `BatchWorkerState`
Worker payload passed via `Send("analyse_batch", ...)`: `role`, `location`, `seniority`, `work_mode`, `batch_index`, `total_batches`, and a `<= 40`-item slice of `postings`.

---

## 2. LLM Gateway (`backend/src/talentiq/core/config.py`)

`LLMGateway` configures `ChatGoogleGenerativeAI` with automatic retry + multi-model fallback across:
1. `gemini-3.5-flash-lite` (`GEMINI_PRIMARY_MODEL`)
2. `gemini-3.1-flash-lite` (`GEMINI_FALLBACK_MODEL`)
3. `gemini-3.6-flash` (`GEMINI_TERTIARY_MODEL`)

- **`structured(schema)`:** Chains `.with_structured_output(schema)` -> `_validate_structured_output(schema)` (rejecting `None`/empty responses) -> `.with_retry(stop_after_attempt=2, wait_exponential_jitter=True)` -> `.with_fallbacks(...)`.
- **`with_tools(tools)`:** Binds `@tool` callables (`search_jobs`) with retry + model fallback.

---

## 3. All 13 Node Classes (`backend/src/talentiq/graph/nodes/`)

| # | Node Name | Class & File | Type | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `intake_request` | `IntakeRequestNode` (`intake_request.py`) | Deterministic | Normalizes fields; reads `preferred_currency` & `default_work_mode` from LangGraph `Store` |
| 2 | `assess_request` | `AssessRequestNode` (`assess_request.py`) | LLM (`ClarificationAssessment`) | Checks if role & geography are specific enough; falls back cleanly to a clarification pause on LLM failure |
| 3 | `clarify_with_user` | `ClarifyWithUserNode` (`clarify_with_user.py`) | Deterministic (HITL #1) | Calls `interrupt({"type": "clarification", ...})`; parses typed answers, extracts currency overrides, logs vague answers |
| 4 | `plan_search` | `PlanSearchNode` (`plan_search.py`) | LLM (`SearchPlan`) | Builds 1–4 title variants, location, `country_code`, `max_days_old`, `target_postings` |
| 5 | `approve_plan` | `ApprovePlanNode` (`approve_plan.py`) | Deterministic (HITL #2) | When `require_plan_approval=True`, calls `interrupt({"type": "plan_approval", ...})`; accepts approval, parameter edits, or rejection (`approved: false`) |
| 6 | `fetch_postings` | `FetchPostingsNode` (`fetch_postings.py`) | LLM `@tool` (`search_jobs`) | Lets Gemini choose `search_jobs` calls bounded by `SearchPlan`; falls back to direct `AdzunaClient` invocation if tool arguments fail; deduplicates with `PostingDeduplicator` |
| 7 | `broaden_search` | `BroadenSearchNode` (`broaden_search.py`) | LLM (`BroadeningProposal`) | Relaxes title variants, lookback window, or geography when volume is low |
| 8 | `prepare_analysis` | `PrepareAnalysisNode` (`prepare_analysis.py`) | Deterministic | Logs low-volume caveat if `raw_postings < 15` after `MAX_SEARCH_RETRIES` |
| 9 | `analyse_batch` | `AnalyseBatchNode` (`analyse_batch.py`) | LLM (`BatchAnalysisResult`) | Parallel `Send()` worker screening relevance (`is_relevant`) and extracting posting skills; isolates batch exceptions into `api_errors` |
| 10 | `merge_and_compute` | `MergeAndComputeNode` (`merge_and_compute.py`) | Deterministic | Invokes `MarketAggregator` & `SalaryAnalyzer` to compute exact KPIs, percentiles, recency, and top employers |
| 11 | `write_brief` | `WriteBriefNode` (`write_brief.py`) | LLM (`BriefNarrative`) | Generates grounded findings/recommendations, runs `calibrate_insights()` clamping confidence tags & `supporting_postings` (`0` preserved), and provides an evidence-only fallback narrative if Gemini fails or plan was rejected |
| 12 | `save_preferences` | `SavePreferencesNode` (`save_preferences.py`) | Deterministic | Persists `preferred_currency`, `default_work_mode`, and `default_country_code` back into LangGraph `Store` |
| 13 | `render_outputs` | `RenderOutputsNode` (`render_outputs.py`) | Deterministic | Renders final `MarketBrief` JSON & Markdown output via `BriefFormatter` |

---

## 4. Conditional Edges (`backend/src/talentiq/graph/router.py`)

```text
START -> intake_request -> assess_request
  assess_request -> clarify_with_user  (when is_clear == False)
                 -> plan_search        (when is_clear == True)
  clarify_with_user -> plan_search
  plan_search    -> approve_plan       (when require_plan_approval == True)
                 -> fetch_postings     (when require_plan_approval == False)
  approve_plan   -> fetch_postings     (when plan_approved == True)
                 -> merge_and_compute  (when plan_approved == False / rejected)
  fetch_postings -> broaden_search     (when len(raw_postings) < min(15, target) and retry_count < 2)
                 -> prepare_analysis   (otherwise)
  broaden_search -> fetch_postings
  prepare_analysis -> Send("analyse_batch", slice<=40) ...  (when raw_postings non-empty)
                   -> merge_and_compute                     (when 0 postings)
  analyse_batch  -> merge_and_compute
  merge_and_compute -> write_brief -> save_preferences -> render_outputs -> END
```

---

## 5. Groundedness & Confidence Calibration

`WriteBriefNode.calibrate_insights()` ensures Gemini never overstates thin evidence:
- **Demand / Skills / Competition:** `High` if `relevant_postings_count >= 30`, `Medium` if `>= 10`, else `Low`.
- **Compensation:** `High` if `disclosed_count >= 15`, `Medium` if `>= 5`, else `Low`.
- **Zero-evidence preservation:** `supporting_postings` is clamped between `0` and the category's real evidence ceiling (`disclosed_count` for compensation, `relevant_postings_count` otherwise); a zero value is preserved rather than silently overwritten with total disclosed count.
