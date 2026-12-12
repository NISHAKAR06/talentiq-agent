"""OOP domain services for Adzuna retrieval, deduplication, salary analysis, and aggregation."""

from talentiq.services.adzuna_client import AdzunaClient, AdzunaTransientError, search_jobs
from talentiq.services.deduper import PostingDeduplicator
from talentiq.services.market_aggregator import MarketAggregator
from talentiq.services.salary_analyzer import SalaryAnalyzer

__all__ = [
    "AdzunaClient",
    "AdzunaTransientError",
    "PostingDeduplicator",
    "SalaryAnalyzer",
    "MarketAggregator",
    "search_jobs",
]

