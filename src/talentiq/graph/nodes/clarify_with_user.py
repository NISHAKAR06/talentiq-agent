"""Deterministic HITL #1 node: pauses with interrupt() and resumes with clarifying answers."""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode

VAGUE_ANSWERS = {"", "any", "anything", "whatever", "not sure", "idk", "n/a", "na", "none", "skip"}


class ClarifyWithUserNode(BaseNode):
    """Pauses execution on ambiguous requests via interrupt() and normalizes user responses (no LLM call)."""

    @staticmethod
    def normalize_resume(questions: list[str], resume_value: Any) -> dict[str, str]:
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

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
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

        answers = self.normalize_resume(questions, resume_payload)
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

