"""LLM node: assesses whether the hiring request is clear or needs 1-3 clarifying questions."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import LLMGateway
from talentiq.core.schemas import ClarificationAssessment
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates


class AssessRequestNode(BaseNode):
    """Uses structured Gemini output to decide clarity and generate 1-3 questions if ambiguous."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        runnable = self._llm.structured(ClarificationAssessment)
        context_lines = [
            f"Hiring request: {state['raw_request']}",
            f"Optional role hint: {state.get('role') or 'none'}",
            f"Optional location hint: {state.get('location') or 'none'}",
            f"Optional seniority: {state.get('seniority') or 'none'}",
            f"Optional work_mode: {state.get('work_mode') or 'none'}",
            f"Optional currency: {state.get('currency') or 'none'}",
        ]
        assessment: ClarificationAssessment = runnable.invoke(
            [
                SystemMessage(content=PromptTemplates.ASSESS_REQUEST),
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

