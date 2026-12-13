"""OOP conditional edge router and Send() parallel batch dispatcher for TalentIQ."""

from __future__ import annotations

from langgraph.types import Send

from talentiq.core.config import DEFAULT_BATCH_SIZE, MAX_SEARCH_RETRIES, MIN_RELEVANT_POSTINGS
from talentiq.core.state import BatchWorkerState, TalentIQState


class GraphRouter:
    """Encapsulates all StateGraph conditional routing and Send() map-reduce dispatch logic."""

    def __init__(
        self,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_retries: int = MAX_SEARCH_RETRIES,
        min_postings: int = MIN_RELEVANT_POSTINGS,
    ) -> None:
        self._batch_size = batch_size
        self._max_retries = max_retries
        self._min_postings = min_postings

    def route_after_assess(self, state: TalentIQState) -> str:
        """Conditional Edge #1: Pause for clarification if ambiguous, else skip straight to plan_search."""
        if not state.get("is_clear", False):
            return "clarify_with_user"
        return "plan_search"

    def route_after_plan(self, state: TalentIQState) -> str:
        """Optional HITL #2 gate: pause for search plan approval when enabled."""
        if state.get("require_plan_approval", False):
            return "approve_plan"
        return "fetch_postings"

    def route_after_approve(self, state: TalentIQState) -> str:
        """Route to live fetch when search plan is approved, or short-circuit to brief on rejection."""
        if state.get("plan_approved", True):
            return "fetch_postings"
        return "merge_and_compute"

    def route_after_fetch(self, state: TalentIQState) -> str:
        """Conditional Edge #2: Broaden search at most twice if too few postings; else proceed to analysis."""
        postings = state.get("raw_postings") or []
        retry_count = int(state.get("retry_count", 0))
        plan = state.get("search_plan")
        min_needed = min(self._min_postings, plan.target_postings if plan else self._min_postings)

        if len(postings) < min_needed and retry_count < self._max_retries:
            return "broaden_search"
        return "prepare_analysis"

    def dispatch_batches(self, state: TalentIQState) -> list[Send] | str:
        """Fan out postings into <=40-posting batches via LangGraph Send API for parallel LLM analysis."""
        postings = state.get("raw_postings") or []
        if not postings:
            return "merge_and_compute"

        chunks = [
            postings[i : i + self._batch_size]
            for i in range(0, len(postings), self._batch_size)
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
