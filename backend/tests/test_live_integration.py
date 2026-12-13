"""Live integration tests hitting real Gemini + real Adzuna APIs (no mock/fallback data)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from talentiq.core.store import PersistentPreferencesStore
from talentiq.graph.workflow import build_talentiq_graph
from talentiq.web.app import app


def test_fastapi_health_and_ui():
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "supported_countries" in resp.json()

    ui = client.get("/")
    assert ui.status_code == 200
    assert "TalentIQ" in ui.text
    assert ("Job Market Intelligence" in ui.text) or ("Client Market Brief Workspace" in ui.text)


@pytest.mark.live
def test_live_clear_request_skips_pause(tmp_path):
    store = PersistentPreferencesStore(tmp_path / "prefs.json")
    graph = build_talentiq_graph(checkpointer=MemorySaver(), store=store)
    config = {"configurable": {"thread_id": "live-clear-1"}}

    result = graph.invoke(
        {
            "user_id": "pytest-clear",
            "raw_request": "Data Analyst, Bangalore",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "",
            "require_plan_approval": False,
        },
        config=config,
    )

    assert "__interrupt__" not in result
    brief = result["market_brief"]
    assert brief is not None
    assert brief.run_notes.questions_asked == []
    assert brief.metrics.deduped_postings_count > 0
    assert brief.currency == "INR"
    assert len(brief.insights) >= 3
    assert brief.hiring_outlook.label in {"Favourable", "Competitive", "Hard to fill"}
    saved = store.get(("preferences", "pytest-clear"), "defaults")
    assert saved is not None
    assert saved.value["preferred_currency"] == "INR"


@pytest.mark.live
def test_live_ambiguous_request_interrupts_and_resumes(tmp_path):
    store = PersistentPreferencesStore(tmp_path / "prefs.json")
    graph = build_talentiq_graph(checkpointer=MemorySaver(), store=store)
    config = {"configurable": {"thread_id": "live-ambig-1"}}

    paused = graph.invoke(
        {
            "user_id": "pytest-ambig",
            "raw_request": "Engineer, Texas",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "",
            "require_plan_approval": False,
        },
        config=config,
    )

    assert "__interrupt__" in paused
    payload = paused["__interrupt__"][0].value
    assert payload["type"] == "clarification"
    questions = payload["questions"]
    assert 1 <= len(questions) <= 3

    answers = {
        q: ("Backend Software Engineer" if i == 0 else "Austin, TX")
        for i, q in enumerate(questions)
    }
    resumed = graph.invoke(Command(resume=answers), config=config)

    assert "__interrupt__" not in resumed
    brief = resumed["market_brief"]
    assert brief is not None
    assert brief.run_notes.questions_asked == questions
    assert brief.run_notes.answers_given == answers
    assert brief.metrics.deduped_postings_count > 0
    assert brief.currency == "USD"


@pytest.mark.live
def test_live_niche_role_triggers_broadening_max_two_retries(tmp_path):
    store = PersistentPreferencesStore(tmp_path / "prefs.json")
    graph = build_talentiq_graph(checkpointer=MemorySaver(), store=store)
    config = {"configurable": {"thread_id": "live-niche-1"}}

    result = graph.invoke(
        {
            "user_id": "pytest-niche",
            "raw_request": "Cryogenic Quantum Photonics Hardware Engineer, Cheyenne WY",
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": None,
            "work_mode": None,
            "currency": "USD",
            "require_plan_approval": False,
        },
        config=config,
    )

    assert "__interrupt__" not in result
    brief = result["market_brief"]
    assert brief is not None
    assert brief.run_notes.search_retries <= 2
    if brief.metrics.deduped_postings_count < 15:
        assert brief.run_notes.search_retries == 2
        assert len(brief.run_notes.broadening_applied) == 2
    if brief.metrics.relevant_postings_count < 10:
        assert any(i.confidence == "Low" for i in brief.insights)
