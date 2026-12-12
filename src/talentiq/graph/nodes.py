"""LangGraph StateGraph node implementations for the TalentIQ Agent."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_store
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from talentiq.analysis.aggregator import compute_market_metrics, confidence_guidance_text
from talentiq.analysis.dedupe import deduplicate_postings
from talentiq.config import (
    COUNTRY_CURRENCY,
    MAX_SEARCH_RETRIES,
    MIN_RELEVANT_POSTINGS,
    get_structured_runnable,
    get_tool_calling_llm,
)
from talentiq.formatters import render_brief_markdown
from talentiq.prompts.templates import (
    ANALYSE_BATCH_SYSTEM,
    ASSESS_REQUEST_SYSTEM,
    BROADEN_SEARCH_SYSTEM,
    FETCH_TOOL_SYSTEM,
    PLAN_SEARCH_SYSTEM,
    WRITE_BRIEF_SYSTEM,
)
from talentiq.schemas import (
    BatchAnalysisOutput,
    BriefNarrative,
    ClarificationAssessment,
    MarketBrief,
    RawPosting,
    RunNotes,
    SearchPlan,
)
from talentiq.state import BatchWorkerState, TalentIQState
from talentiq.tools.adzuna import fetch_adzuna_postings, search_jobs

VAGUE_ANSWERS = {"", "any", "anything", "whatever", "not sure", "idk", "n/a", "na", "none", "skip"}


def _safe_get_store(store: BaseStore | None) -> BaseStore | None:
    if store is not None:
        return store
    try:
        return get_store()
    except Exception:
        return None


def intake_request(state: TalentIQState, *, store: BaseStore | None = None) -> dict[str, Any]:
    """Normalize intake fields and load saved user preferences from LangGraph Store."""
    user_id = (state.get("user_id") or "default").strip() or "default"
    currency = (state.get("currency") or "").strip().upper()
    work_mode = state.get("work_mode")
    assumptions: list[str] = []

    active_store = _safe_get_store(store)
    if active_store is not None:
        item = active_store.get(("preferences", user_id), "defaults")
        if item and isinstance(item.value, dict):
            saved = item.value
            if not currency and saved.get("preferred_currency"):
                currency = str(saved["preferred_currency"]).upper()
                assumptions.append(
                    f"Loaded preferred currency '{currency}' from LangGraph Store for user '{user_id}'."
                )
            if not work_mode and saved.get("default_work_mode"):
                work_mode = saved["default_work_mode"]
                assumptions.append(
                    f"Loaded preferred work mode '{work_mode}' from LangGraph Store for user '{user_id}'."
                )

    return {
        "user_id": user_id,
        "currency": currency,
        "work_mode": work_mode,
        "retry_count": 0,
        "raw_postings_count": 0,
        "raw_postings": [],
        "clarifying_questions": [],
        "clarifying_answers": {},
        "broadening_history": [],
        "api_errors": [],
        "batch_annotations": [],
        "assumptions": assumptions,
    }


def assess_request(state: TalentIQState) -> dict[str, Any]:
    """Evaluate whether the hiring request is clear or needs 1-3 HITL clarifying questions."""
    llm = get_structured_runnable(ClarificationAssessment)
    context_lines = [
        f"Hiring request: {state['raw_request']}",
        f"Optional role hint: {state.get('role') or 'none'}",
        f"Optional location hint: {state.get('location') or 'none'}",
        f"Optional seniority: {state.get('seniority') or 'none'}",
        f"Optional work_mode: {state.get('work_mode') or 'none'}",
        f"Optional currency: {state.get('currency') or 'none'}",
    ]
    assessment: ClarificationAssessment = llm.invoke(
        [
            SystemMessage(content=ASSESS_REQUEST_SYSTEM),
            HumanMessage(content="\n".join(context_lines)),
        ]
    )

    questions = assessment.questions[:3] if not assessment.is_clear else []
    if not assessment.is_clear and not questions:
        questions = [
            f"Could you clarify the specific specialization for '{assessment.role}'?",
            f"Which specific city or metro area within '{assessment.location}' should we target?",
        ]

    resolved_currency = (
        (state.get("currency") or "").strip().upper()
        or (assessment.currency or "").strip().upper()
    )

    return {
        "is_clear": assessment.is_clear,
        "role": assessment.role or state.get("role", ""),
        "location": assessment.location or state.get("location", ""),
        "country_code": (assessment.country_code or "us").lower(),
        "seniority": state.get("seniority") or assessment.seniority,
        "work_mode": state.get("work_mode") or assessment.work_mode,
        "currency": resolved_currency,
        "clarifying_questions": questions,
    }


def _normalize_clarify_resume(questions: list[str], resume_value: Any) -> dict[str, str]:
    """Normalize dict, list, or plain-string resume payloads into {question: answer}."""
    if isinstance(resume_value, dict):
        if "answers" in resume_value:
            inner = resume_value["answers"]
            if isinstance(inner, dict):
                return {str(k): str(v).strip() for k, v in inner.items()}
            if isinstance(inner, list):
                return {
                    q: str(inner[i]).strip() if i < len(inner) else ""
                    for i, q in enumerate(questions)
                }
        return {
            q: str(resume_value.get(q, resume_value.get(str(i), ""))).strip()
            for i, q in enumerate(questions)
        }
    if isinstance(resume_value, list):
        return {
            q: str(resume_value[i]).strip() if i < len(resume_value) else ""
            for i, q in enumerate(questions)
        }
    text = str(resume_value or "").strip()
    if len(questions) == 1:
        return {questions[0]: text}
    return {q: text for q in questions}


def clarify_with_user(state: TalentIQState) -> dict[str, Any]:
    """HITL #1: Pause graph via interrupt() and resume with user's clarifying answers."""
    questions = state.get("clarifying_questions") or []
    resume_payload = interrupt(
        {
            "type": "clarification",
            "role": state.get("role", ""),
            "location": state.get("location", ""),
            "questions": questions,
            "message": "Please answer these clarifying questions so we can target the right job market.",
        }
    )

    answers = _normalize_clarify_resume(questions, resume_payload)
    assumptions: list[str] = []
    non_vague = [v for v in answers.values() if v.strip().lower() not in VAGUE_ANSWERS]
    if not non_vague:
        assumptions.append(
            "Clarifying response was open-ended/vague; proceeding with a representative baseline search and noting ambiguity."
        )

    return {
        "clarifying_answers": answers,
        "assumptions": assumptions,
    }


