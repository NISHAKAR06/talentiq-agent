"""Unit tests for AdzunaClient resilience (429, timeouts), >200 merge, and vague HITL answers."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from talentiq.core.schemas import PostingAnnotation, RawPosting
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes import ClarifyWithUserNode
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.market_aggregator import MarketAggregator


def test_adzuna_retries_on_429_and_succeeds():
    resp_429 = MagicMock(status_code=429, text="rate limited")
    resp_200 = MagicMock(
        status_code=200,
        json=lambda: {
            "count": 1,
            "results": [
                {
                    "id": "999",
                    "title": "Data Analyst",
                    "company": {"display_name": "Acme"},
                    "location": {"display_name": "Austin", "area": ["US", "Texas", "Austin"]},
                    "salary_min": 90000,
                    "salary_max": 110000,
                    "salary_is_predicted": "0",
                    "created": "2026-12-10T10:00:00Z",
                    "redirect_url": "https://www.adzuna.com/land/ad/999",
                    "description": "SQL and Python",
                }
            ],
        },
    )

    client_inst = MagicMock()
    client_inst.__enter__.return_value = client_inst
    client_inst.get.side_effect = [resp_429, resp_200]

    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res = AdzunaClient().fetch_postings("Data Analyst", "Austin", country="us")

    assert res["status"] == "ok"
    assert res["total_available"] == 1
    assert len(res["postings"]) == 1
    assert client_inst.get.call_count == 2


def test_adzuna_timeout_returns_graceful_error():
    client_inst = MagicMock()
    client_inst.__enter__.return_value = client_inst
    client_inst.get.side_effect = httpx.TimeoutException("Read timed out")

    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res = AdzunaClient().fetch_postings("Data Analyst", "Austin", country="us")

    assert res["status"] == "error"
    assert "Read timed out" in res["error"]
    assert res["postings"] == []


def test_unsupported_country_code_graceful():
    res = AdzunaClient().fetch_postings("Data Analyst", "Tokyo", country="jp")
    assert res["status"] == "error"
    assert "Unsupported Adzuna country code" in res["error"]
    assert res["postings"] == []


def test_merge_over_200_postings_exact_counts():
    postings = [
        RawPosting(
            id=str(i),
            title="Software Engineer",
            company=f"Company {i % 5}",
            location="Austin, TX",
            country_code="us",
            salary_min=120000 + (i % 5) * 10000,
            salary_max=140000 + (i % 5) * 10000,
            currency="USD",
        )
        for i in range(215)
    ]
    annotations = [
        PostingAnnotation(
            posting_id=str(i),
            is_relevant=True,
            relevance_reason="match",
            skills=["Python", "PostgreSQL"] if i % 2 == 0 else ["Java"],
        )
        for i in range(215)
    ]
    metrics, _ = MarketAggregator().compute_metrics(
        raw_postings=postings,
        annotations=annotations,
        raw_postings_count=220,
        total_api_reported_openings=500,
        target_currency="USD",
    )
    assert metrics.deduped_postings_count == 215
    assert metrics.relevant_postings_count == 215
    assert metrics.salary.disclosed_count == 215
    skill_map = {s.skill: s.posting_count for s in metrics.top_skills}
    assert skill_map["Python"] == 108
    assert skill_map["PostgreSQL"] == 108
    assert skill_map["Java"] == 107


def test_vague_clarifying_answer_records_assumption():
    builder = StateGraph(TalentIQState)
    builder.add_node("clarify_with_user", ClarifyWithUserNode())
    builder.add_edge(START, "clarify_with_user")
    builder.add_edge("clarify_with_user", END)
    g = builder.compile(checkpointer=MemorySaver())

    cfg = {"configurable": {"thread_id": "vague-1"}}
    paused = g.invoke(
        {
            "role": "Engineer",
            "location": "Texas",
            "clarifying_questions": ["Which engineering discipline?", "Which city?"],
            "clarifying_answers": {},
            "assumptions": [],
        },
        config=cfg,
    )
    assert "__interrupt__" in paused
    resumed = g.invoke(Command(resume=["anything", "not sure"]), config=cfg)
    assert any("vague" in a.lower() for a in resumed["assumptions"])
