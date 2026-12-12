"""LangGraph StateGraph routing functions and Send() parallel batch dispatcher."""

from __future__ import annotations

from langgraph.types import Send

from talentiq.config import DEFAULT_BATCH_SIZE, MAX_SEARCH_RETRIES, MIN_RELEVANT_POSTINGS
from talentiq.state import BatchWorkerState, TalentIQState


def route_after_assess(state: TalentIQState) -> str:
    """Conditional Edge #1: Pause for clarification if ambiguous, else skip straight to plan_search."""
    if not state.get("is_clear", False):
        return "clarify_with_user"
    return "plan_search"


def route_after_plan(state: TalentIQState) -> str:
    """Optional HITL #2 gate: pause for search plan approval when enabled."""
    if state.get("require_plan_approval", False):
        return "approve_plan"
    return "fetch_postings"


def route_after_fetch(state: TalentIQState) -> str:
    """Conditional Edge #2: Broaden search at most twice if too few postings; else proceed to analysis."""
    postings = state.get("raw_postings") or []
    retry_count = int(state.get("retry_count", 0))
    plan = state.get("search_plan")
    min_needed = min(MIN_RELEVANT_POSTINGS, plan.target_postings if plan else MIN_RELEVANT_POSTINGS)

    if len(postings) < min_needed and retry_count < MAX_SEARCH_RETRIES:
        return "broaden_search"
    return "prepare_analysis"


def dispatch_batches(state: TalentIQState) -> list[Send] | str:
    """Fan out postings into <=40-posting batches via LangGraph Send API for parallel LLM analysis."""
    postings = state.get("raw_postings") or []
    if not postings:
        return "merge_and_compute"

    chunks = [
        postings[i : i + DEFAULT_BATCH_SIZE]
        for i in range(0, len(postings), DEFAULT_BATCH_SIZE)
    ]
    total_batches = len(chunks)
    return [
        Send(
            "analyse_batch",
            BatchWorkerState(
                role=state["role"],
                location=state["location"],
                seniority=state.get("seniority"),
                work_mode=state.get("work_mode"),
                batch_index=idx + 1,
                total_batches=total_batches,
                postings=chunk,
            ),
        )
        for idx, chunk in enumerate(chunks)
    ]