def plan_search(state: TalentIQState) -> dict[str, Any]:
    """Draft a structured SearchPlan from the intake request and any clarifying answers."""
    llm = get_structured_runnable(SearchPlan)
    qa_block = "\n".join(
        f"- Q: {q}\n  A: {a}" for q, a in (state.get("clarifying_answers") or {}).items()
    )
    prompt = (
        f"Original request: {state['raw_request']}\n"
        f"Parsed role: {state.get('role')}\n"
        f"Parsed location: {state.get('location')}\n"
        f"Candidate country_code: {state.get('country_code')}\n"
        f"Current currency in state: {state.get('currency') or 'unspecified'}\n"
        f"Seniority: {state.get('seniority') or 'unspecified'}\n"
        f"Work mode: {state.get('work_mode') or 'unspecified'}\n"
        f"Clarifying Q&A:\n{qa_block or 'None (request was clear)'}"
    )
    plan: SearchPlan = llm.invoke(
        [
            SystemMessage(content=PLAN_SEARCH_SYSTEM),
            HumanMessage(content=prompt),
        ]
    )

    country_code = (plan.country_code or state.get("country_code") or "us").lower()
    currency = (
        (plan.currency or "").strip().upper()
        or (state.get("currency") or "").strip().upper()
        or COUNTRY_CURRENCY.get(country_code, "USD")
    )
    resolved_role = plan.title_variants[0] if plan.title_variants else state.get("role", "")
    resolved_location = plan.location or state.get("location", "")

    return {
        "search_plan": plan,
        "role": resolved_role,
        "location": resolved_location,
        "country_code": country_code,
        "currency": currency,
        "plan_approved": not state.get("require_plan_approval", False),
    }


