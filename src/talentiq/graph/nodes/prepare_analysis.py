"""Deterministic node: logs retry-exhaustion caveat before parallel analysis."""

from __future__ import annotations

from typing import Any

from talentiq.core.config import MAX_SEARCH_RETRIES, MIN_RELEVANT_POSTINGS
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode


class PrepareAnalysisNode(BaseNode):
    """Records scarcity assumption if 2 search-broadening retries were exhausted (no LLM call)."""

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        postings = state.get("raw_postings") or []
        retries = int(state.get("retry_count", 0))
        assumptions: list[str] = []
        if retries >= MAX_SEARCH_RETRIES and len(postings) < MIN_RELEVANT_POSTINGS:
            assumptions.append(
                f"Stopped broadening after {retries} retries with {len(postings)} deduplicated posting(s); brief reflects limited live market supply."
            )
        return {"assumptions": assumptions}

