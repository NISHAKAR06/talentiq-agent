"""Typed LangGraph state definitions for the TalentIQ Agent."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Optional, TypedDict

from talentiq.core.schemas import (
    MarketBrief,
    MarketMetrics,
    PostingAnnotation,
    RawPosting,
    SearchPlan,
)


def _merge_dicts(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    merged = dict(left or {})
    merged.update(right or {})
    return merged


class TalentIQState(TypedDict):
    """Explicit typed graph state passed across all nodes in the TalentIQ StateGraph."""

    # --- Intake & Long-Term Store Preferences ---
    user_id: str  # User/workspace key for LangGraph Store long-term preferences
    raw_request: str  # Original hiring request text from the user
    role: str  # Parsed target role/job title
    location: str  # Parsed geography (city, state, metro, or country)
    country_code: str  # Adzuna ISO-2 lowercase country code (e.g. 'in', 'us', 'gb')
    seniority: Optional[str]  # Optional seniority filter (e.g. 'senior', 'mid', 'junior')
    work_mode: Optional[str]  # Optional work mode ('remote', 'hybrid', 'onsite')
    currency: str  # Target output currency (from request or LangGraph Store preference)
    require_plan_approval: bool  # Enables optional HITL #2 pause to approve/edit search plan

    # --- HITL #1: Clarification Decision & Pause ---
    is_clear: bool  # Routing flag: True skips clarify_with_user; False triggers interrupt()
    clarifying_questions: list[str]  # 1-3 targeted questions shown when is_clear is False
    clarifying_answers: Annotated[dict[str, str], _merge_dicts]  # Question -> user answer map from Command(resume=...)

    # --- Search Planning & Tool-Calling Gathering Loop ---
    search_plan: Optional[SearchPlan]  # Current SearchPlan (titles, location, date window, target)
    plan_approved: bool  # True once user approves/edits plan (or approval is disabled)
    retry_count: int  # Number of broaden_search retries executed (capped at 2)
    broadening_history: Annotated[list[str], operator.add]  # Human-readable log of query relaxations
    raw_postings_count: int  # Total raw records returned by Adzuna before deduplication
    raw_postings: list[RawPosting]  # Deduplicated normalized postings available for analysis
    total_api_reported_openings: Optional[int]  # Aggregate matching count reported by Adzuna
    api_errors: Annotated[list[str], operator.add]  # Non-fatal API rate-limit/timeout errors logged for run_notes

    # --- Parallel Map-Reduce Analysis (LangGraph Send API) ---
    batch_annotations: Annotated[list[PostingAnnotation], operator.add]  # Merged per-posting annotations from parallel Send workers
    computed_metrics: Optional[MarketMetrics]  # Deterministic metrics computed from real postings + annotations

    # --- Final Outputs & Audit Trail ---
    market_brief: Optional[MarketBrief]  # Validated Pydantic MarketBrief object
    brief_markdown: str  # Client-ready Markdown rendering of MarketBrief
    assumptions: Annotated[list[str], operator.add]  # Explicit assumptions & caveats recorded for run_notes


class BatchWorkerState(TypedDict):
    """Payload passed to each parallel analyse_batch worker via LangGraph Send()."""

    role: str
    location: str
    seniority: Optional[str]
    work_mode: Optional[str]
    batch_index: int
    total_batches: int
    postings: list[RawPosting]

