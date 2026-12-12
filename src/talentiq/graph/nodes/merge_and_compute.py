"""Deterministic node: merges parallel batch annotations and computes exact MarketMetrics."""

from __future__ import annotations

from typing import Any

from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.services.market_aggregator import MarketAggregator


class MergeAndComputeNode(BaseNode):
    """Aggregates batch annotations with deduplicated postings using deterministic Python math (no LLM call)."""

    def __init__(self, aggregator: MarketAggregator | None = None) -> None:
        self._aggregator = aggregator or MarketAggregator()

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        metrics, metric_assumptions = self._aggregator.compute_metrics(
            raw_postings=state.get("raw_postings") or [],
            annotations=state.get("batch_annotations") or [],
            raw_postings_count=int(state.get("raw_postings_count", 0)),
            total_api_reported_openings=state.get("total_api_reported_openings"),
            target_currency=state.get("currency") or "USD",
        )
        return {
            "computed_metrics": metrics,
            "assumptions": metric_assumptions,
        }

