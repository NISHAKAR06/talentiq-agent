"""Base node interface and Store helper for TalentIQ StateGraph nodes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from langgraph.config import get_store
from langgraph.store.base import BaseStore


class BaseNode(ABC):
    """Abstract callable base class for all TalentIQ StateGraph nodes."""

    @staticmethod
    def safe_get_store(store: BaseStore | None = None) -> BaseStore | None:
        """Resolve an injected Store or fall back to LangGraph's runtime context store."""
        if store is not None:
            return store
        try:
            return get_store()
        except Exception:
            return None

    @abstractmethod
    def __call__(self, state: Any) -> dict[str, Any]:
        """Execute this node's single responsibility and return state updates."""

