"""LLM node: drafts a structured SearchPlan from intake and clarifying answers."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import COUNTRY_CURRENCY, LLMGateway
from talentiq.core.schemas import SearchPlan
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates

logger = logging.getLogger(__name__)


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
        extra_errors: list[str] = []
        try:
            plan: SearchPlan = runnable.invoke(
                [
                    SystemMessage(content=PromptTemplates.PLAN_SEARCH),
                    HumanMessage(content=prompt),
                ]
            )
        except Exception as exc:
            logger.warning("PlanSearchNode LLM failed; using deterministic baseline SearchPlan: %s", exc)
            extra_errors.append(f"Search plan LLM fallback triggered ({type(exc).__name__}).")
            base_role = (state.get("role") or state["raw_request"]).strip() or "Engineer"
            base_loc = (state.get("location") or "").strip()
            base_cc = (state.get("country_code") or "us").lower()
            plan = SearchPlan(
                title_variants=[base_role],
                location=base_loc,
                country_code=base_cc,
                currency=state.get("currency") or None,
                max_days_old=30,
                target_postings=60,
                rationale="Deterministic fallback search plan constructed after LLM failure.",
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
            "api_errors": extra_errors,
        }
