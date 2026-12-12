"""Deterministic posting deduplication, salary normalization, and market metric aggregation."""

from talentiq.analysis.aggregator import compute_market_metrics
from talentiq.analysis.dedupe import deduplicate_postings
from talentiq.analysis.salary import summarize_salaries

__all__ = ["compute_market_metrics", "deduplicate_postings", "summarize_salaries"]

