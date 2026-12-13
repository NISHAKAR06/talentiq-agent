"""Deterministic node: normalizes intake state and loads saved Store preferences."""

from __future__ import annotations

from typing import Any

from langgraph.store.base import BaseStore

from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode


class IntakeRequestNode(BaseNode):
    """Initializes typed state fields and loads saved currency/work-mode preferences (no LLM call)."""

    def __init__(self, store: BaseStore | None = None) -> None:
        self._store = store

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        user_id = (state.get("user_id") or "default").strip() or "default"
        currency = (state.get("currency") or "").strip().upper()
        work_mode = state.get("work_mode")
        assumptions: list[str] = []

        active_store = self.safe_get_store(self._store)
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

