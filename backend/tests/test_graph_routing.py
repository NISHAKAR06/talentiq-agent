"""Unit tests for GraphRouter, >200 Send() batching, and PersistentPreferencesStore."""

from __future__ import annotations

from pathlib import Path

from langgraph.types import Send

from talentiq.core.schemas import RawPosting, SearchPlan
from talentiq.core.store import PersistentPreferencesStore, open_healthy_sqlite
from talentiq.graph.router import GraphRouter


def _dummy_postings(n: int) -> list[RawPosting]:
    return [
        RawPosting(
            id=str(i),
            title="Software Engineer",
            company="Acme",
            location="Austin, TX",
            country_code="us",
        )
        for i in range(n)
    ]


def test_conditional_edges():
    router = GraphRouter()
    assert router.route_after_assess({"is_clear": False}) == "clarify_with_user"
    assert router.route_after_assess({"is_clear": True}) == "plan_search"

    assert router.route_after_plan({"require_plan_approval": True}) == "approve_plan"
    assert router.route_after_plan({"require_plan_approval": False}) == "fetch_postings"

    assert router.route_after_approve({"plan_approved": True}) == "fetch_postings"
    assert router.route_after_approve({"plan_approved": False}) == "merge_and_compute"

    plan = SearchPlan(
        title_variants=["Data Analyst"],
        location="Bangalore",
        country_code="in",
        max_days_old=30,
        target_postings=60,
        rationale="test",
    )
    assert router.route_after_fetch({"raw_postings": _dummy_postings(5), "retry_count": 0, "search_plan": plan}) == "broaden_search"
    assert router.route_after_fetch({"raw_postings": _dummy_postings(5), "retry_count": 1, "search_plan": plan}) == "broaden_search"
    assert router.route_after_fetch({"raw_postings": _dummy_postings(5), "retry_count": 2, "search_plan": plan}) == "prepare_analysis"
    assert router.route_after_fetch({"raw_postings": _dummy_postings(20), "retry_count": 0, "search_plan": plan}) == "prepare_analysis"


def test_send_batch_dispatch_over_200_postings():
    router = GraphRouter()
    sends = router.dispatch_batches(
        {
            "role": "Software Engineer",
            "location": "Austin, TX",
            "raw_postings": _dummy_postings(215),
        }
    )
    assert isinstance(sends, list)
    assert len(sends) == 6
    assert all(isinstance(s, Send) and s.node == "analyse_batch" for s in sends)
    assert sum(len(s.arg["postings"]) for s in sends) == 215


def test_send_batch_dispatch_zero_postings():
    router = GraphRouter()
    res = router.dispatch_batches({"role": "Niche", "location": "Nowhere", "raw_postings": []})
    assert res == "merge_and_compute"


def test_persistent_store_roundtrip(tmp_path: Path):
    store_file = tmp_path / "prefs.json"
    store1 = PersistentPreferencesStore(store_file)
    store1.put(("preferences", "alice"), "defaults", {"preferred_currency": "INR", "default_work_mode": "hybrid"})

    store2 = PersistentPreferencesStore(store_file)
    loaded = store2.get(("preferences", "alice"), "defaults")
    assert loaded is not None
    assert loaded.value["preferred_currency"] == "INR"
    assert loaded.value["default_work_mode"] == "hybrid"


def test_open_healthy_sqlite_recovers_from_corrupt_file(tmp_path: Path):
    db_file = tmp_path / "broken.db"
    db_file.write_bytes(b"not a valid sqlite database payload at all")
    conn = open_healthy_sqlite(db_file)
    try:
        assert conn.execute("PRAGMA quick_check;").fetchall() == [("ok",)]
        backups = list(tmp_path.glob("broken.db.corrupt.*"))
        assert len(backups) == 1
    finally:
        conn.close()
