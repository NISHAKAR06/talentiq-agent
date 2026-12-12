"""Deterministic node: renders MarketBrief into client-ready Markdown."""

from __future__ import annotations

from typing import Any

from talentiq.core.state import TalentIQState
from talentiq.formatters.markdown import BriefFormatter
from talentiq.graph.nodes.base import BaseNode


class RenderOutputsNode(BaseNode):
    """Formats the validated Pydantic MarketBrief into Markdown (no LLM call)."""

    def __init__(self, formatter: BriefFormatter | None = None) -> None:
        self._formatter = formatter or BriefFormatter()

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        brief = state["market_brief"]
        assert brief is not None
        return {"brief_markdown": self._formatter.to_markdown(brief)}

