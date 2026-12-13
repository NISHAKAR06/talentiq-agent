"""Offline end-to-end LangGraph workflow & LLM reliability tests using local mocks."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from talentiq.core.config import LLMGateway, Settings, _validate_structured_output
from talentiq.core.schemas import (
    BatchAnalysisOutput,
    BriefNarrative,
    ClarificationAssessment,
    HiringOutlook,
    InsightItem,
    PostingAnnotation,
    RawPosting,
    Recommendation,
    SearchPlan,
)
from talentiq.core.store import PersistentPreferencesStore
from talentiq.graph.workflow import TalentIQWorkflow
from talentiq.services.adzuna_client import AdzunaClient


def _sample_postings(count: int, role: str = "Python Backend Engineer", loc: str = "Bangalore") -> list[RawPosting]:
    return [
        RawPosting(
            id=f"job-{i}",
            title=f"{'Senior ' if i % 3 == 0 else ''}{role} #{i}",
            company=f"TechCorp {i}",
            location=loc,
            country_code="in",
            created_at="2026-12-10T10:00:00Z",
            salary_min=1_200_000 + (i % 5) * 150_000,
            salary_max=1_600_000 + (i % 5) * 150_000,
            salary_is_predicted=False,
            currency="INR",
            redirect_url=f"https://www.adzuna.in/land/ad/{i}",
            description="Requires Python, FastAPI, PostgreSQL, Docker.",
        )
        for i in range(count)
    ]


class _FakeLLMGateway:
    """Offline deterministic replacement for LLMGateway returning validated Pydantic schemas."""

    def __init__(
        self,
        *,
        is_clear: bool = True,
        fail_batch_index: int | None = None,
        fail_brief: bool = False,
    ) -> None:
        self._is_clear = is_clear
        self._fail_batch_index = fail_batch_index
        self._fail_brief = fail_brief

    def with_tools(self, tools: list, temperature: float | None = None):
        def _invoke(messages: list[Any]):
            if any(getattr(m, "type", "") == "tool" for m in messages):
                return AIMessage(content="Finished gathering job postings.")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_jobs",
                        "args": {
                            "query": "Python Backend Engineer",
                            "location": "Bangalore",
                            "country": "in",
                            "page": 1,
                            "results_per_page": 50,
                        },
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            )

        return RunnableLambda(_invoke)

    def structured(self, schema: type, temperature: float | None = None):
        def _invoke(messages: list[Any]):
            prompt_text = "\n".join(str(getattr(m, "content", "")) for m in messages)
            if schema is ClarificationAssessment:
                if self._is_clear:
                    return ClarificationAssessment(
                        is_clear=True,
                        role="Python Backend Engineer",
                        location="Bangalore",
                        country_code="in",
                        questions=[],
                        reasoning="Role and city are specific.",
                    )
                return ClarificationAssessment(
                    is_clear=False,
                    role="Engineer",
                    location="India",
                    country_code="in",
                    questions=["Which engineering specialization?", "Which city?"],
                    reasoning="Too broad.",
                )

            if schema is SearchPlan:
                return SearchPlan(
                    title_variants=["Python Backend Engineer", "Backend Developer"],
                    location="Bangalore",
                    country_code="in",
                    max_days_old=30,
                    target_postings=60,
                    rationale="Primary backend queries.",
                )

            if schema is BatchAnalysisOutput:
                if self._fail_batch_index and f"Batch {self._fail_batch_index} of " in prompt_text:
                    raise RuntimeError("Simulated LLM transient failure on one batch")
                import json

                json_start = prompt_text.find("[")
                items = json.loads(prompt_text[json_start:]) if json_start != -1 else []
                return BatchAnalysisOutput(
                    annotations=[
                        PostingAnnotation(
                            posting_id=item["posting_id"],
                            is_relevant=True,
                            relevance_reason="Matches backend role",
                            skills=["Python", "Postgres", "Docker"],
                        )
                        for item in items
                    ]
                )

            if schema is BriefNarrative:
                if self._fail_brief:
                    raise RuntimeError("Simulated brief synthesis failure")
                return BriefNarrative(
                    summary="Strong hiring demand for Python Backend Engineers in Bangalore across multiple active firms.",
                    insights=[
                        InsightItem(
                            category="demand",
                            finding="High active supply identified.",
                            confidence="High",
                            supporting_postings=999,
                        ),
                        InsightItem(
                            category="compensation",
                            finding="Competitive annual compensation.",
                            confidence="High",
                            supporting_postings=999,
                        ),
                        InsightItem(
                            category="skills",
                            finding="Python and PostgreSQL lead demand.",
                            confidence="High",
                            supporting_postings=999,
                        ),
                    ],
                    recommendations=Recommendation(
                        suggested_job_title="Python Backend Engineer",
                        salary_band="INR 1,350,000 - INR 1,800,000 annual",
                        top_skills_to_lead=["Python", "PostgreSQL", "Docker"],
                        ad_positioning_note="Highlight backend Python architecture and Postgres scale.",
                    ),
                    hiring_outlook=HiringOutlook(
                        label="Competitive",
                        reason="Active hiring demand across enterprise teams.",
                    ),
                )

            raise AssertionError(f"Unexpected schema {schema}")

        return RunnableLambda(_invoke)


def _mock_adzuna(postings: list[RawPosting] | None = None, error: str | None = None) -> AdzunaClient:
    client = MagicMock(spec=AdzunaClient)
    client.as_tool.return_value = MagicMock()
    if error:
        client.fetch_postings.return_value = {
            "status": "error",
            "error": error,
            "total_available": 0,
            "postings": [],
            "skipped_malformed": 0,
        }
    else:
        data = postings or []
        client.fetch_postings.return_value = {
            "status": "ok",
            "error": None,
            "total_available": len(data) * 3,
            "postings": data,
            "skipped_malformed": 0,
        }
    return client


def test_offline_clear_workflow_with_send_batches_and_partial_batch_failure(tmp_path: Path):
    # 90 postings -> 3 Send() batches (40, 40, 10); batch 2 fails cleanly while batches 1 & 3 succeed
    postings = _sample_postings(90)
    workflow = TalentIQWorkflow(
        settings=Settings(talentiq_db_path=str(tmp_path / "db.sqlite")),
        llm_gateway=_FakeLLMGateway(is_clear=True, fail_batch_index=2),  # type: ignore[arg-type]
        adzuna_client=_mock_adzuna(postings),
    )
    store = PersistentPreferencesStore(tmp_path / "prefs.json")
    graph = workflow.compile(checkpointer=MemorySaver(), store=store)

    result = graph.invoke(
        {
            "user_id": "offline-user",
            "raw_request": "Python Backend Engineer, Bangalore",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": "hybrid",
            "currency": "",
            "require_plan_approval": False,
        },
        config={"configurable": {"thread_id": "off-clear-1"}},
    )

    assert "__interrupt__" not in result
    brief = result["market_brief"]
    assert brief is not None
    assert brief.currency == "INR"
    assert brief.metrics.deduped_postings_count == 90
    assert brief.metrics.relevant_postings_count == 90
    assert any("Batch 2/3 LLM screening error" in e for e in brief.run_notes.api_errors)
    assert any(seg.level == "Senior / Lead" for seg in brief.metrics.salary.experience_segments)
    # Clamped supporting_postings never exceeds real counts (999 -> 90)
    assert all(i.supporting_postings <= 90 for i in brief.insights)
    assert "## Data Provenance" in result["brief_markdown"]
    saved = store.get(("preferences", "offline-user"), "defaults")
    assert saved is not None
    assert saved.value["preferred_currency"] == "INR"
    assert saved.value["default_work_mode"] == "hybrid"


def test_offline_ambiguous_clarify_and_plan_approval_edit_flow(tmp_path: Path):
    postings = _sample_postings(25, role="Backend Software Engineer", loc="Austin")
    workflow = TalentIQWorkflow(
        settings=Settings(talentiq_db_path=str(tmp_path / "db.sqlite")),
        llm_gateway=_FakeLLMGateway(is_clear=False),  # type: ignore[arg-type]
        adzuna_client=_mock_adzuna(postings),
    )
    graph = workflow.compile(checkpointer=MemorySaver(), store=PersistentPreferencesStore(tmp_path / "prefs.json"))
    cfg = {"configurable": {"thread_id": "off-hitl-1"}}

    # Step 1 -> pauses for clarification
    step1 = graph.invoke(
        {
            "user_id": "alice",
            "raw_request": "Engineer, India",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "",
            "require_plan_approval": True,
        },
        config=cfg,
    )
    assert step1["__interrupt__"][0].value["type"] == "clarification"

    # Resume clarification -> pauses for plan approval
    step2 = graph.invoke(
        Command(resume={"Which engineering specialization?": "Backend", "Which city?": "Bangalore"}),
        config=cfg,
    )
    assert step2["__interrupt__"][0].value["type"] == "plan_approval"

    # Resume plan approval with user edits -> completes cleanly
    step3 = graph.invoke(
        Command(resume={"title_variants": ["Backend Software Engineer"], "location": "Austin"}),
        config=cfg,
    )
    assert "__interrupt__" not in step3
    brief = step3["market_brief"]
    assert brief.role == "Backend Software Engineer"
    assert brief.location == "Austin"
    assert any("edited the search plan" in a.lower() for a in brief.run_notes.assumptions)


def test_offline_plan_rejection_stops_before_calling_adzuna(tmp_path: Path):
    adzuna_mock = _mock_adzuna(_sample_postings(20))
    workflow = TalentIQWorkflow(
        settings=Settings(talentiq_db_path=str(tmp_path / "db.sqlite")),
        llm_gateway=_FakeLLMGateway(is_clear=True),  # type: ignore[arg-type]
        adzuna_client=adzuna_mock,
    )
    graph = workflow.compile(checkpointer=MemorySaver(), store=PersistentPreferencesStore(tmp_path / "prefs.json"))
    cfg = {"configurable": {"thread_id": "off-reject-1"}}

    paused = graph.invoke(
        {
            "user_id": "alice",
            "raw_request": "Python Backend Engineer, Bangalore",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "INR",
            "require_plan_approval": True,
        },
        config=cfg,
    )
    assert paused["__interrupt__"][0].value["type"] == "plan_approval"

    rejected = graph.invoke(
        Command(resume={"approved": False, "reason": "Wrong target market"}),
        config=cfg,
    )
    assert "__interrupt__" not in rejected
    assert adzuna_mock.fetch_postings.call_count == 0
    brief = rejected["market_brief"]
    assert brief.metrics.relevant_postings_count == 0
    assert any("rejected by user" in a.lower() for a in brief.run_notes.assumptions)
    assert "cancelled" in brief.summary.lower()


def test_offline_api_error_and_llm_brief_fallback_preserve_state(tmp_path: Path):
    workflow = TalentIQWorkflow(
        settings=Settings(talentiq_db_path=str(tmp_path / "db.sqlite")),
        llm_gateway=_FakeLLMGateway(is_clear=True, fail_brief=True),  # type: ignore[arg-type]
        adzuna_client=_mock_adzuna(error="Adzuna HTTP 503 Service Unavailable"),
    )
    graph = workflow.compile(checkpointer=MemorySaver(), store=PersistentPreferencesStore(tmp_path / "prefs.json"))

    res = graph.invoke(
        {
            "user_id": "alice",
            "raw_request": "Python Backend Engineer, Bangalore",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "INR",
            "require_plan_approval": False,
        },
        config={"configurable": {"thread_id": "off-err-1"}},
    )
    brief = res["market_brief"]
    assert brief is not None
    assert brief.metrics.relevant_postings_count == 0
    assert any("Adzuna HTTP 503" in e for e in brief.run_notes.api_errors)
    assert any("LLM brief synthesis fallback" in e for e in brief.run_notes.api_errors)


def test_structured_output_validator_rejects_empty_none_response():
    validator = _validate_structured_output(SearchPlan)
    with pytest.raises(ValueError, match="empty/None"):
        validator.invoke(None)

    # LLMGateway.require_gemini_api_key rejects placeholder/missing keys explicitly
    bad_settings = Settings(gemini_api_key="your_gemini_api_key_here")
    gw = LLMGateway(settings=bad_settings)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        gw.build_chat("gemini-3.5-flash-lite")

