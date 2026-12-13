"""Unit tests for AdzunaClient resilience, WriteBriefNode calibration, >200 merge, and HITL."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from talentiq.core.config import Settings
from talentiq.core.schemas import (
    InsightItem,
    MarketMetrics,
    PostingAnnotation,
    RawPosting,
    RecencyBreakdown,
    SalarySummary,
)
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes import ClarifyWithUserNode, WriteBriefNode
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.market_aggregator import MarketAggregator


def _test_settings() -> Settings:
    return Settings(
        gemini_api_key="test-gemini-key",
        adzuna_app_id="test-app-id",
        adzuna_app_key="test-app-key",
    )


def _dummy_metrics(disclosed: int, relevant: int) -> MarketMetrics:
    return MarketMetrics(
        total_api_reported_openings=relevant,
        raw_postings_fetched=relevant,
        deduped_postings_count=relevant,
        relevant_postings_count=relevant,
        recency=RecencyBreakdown(last_7_days=relevant, days_8_to_30=0, older_than_30_days=0, unknown_date=0),
        top_employers=[],
        salary=SalarySummary(
            currency="USD",
            disclosed_count=disclosed,
            total_relevant_count=relevant,
            disclosure_rate_pct=round((disclosed / relevant) * 100.0, 1) if relevant else 0.0,
            sample_size_status="sufficient" if disclosed >= 15 else ("moderate" if disclosed >= 5 else ("insufficient" if disclosed > 0 else "none")),
        ),
        top_skills=[],
    )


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
        res = AdzunaClient(settings=_test_settings()).fetch_postings("Data Analyst", "Austin", country="us")

    assert res["status"] == "ok"
    assert res["total_available"] == 1
    assert len(res["postings"]) == 1
    assert client_inst.get.call_count == 2


def test_adzuna_timeout_returns_graceful_error():
    client_inst = MagicMock()
    client_inst.__enter__.return_value = client_inst
    client_inst.get.side_effect = httpx.TimeoutException("Read timed out")

    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res = AdzunaClient(settings=_test_settings()).fetch_postings("Data Analyst", "Austin", country="us")

    assert res["status"] == "error"
    assert "Read timed out" in res["error"]
    assert res["postings"] == []


def test_adzuna_malformed_record_skipped_without_crashing_batch():
    resp_200 = MagicMock(
        status_code=200,
        json=lambda: {
            "count": "2",
            "results": [
                "not-a-dict-corrupt-item",
                {
                    "id": "200",
                    "title": "Backend Engineer",
                    "company": "StringInsteadOfDict",
                    "location": {"display_name": "Bangalore", "area": "invalid-non-list"},
                    "salary_min": "negotiable",
                    "salary_max": "NaN",
                    "salary_is_predicted": False,
                },
                {
                    "id": "201",
                    "title": "Python Engineer",
                    "company": {"display_name": "Beta"},
                    "location": {"display_name": "Pune"},
                    "salary_min": "1,200,000",
                    "salary_max": True,
                },
            ],
        },
    )

    client_inst = MagicMock()
    client_inst.__enter__.return_value = client_inst
    client_inst.get.return_value = resp_200

    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res = AdzunaClient(settings=_test_settings()).fetch_postings("Engineer", "Bangalore", country="in")

    assert res["status"] == "ok"
    assert res["skipped_malformed"] == 1
    assert len(res["postings"]) == 2
    assert res["postings"][0].company == "StringInsteadOfDict"
    assert res["postings"][0].salary_min is None
    assert res["postings"][0].salary_max is None
    assert res["postings"][1].salary_min == 1200000.0
    assert res["postings"][1].salary_max is None


def test_adzuna_unexpected_payload_shape_and_non_json_graceful():
    bad_json_resp = MagicMock(status_code=200)
    bad_json_resp.json.side_effect = ValueError("No JSON object could be decoded")

    client_inst = MagicMock()
    client_inst.__enter__.return_value = client_inst
    client_inst.get.return_value = bad_json_resp

    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res = AdzunaClient(settings=_test_settings()).fetch_postings("Engineer", "Austin", country="us")
    assert res["status"] == "error"
    assert "non-JSON" in res["error"]

    wrong_results_resp = MagicMock(status_code=200, json=lambda: {"count": 5, "results": {"unexpected": "dict"}})
    client_inst.get.return_value = wrong_results_resp
    with patch("talentiq.services.adzuna_client.httpx.Client", return_value=client_inst):
        res2 = AdzunaClient(settings=_test_settings()).fetch_postings("Engineer", "Austin", country="us")
    assert res2["status"] == "error"
    assert "Unexpected Adzuna 'results'" in res2["error"]


def test_normalize_posting_rejects_missing_id_and_title_and_negative_salary():
    with pytest.raises(ValueError):
        AdzunaClient.normalize_posting({}, "us")

    norm = AdzunaClient.normalize_posting(
        {"id": "10", "title": "QA Engineer", "salary_min": -5000, "salary_max": float("inf")},
        "us",
    )
    assert norm.salary_min is None
    assert norm.salary_max is None


def test_unsupported_country_code_graceful():
    res = AdzunaClient(settings=_test_settings()).fetch_postings("Data Analyst", "Tokyo", country="jp")
    assert res["status"] == "error"
    assert "Unsupported Adzuna country code" in res["error"]
    assert res["postings"] == []


def test_calibrate_insights_compensation_preserves_zero_and_caps_evidence():
    metrics = _dummy_metrics(disclosed=18, relevant=45)

    # Zero supporting postings MUST stay 0 and drop confidence to Low
    zero_item = InsightItem(
        category="compensation",
        finding="No pay evidence",
        confidence="High",
        supporting_postings=0,
    )
    fewer_item = InsightItem(
        category="compensation",
        finding="Thin subgroup",
        confidence="High",
        supporting_postings=4,
    )
    more_item = InsightItem(
        category="compensation",
        finding="Claimed more than disclosed",
        confidence="High",
        supporting_postings=99,
    )
    invalid_item = zero_item.model_construct(
        category="compensation",
        finding="Corrupt negative count",
        confidence="High",
        supporting_postings=-7,
        caveat=None,
    )

    calibrated = WriteBriefNode.calibrate_insights(
        [zero_item, fewer_item, more_item, invalid_item],
        metrics,
    )
    assert calibrated[0].supporting_postings == 0
    assert calibrated[0].confidence == "Low"

    assert calibrated[1].supporting_postings == 4
    assert calibrated[1].confidence == "Low"

    assert calibrated[2].supporting_postings == 18
    assert calibrated[2].confidence == "High"

    assert calibrated[3].supporting_postings == 0
    assert calibrated[3].confidence == "Low"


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
