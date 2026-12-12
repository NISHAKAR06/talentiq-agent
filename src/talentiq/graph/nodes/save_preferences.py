"""Deterministic node: persists user preferences into LangGraph Store."""

from __future__ import annotations

from typing import Any

from langgraph.store.base import BaseStore

from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode


class SavePreferencesNode(BaseNode):
    """Persists currency and work_mode preferences across runs via LangGraph Store (no LLM call)."""

    def __init__(self, store: BaseStore | None = None) -> None:
        self._store = store

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        active_store = self.safe_get_store(self._store)
        if active_store is not None:
            user_id = (state.get("user_id") or "default").strip() or "default"
            prefs: dict[str, Any] = {
                "preferred_currency": state.get("currency") or "USD",
            }
            if state.get("work_mode"):
                prefs["default_work_mode"] = state["work_mode"]
            active_store.put(("preferences", user_id), "defaults", prefs)
        return {}

