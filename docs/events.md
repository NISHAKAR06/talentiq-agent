---
noteId: "4eb95b20f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ Runtime Events, Interrupts & Audit Log Reference

TalentIQ executes LangGraph workflows synchronously over HTTP (`graph.invoke(...)` on `/api/runs` and `/api/runs/{thread_id}/resume`) rather than streaming Server-Sent Events (SSE) or WebSockets. Workflow transitions, HITL pauses, API issues, and audit logs are surfaced through **typed LangGraph interrupt payloads**, **accumulative state reducers**, **persisted run history snapshots**, and **structured logs**.

---

## 1. HTTP Lifecycle Events (`backend/src/talentiq/web/app.py`)

| Endpoint | Outcome / Status | Payload / Side Effects |
| :--- | :--- | :--- |
| `GET /api/health` | `200 OK` | Returns active persistence (`database`: `postgres` / `sqlite`), `server_keys_configured`, and country/currency map |
| `POST /api/runs` | `200 OK` (`interrupted`) | Checkpoints paused thread in `PostgresSaver` / `SqliteSaver`, records `status="interrupted"` in `run_history`, returns `interrupt` payload |
| `POST /api/runs` | `200 OK` (`completed`) | Saves checkpoint + final `MarketBrief`, updates `Store` preferences, records `status="completed"` summary (`median_pay`, `hiring_outlook`, counts) in `run_history` |
| `POST /api/runs/{thread_id}/resume` | `200 OK` | Invokes `Command(resume=body.payload)`, advances graph to next interrupt or completion, updates `run_history` |
| Any run / search endpoint | `400 Bad Request` | Raised by `_ensure_credentials()` when neither server env vars nor `X-*` BYOK headers provide valid credentials |
| `GET /api/runs/{thread_id}` | `404 Not Found` | Checkpoint snapshot missing for `thread_id` |
| Write endpoints | `422 Unprocessable Entity` | Strict Pydantic rejection (`extra="forbid"`, invalid `user_id`, currency code, or request length) |
| Run / resume failures | `500 Internal Server Error` | Logs full masked stack trace internally; returns only `Unable to ... (reference: <8-char error_id>)` |

---

## 2. Human-in-the-Loop (HITL) Interrupt Payloads

### HITL #1 — Clarification Request (`ClarifyWithUserNode`)
Triggered when `AssessRequestNode` sets `is_clear = False`:

```json
{
  "status": "interrupted",
  "thread_id": "web-abc123def456",
  "interrupt": {
    "type": "clarification",
    "role": "Engineer",
    "location": "Texas",
    "questions": [
      "Which engineering discipline are you targeting (e.g. Software, Mechanical, Data)?",
      "Which city or metro area in Texas should we focus on?"
    ],
    "message": "Please clarify the questions below to run an accurate job market scan."
  }
}
```
**Resume Payload (`POST /api/runs/{thread_id}/resume`):** `{"payload": {"<question>": "<user answer>"}}` (supports free-text currency hints like `"Use USD"` or vague answers like `"anything"`).

### HITL #2 — Search Plan Approval (`ApprovePlanNode`)
Triggered when `require_plan_approval = True`:

```json
{
  "status": "interrupted",
  "thread_id": "web-abc123def456",
  "interrupt": {
    "type": "plan_approval",
    "search_plan": {
      "title_variants": ["Data Analyst", "Business Data Analyst"],
      "location": "Bangalore",
      "country_code": "in",
      "currency": "INR",
      "max_days_old": 30,
      "target_postings": 60,
      "rationale": "..."
    }
  }
}
```
**Resume Payloads:**
- **Approve:** `{"payload": {"approved": true}}` (or `true` / `{}`)
- **Edit:** `{"payload": {"title_variants": [...], "location": "...", "max_days_old": 45, "target_postings": 80}}`
- **Reject:** `{"payload": {"approved": false}}` (or `false`), short-circuiting to `merge_and_compute` without calling Adzuna.

---

## 3. Accumulative Graph State Event Streams

Three list fields in `TalentIQState` use `operator.add` so parallel `Send()` workers and sequential nodes emit non-destructive audit records:

1. **`broadening_history`:** Appended by `BroadenSearchNode` (`"Retry 1: broadened titles=..., location=..., days=..."`). Surfaced in `MarketBrief.run_notes.broadening_history`.
2. **`assumptions`:** Appended by `IntakeRequestNode` (loaded preferences), `ClarifyWithUserNode` (vague answers), `ApprovePlanNode` (edits/cancellation), and `PrepareAnalysisNode` (limited-supply warning). Surfaced in `MarketBrief.run_notes.assumptions`.
3. **`api_errors`:** Appended by `FetchPostingsNode`, `AnalyseBatchNode`, `PlanSearchNode`, `BroadenSearchNode`, and `WriteBriefNode` whenever an Adzuna HTTP error/timeout or Gemini batch failure occurs, preserving partial results and surfacing warnings in `MarketBrief.run_notes.api_errors`.

---

## 4. Structured Application Logging (`backend/src/talentiq/core/logging.py`)

When `TALENTIQ_LOG_JSON=true` (recommended on Vercel), log records emit single-line JSON with fields:
- `timestamp`, `level`, `logger`, `message`
- Optional contextual attributes: `thread_id`, `user_id`, `node`, `error_id`
- `SecretRedactingFilter` scrubs `GEMINI_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `DATABASE_URL`, `Bearer` tokens, `app_key=`/`api_key=` query params, and transient per-request `X-*` BYOK header keys before emission.