def approve_plan(state: TalentIQState) -> dict[str, Any]:
    """HITL #2 (Optional): Pause so user can approve or edit the SearchPlan before fetching."""
    current_plan = state["search_plan"]
    assert current_plan is not None

    decision = interrupt(
        {
            "type": "plan_approval",
            "search_plan": current_plan.model_dump(),
            "message": "Review or edit the search plan before querying the live Adzuna API.",
        }
    )

    assumptions: list[str] = []
    updated_plan = current_plan
    if isinstance(decision, dict):
        plan_updates = decision.get("search_plan") if "search_plan" in decision else decision
        if isinstance(plan_updates, dict) and any(
            k in plan_updates
            for k in ("title_variants", "location", "country_code", "max_days_old", "target_postings")
        ):
            merged = current_plan.model_dump()
            for field in ("title_variants", "location", "country_code", "max_days_old", "target_postings", "rationale"):
                if field in plan_updates and plan_updates[field] is not None:
                    merged[field] = plan_updates[field]
            updated_plan = SearchPlan(**merged)
            assumptions.append("User edited the search plan during pre-fetch approval pause.")

    return {
        "search_plan": updated_plan,
        "role": updated_plan.title_variants[0] if updated_plan.title_variants else state["role"],
        "location": updated_plan.location or state["location"],
        "country_code": updated_plan.country_code.lower(),
        "plan_approved": True,
        "assumptions": assumptions,
    }


def fetch_postings(state: TalentIQState) -> dict[str, Any]:
    """Use Gemini with bound @tool search_jobs to fetch live postings and deduplicate."""
    plan = state["search_plan"]
    assert plan is not None

    llm_with_tools = get_tool_calling_llm([search_jobs])
    messages: list[Any] = [
        SystemMessage(content=FETCH_TOOL_SYSTEM),
        HumanMessage(
            content=(
                f"Execute searches for this SearchPlan:\n"
                f"{plan.model_dump_json(indent=2)}\n\n"
                f"Currently accumulated deduped postings from earlier steps: {len(state.get('raw_postings') or [])}.\n"
                f"Call `search_jobs` now. Note that results_per_page max is 50; use page=1, 2, etc. if more results exist."
            )
        ),
    ]

    newly_fetched: list[RawPosting] = []
    new_errors: list[str] = []
    max_reported_total = state.get("total_api_reported_openings")
    tool_calls_executed = 0
    max_tool_calls = 6

    for turn in range(3):
        ai_msg = llm_with_tools.invoke(messages)
        messages.append(ai_msg)
        tool_calls = getattr(ai_msg, "tool_calls", None) or []

        if not tool_calls:
            if turn == 0 and tool_calls_executed == 0:
                messages.append(
                    HumanMessage(
                        content="Please invoke the `search_jobs` tool now using the SearchPlan parameters."
                    )
                )
                continue
            break

        for tc in tool_calls:
            if tool_calls_executed >= max_tool_calls:
                messages.append(
                    ToolMessage(
                        tool_call_id=tc["id"],
                        content=json.dumps({"status": "skipped", "reason": "per-turn tool call cap reached"}),
                    )
                )
                continue

            args = tc.get("args") or {}
            res = fetch_adzuna_postings(
                query=str(args.get("query") or plan.title_variants[0]),
                location=str(args.get("location") if args.get("location") is not None else plan.location),
                country=str(args.get("country") or plan.country_code),
                max_days_old=int(args.get("max_days_old") or plan.max_days_old),
                page=int(args.get("page") or 1),
                results_per_page=int(args.get("results_per_page") or 50),
            )
            tool_calls_executed += 1

            postings: list[RawPosting] = res.get("postings", [])
            newly_fetched.extend(postings)
            if res.get("error"):
                new_errors.append(res["error"])

            total_avail = int(res.get("total_available") or 0)
            if max_reported_total is None or total_avail > max_reported_total:
                max_reported_total = total_avail

            compact_summary = {
                "status": res["status"],
                "error": res["error"],
                "total_available": total_avail,
                "returned_count": len(postings),
                "sample_titles": [p.title for p in postings[:5]],
            }
            messages.append(
                ToolMessage(tool_call_id=tc["id"], content=json.dumps(compact_summary))
            )

        if len(newly_fetched) >= plan.target_postings or tool_calls_executed >= max_tool_calls:
            break

    combined = list(state.get("raw_postings") or []) + newly_fetched
    deduped, _ = deduplicate_postings(combined)
    total_raw_count = int(state.get("raw_postings_count", 0)) + len(newly_fetched)

    return {
        "raw_postings": deduped,
        "raw_postings_count": total_raw_count,
        "total_api_reported_openings": max_reported_total,
        "api_errors": new_errors,
    }


