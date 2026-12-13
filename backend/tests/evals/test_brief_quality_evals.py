"""Offline groundedness and calibration evaluation suite backed by Adzuna JSON fixtures."""

from __future__ import annotations

import json
from pathlib import Path

from talentiq.core.schemas import (
    HiringOutlook,
    InsightItem,
    MarketBrief,
    PostingAnnotation,
    Recommendation,
    RunNotes,
)
from talentiq.formatters.markdown import BriefFormatter
from talentiq.graph.nodes.write_brief import WriteBriefNode
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.deduper import PostingDeduplicator
from talentiq.services.market_aggregator import MarketAggregator

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "adzuna"


def test_eval_sample_fixture_groundedness_and_calibration():
    raw_payload = json.loads((FIXTURES_DIR / "sample_search_response.json").read_text(encoding="utf-8"))
    normalized = [
        p
        for p in (AdzunaClient.normalize_posting(item, "us") for item in raw_payload["results"])
        if p is not None
    ]
    assert len(normalized) == 5

    deduped, removed = PostingDeduplicator().deduplicate(normalized)
    # fx-1003 shares the canonical redirect_url with fx-1001
    assert removed == 1
    assert len(deduped) == 4

    annotations = [
        PostingAnnotation(
            posting_id="fx-1001",
            is_relevant=True,
            relevance_reason="Matches senior Python backend role",
            skills=["Python", "PostgreSQL", "Docker"],
        ),
        PostingAnnotation(
            posting_id="fx-1002",
            is_relevant=True,
            relevance_reason="Matches mid-level Python backend role",
            skills=["Python", "SQL", "AWS"],
        ),
        PostingAnnotation(
            posting_id="fx-1004",
            is_relevant=True,
            relevance_reason="Matches platform Python engineering",
            skills=["Python", "Kubernetes"],
        ),
        PostingAnnotation(
            posting_id="fx-1005",
            is_relevant=False,
            relevance_reason="Retail management",
        ),
    ]
    metrics, assumptions = MarketAggregator().compute_metrics(
        raw_postings=deduped,
        annotations=annotations,
        raw_postings_count=len(normalized),
        total_api_reported_openings=raw_payload["count"],
        target_currency="USD",
    )
    assert any("Filtered out 1 off-target" in a for a in assumptions)

    assert metrics.relevant_postings_count == 3
    # fx-1004 predicted pay excluded; only fx-1001 & fx-1002 disclosed
    assert metrics.salary.disclosed_count == 2
    assert metrics.salary.predicted_excluded_count == 1
    assert metrics.salary.sample_size_status == "insufficient"

    overstated = [
        InsightItem(category="demand", finding="Strong volume", confidence="High", supporting_postings=999),
        InsightItem(category="compensation", finding="Paid band", confidence="High", supporting_postings=20),
        InsightItem(category="skills", finding="Zero match case", confidence="High", supporting_postings=0),
    ]
    calibrated = WriteBriefNode.calibrate_insights(overstated, metrics)
    assert calibrated[0].confidence == "Low"
    assert calibrated[0].supporting_postings == 3
    assert calibrated[1].confidence == "Low"
    assert calibrated[1].supporting_postings == 2
    assert calibrated[2].supporting_postings == 0

    brief = MarketBrief(
        role="Python Backend Engineer",
        location="Austin, TX",
        country_code="us",
        currency="USD",
        generated_at="2026-12-13 15:00 UTC",
        summary="Fixture evaluation summary.",
        metrics=metrics,
        insights=calibrated,
        recommendations=Recommendation(
            suggested_job_title="Senior Python Backend Engineer",
            salary_band="Insufficient disclosed sample",
            top_skills_to_lead=["Python", "PostgreSQL", "SQL"],
            ad_positioning_note="Highlight Python backend architecture.",
        ),
        hiring_outlook=HiringOutlook(label="Competitive", reason="Evaluated on 3 relevant postings."),
        run_notes=RunNotes(
            postings_fetched_raw=len(normalized),
            postings_deduped=len(deduped),
            postings_analysed=metrics.relevant_postings_count,
            search_retries=0,
        ),
    )
    markdown = BriefFormatter().to_markdown(brief)
    assert "Python Backend Engineer" in markdown
    assert "insufficient" in markdown


def test_eval_malformed_fixture_filters_invalid_records_without_crashing():
    payload = json.loads((FIXTURES_DIR / "malformed_batch_response.json").read_text(encoding="utf-8"))
    postings = []
    skipped = 0
    for item in payload["results"]:
        try:
            postings.append(AdzunaClient.normalize_posting(item, "us"))
        except ValueError:
            skipped += 1
    assert skipped == 2
    assert len(postings) == 1
    assert postings[0].id == "bad-sal-1"
    assert postings[0].salary_min is None
    assert postings[0].salary_max is None
