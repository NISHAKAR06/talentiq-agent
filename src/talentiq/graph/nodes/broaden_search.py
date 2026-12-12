"""LLM node: broadens SearchPlan when too few postings were retrieved (at most 2 retries)."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import MAX_SEARCH_RETRIES, LLMGateway
from talentiq.core.schemas import SearchPlan
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates


class BroadenSearchNode(BaseNode):
    """Uses structured Gemini output to relax titles, location, and lookback window."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        next_retry = int(state.get("retry_count", 0)) + 1
        current_plan = state["search_plan"]
        assert current_plan is not None

        runnable = self._llm.structured(SearchPlan)
        prompt = (
            f"Retry attempt: {next_retry} of {MAX_SEARCH_RETRIES}\n"
            f"Original request: {state['raw_request']}\n"
            f"Previous SearchPlan: {current_plan.model_dump_json()}\n"
            f"Deduped postings gathered so far: {len(state.get('raw_postings') or [])}\n"
            f"API errors seen: {state.get('api_errors') or []}\n"
            f"Broaden the search plan appropriately for retry {next_retry}."
        )
        broadened: SearchPlan = runnable.invoke(
            [
                SystemMessage(content=PromptTemplates.BROADEN_SEARCH),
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