def broaden_search(state: TalentIQState) -> dict[str, Any]:
    """Broaden SearchPlan when postings are too few (max 2 retries enforced by edge)."""
    next_retry = int(state.get("retry_count", 0)) + 1
    current_plan = state["search_plan"]
    assert current_plan is not None

    llm = get_structured_runnable(SearchPlan)
    prompt = (
        f"Retry attempt: {next_retry} of {MAX_SEARCH_RETRIES}\n"
        f"Original request: {state['raw_request']}\n"
        f"Previous SearchPlan: {current_plan.model_dump_json()}\n"
        f"Deduped postings gathered so far: {len(state.get('raw_postings') or [])}\n"
        f"API errors seen: {state.get('api_errors') or []}\n"
        f"Broaden the search plan appropriately for retry {next_retry}."
    )
    broadened: SearchPlan = llm.invoke(
        [
            SystemMessage(content=BROADEN_SEARCH_SYSTEM),
            HumanMessage(content=prompt),
        ]
    )

    note = (
        f"Retry {next_retry}: {broadened.rationale} "
        f"[titles={broadened.title_variants}, location='{broadened.location or 'country-wide'}', "
        f"max_days_old={broadened.max_days_old}]"
    )
    return {
        "retry_count": next_retry,
        "search_plan": broadened,
        "broadening_history": [note],
    }


def prepare_analysis(state: TalentIQState) -> dict[str, Any]:
    """Record retry-exhaustion caveat if postings remain scarce after 2 broadenings."""
    postings = state.get("raw_postings") or []
    retries = int(state.get("retry_count", 0))
    assumptions: list[str] = []
    if retries >= MAX_SEARCH_RETRIES and len(postings) < MIN_RELEVANT_POSTINGS:
        assumptions.append(
            f"Stopped broadening after {retries} retries with {len(postings)} deduplicated posting(s); brief reflects limited live market supply."
        )
    return {"assumptions": assumptions}


def analyse_batch(state: BatchWorkerState) -> dict[str, Any]:
    """Parallel Send() worker: screen relevance and extract canonical skills for <=40 postings."""
    postings = state["postings"]
    if not postings:
        return {"batch_annotations": []}

    llm = get_structured_runnable(BatchAnalysisOutput)
    compact_items = [
        {
            "posting_id": p.id,
            "title": p.title,
            "company": p.company,
            "location": p.location,
            "description_excerpt": (p.description or "")[:650],
        }
        for p in postings
    ]
    user_prompt = (
        f"Target role: {state['role']}\n"
        f"Target location: {state['location']}\n"
        f"Seniority: {state.get('seniority') or 'any'} | Work mode: {state.get('work_mode') or 'any'}\n"
        f"Batch {state['batch_index']} of {state['total_batches']} ({len(compact_items)} postings):\n"
        f"{json.dumps(compact_items, ensure_ascii=False)}"
    )
    result: BatchAnalysisOutput = llm.invoke(
        [
            SystemMessage(content=ANALYSE_BATCH_SYSTEM),
            HumanMessage(content=user_prompt),
        ]
    )
    return {"batch_annotations": result.annotations}


def merge_and_compute(state: TalentIQState) -> dict[str, Any]:
    """Merge parallel batch annotations and compute exact deterministic MarketMetrics."""
    metrics, metric_assumptions = compute_market_metrics(
        raw_postings=state.get("raw_postings") or [],
        annotations=state.get("batch_annotations") or [],
        raw_postings_count=int(state.get("raw_postings_count", 0)),
        total_api_reported_openings=state.get("total_api_reported_openings"),
        target_currency=state.get("currency") or "USD",
    )
    return {
        "computed_metrics": metrics,
        "assumptions": metric_assumptions,
    }


