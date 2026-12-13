---
noteId: "4ed595b0f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ System Architecture

TalentIQ is a split-stack **AI Job Market Intelligence Platform** composed of a static React SPA (`frontend/`) and a FastAPI + LangGraph backend (`backend/`) backed by Neon PostgreSQL (or local SQLite + JSON) and external Gemini & Adzuna APIs.

---

## 1. High-Level Deployment & Data Flow

```mermaid
flowchart LR
    Browser["User Browser\n(localStorage: BYOK Keys, Presets)"] -->|HTTPS| CDN["Frontend on Vercel\nReact + Vite + Tailwind + Recharts"]
    CDN -->|"HTTPS JSON + X-Gemini/Adzuna Headers\n(VITE_API_BASE_URL)"| API["Backend on Vercel / Docker\nFastAPI (`backend/main.py`)"]

    API -->|"LangGraph Checkpoints & Store\n(PostgresSaver / PostgresStore)"| Neon[("Neon PostgreSQL\n(`DATABASE_URL` / PgBouncer)")]
    API -->|"Run History & Saved Jobs\n(`RunHistoryStore` / `SavedJobStore`)"| Neon
    API -->|"Local Dev Fallback\n(when DATABASE_URL unset)"| LocalDB[("SQLite WAL + JSON\n`talentiq.db` / `workspace.db`")]

    API -->|"13-Node StateGraph"| LG["TalentIQWorkflow"]
    LG -->|"Structured Outputs & Tool Binding"| Gemini["Google Gemini API\n(3.5-flash-lite -> 3.1 -> 3.6)"]
    LG -->|"Live Job Listings (`@tool search_jobs`)"| Adzuna["Adzuna Jobs API\n(19 Country Markets)"]
```

---

## 2. LangGraph Execution Topology

```mermaid
flowchart TD
    START([START]) --> intake["1. IntakeRequestNode\n(Load Store prefs)"]
    intake --> assess["2. AssessRequestNode\n(Gemini: Clarity check)"]
    assess -->|"is_clear = False"| clarify["3. ClarifyWithUserNode\n(HITL #1 interrupt)"]
    assess -->|"is_clear = True"| plan["4. PlanSearchNode\n(Gemini: SearchPlan)"]
    clarify -->|"Command(resume)"| plan
    plan -->|"require_plan_approval = True"| approve["5. ApprovePlanNode\n(HITL #2 interrupt)"]
    plan -->|"require_plan_approval = False"| fetch["6. FetchPostingsNode\n(Gemini @tool + Deduper)"]
    approve -->|"Approved / Edited"| fetch
    approve -->|"Rejected"| merge["10. MergeAndComputeNode\n(Salary + Skill + Employer Math)"]
    fetch -->|"raw < min(15, target) & retries < 2"| broaden["7. BroadenSearchNode\n(Gemini: Relax Query)"]
    broaden --> fetch
    fetch -->|"Enough rows OR retries == 2"| prep["8. PrepareAnalysisNode\n(Volume Check)"]
    prep -->|"Send() <=40/slice"| batch["9. AnalyseBatchNode\n(Parallel Gemini Screening)"]
    prep -->|"0 postings"| merge
    batch --> merge
    merge --> write["11. WriteBriefNode\n(Gemini + Confidence Clamping)"]
    write --> save["12. SavePreferencesNode\n(Save Store Prefs)"]
    save --> render["13. RenderOutputsNode\n(Markdown + Provenance)"]
    render --> END([END])
```

---

## 3. Core Architectural Principles

1. **Strict Separation of LLM Reasoning vs. Deterministic Computation:**
   - Gemini handles natural-language parsing, query broadening, relevance screening, skill extraction, and narrative drafting via strict Pydantic schemas.
   - Python deterministically executes deduplication, period/FX salary normalization, IQR quartiles, sample-size checks (`< 5` flagged `insufficient`), once-per-posting skill counts, confidence clamping (`calibrate_insights()`), and `0`-evidence protection.
2. **Stateless Multi-User Security & BYOK Support:**
   - Visitor API credentials stay in browser `localStorage` and travel per-run over HTTPS headers (`X-Gemini-Api-Key`, `X-Adzuna-App-Id`, `X-Adzuna-App-Key`), handled in isolated request-scoped `Settings` objects and redacted from logs—never written to PostgreSQL or shared across users.
3. **Production Serverless Resilience:**
   - Vercel Python zero-config (`backend/main.py` + `maxDuration: 60`) preserves all FastAPI routes.
   - Neon PostgreSQL (`prepare_threshold=0` over PgBouncer) persists checkpoints and workspace data across cold starts and parallel `Send()` workers.
   - Local SQLite separates checkpointer (`talentiq.db`) from workspace stores (`workspace.db`) with `PRAGMA quick_check` auto-recovery.
