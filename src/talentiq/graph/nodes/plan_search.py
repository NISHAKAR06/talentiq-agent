"""LLM node: drafts a structured SearchPlan from intake and clarifying answers."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import COUNTRY_CURRENCY, LLMGateway
from talentiq.core.schemas import SearchPlan
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates


class PlanSearchNode(BaseNode):
    """Uses structured Gemini output to build SearchPlan and apply currency overrides."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        runnable = self._llm.structured(SearchPlan)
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
        plan: SearchPlan = runnable.invoke(
            [
                SystemMessage(content=PromptTemplates.PLAN_SEARCH),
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