def write_brief(state: TalentIQState) -> dict[str, Any]:
    """Synthesize final Pydantic MarketBrief grounded strictly in computed MarketMetrics."""
    metrics = state["computed_metrics"]
    assert metrics is not None

    llm = get_structured_runnable(BriefNarrative)
    guidance = confidence_guidance_text(metrics)
    qa_pairs = state.get("clarifying_answers") or {}

    prompt = (
        f"Role: {state['role']}\n"
        f"Location: {state['location']} ({state['country_code'].upper()})\n"
        f"Target Currency: {state['currency']}\n"
        f"Clarifying Q&A: {json.dumps(qa_pairs, ensure_ascii=False)}\n"
        f"Search Retries Used: {state.get('retry_count', 0)}/2\n"
        f"Broadening History: {json.dumps(state.get('broadening_history') or [], ensure_ascii=False)}\n"
        f"Assumptions: {json.dumps(state.get('assumptions') or [], ensure_ascii=False)}\n"
        f"API Errors: {json.dumps(state.get('api_errors') or [], ensure_ascii=False)}\n\n"
        f"{guidance}\n\n"
        f"Exact Deterministic MarketMetrics:\n{metrics.model_dump_json(indent=2)}"
    )
    narrative: BriefNarrative = llm.invoke(
        [
            SystemMessage(content=WRITE_BRIEF_SYSTEM),
            HumanMessage(content=prompt),
        ]
    )

    # Deterministically enforce confidence thresholds so tags can never overclaim sample evidence
    calibrated_insights = []
    for item in narrative.insights:
        if item.category == "compensation":
            max_allowed = (
                "High" if metrics.salary.disclosed_count >= 15
                else ("Medium" if metrics.salary.disclosed_count >= 5 else "Low")
            )
            eff_count = min(item.supporting_postings, metrics.salary.disclosed_count) or metrics.salary.disclosed_count
        else:
            eff_count = (
                min(item.supporting_postings, metrics.relevant_postings_count)
                if metrics.relevant_postings_count > 0
                else 0
            )
            max_allowed = "High" if eff_count >= 30 else ("Medium" if eff_count >= 10 else "Low")

        rank = {"Low": 0, "Medium": 1, "High": 2}
        final_conf = item.confidence if rank[item.confidence] <= rank[max_allowed] else max_allowed
        calibrated_insights.append(
            item.model_copy(update={"confidence": final_conf, "supporting_postings": eff_count})
        )

    run_notes = RunNotes(
        questions_asked=list(state.get("clarifying_questions") or []),
        answers_given=dict(qa_pairs),
        postings_fetched_raw=int(state.get("raw_postings_count", 0)),
        postings_deduped=metrics.deduped_postings_count,
        postings_analysed=metrics.relevant_postings_count,
        search_retries=int(state.get("retry_count", 0)),
        broadening_applied=list(state.get("broadening_history") or []),
        assumptions=list(dict.fromkeys(state.get("assumptions") or [])),
        api_errors=list(dict.fromkeys(state.get("api_errors") or [])),
    )

    brief = MarketBrief(
        role=state["role"],
        location=state["location"],
        country_code=state["country_code"],
        currency=state["currency"],
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        summary=narrative.summary,
        metrics=metrics,
        insights=calibrated_insights,
        recommendations=narrative.recommendations,
        hiring_outlook=narrative.hiring_outlook,
        run_notes=run_notes,
    )
    return {"market_brief": brief}


def save_preferences(state: TalentIQState, *, store: BaseStore | None = None) -> dict[str, Any]:
    """Persist user preferences (currency, work_mode) in LangGraph Store across runs."""
    active_store = _safe_get_store(store)
    if active_store is not None:
        user_id = (state.get("user_id") or "default").strip() or "default"
        prefs: dict[str, Any] = {
            "preferred_currency": state.get("currency") or "USD",
        }
        if state.get("work_mode"):
            prefs["default_work_mode"] = state["work_mode"]
        active_store.put(("preferences", user_id), "defaults", prefs)
    return {}


def render_outputs(state: TalentIQState) -> dict[str, Any]:
    """Render the validated MarketBrief into client-ready Markdown."""
    brief = state["market_brief"]
    assert brief is not None
    return {"brief_markdown": render_brief_markdown(brief)}

