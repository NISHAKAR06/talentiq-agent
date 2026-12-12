"""Deterministic HITL #2 node: pauses so user can approve or edit the SearchPlan."""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from talentiq.core.schemas import SearchPlan
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode


class ApprovePlanNode(BaseNode):
    """Optional pre-fetch HITL pause allowing edits to SearchPlan via Command(resume=...) (no LLM call)."""

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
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
                for field in (
                    "title_variants",
                    "location",
                    "country_code",
                    "max_days_old",
                    "target_postings",
                    "rationale",
                ):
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

