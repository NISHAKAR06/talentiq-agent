"""StateGraph builder wiring nodes, conditional edges, Send() batching, Checkpointer, and Store."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore

from talentiq.config import get_settings
from talentiq.graph.edges import (
    dispatch_batches,
    route_after_assess,
    route_after_fetch,
    route_after_plan,
)
from talentiq.graph.nodes import (
    analyse_batch,
    approve_plan,
    assess_request,
    broaden_search,
    clarify_with_user,
    fetch_postings,
    intake_request,
    merge_and_compute,
    plan_search,
    prepare_analysis,
    render_outputs,
    save_preferences,
    write_brief,
)
from talentiq.state import TalentIQState
from talentiq.store import PersistentPreferencesStore


def create_checkpointer(use_sqlite: bool = True):
    """Create a thread checkpointer (SqliteSaver by default so pauses survive restarts)."""
    if not use_sqlite:
        return MemorySaver()
    db_path = Path(get_settings().talentiq_db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    return SqliteSaver(conn)


def create_store() -> PersistentPreferencesStore:
    """Create the persistent LangGraph Store for cross-run user preferences."""
    db_path = Path(get_settings().talentiq_db_path)
    store_path = db_path.parent / "preferences_store.json"
    return PersistentPreferencesStore(store_path)


def build_talentiq_graph(checkpointer=None, store: BaseStore | None = None):
    """Build and compile the TalentIQ LangGraph StateGraph."""
    builder = StateGraph(TalentIQState)

    # Register all explicit nodes
    builder.add_node("intake_request", intake_request)
    builder.add_node("assess_request", assess_request)
    builder.add_node("clarify_with_user", clarify_with_user)
    builder.add_node("plan_search", plan_search)
    builder.add_node("approve_plan", approve_plan)
    builder.add_node("fetch_postings", fetch_postings)
    builder.add_node("broaden_search", broaden_search)
    builder.add_node("prepare_analysis", prepare_analysis)
    builder.add_node("analyse_batch", analyse_batch)
    builder.add_node("merge_and_compute", merge_and_compute)
    builder.add_node("write_brief", write_brief)
    builder.add_node("save_preferences", save_preferences)
    builder.add_node("render_outputs", render_outputs)

    # Deterministic & Conditional Edges
    builder.add_edge(START, "intake_request")
    builder.add_edge("intake_request", "assess_request")
    builder.add_conditional_edges(
        "assess_request",
        route_after_assess,
        {
            "clarify_with_user": "clarify_with_user",
            "plan_search": "plan_search",
        },
    )
    builder.add_edge("clarify_with_user", "plan_search")

    builder.add_conditional_edges(
        "plan_search",
        route_after_plan,
        {
            "approve_plan": "approve_plan",
            "fetch_postings": "fetch_postings",
        },
    )
    builder.add_edge("approve_plan", "fetch_postings")

    builder.add_conditional_edges(
        "fetch_postings",
        route_after_fetch,
        {
            "broaden_search": "broaden_search",
            "prepare_analysis": "prepare_analysis",
        },
    )
    builder.add_edge("broaden_search", "fetch_postings")

    # Parallel batch map-reduce via LangGraph Send API
    builder.add_conditional_edges(
        "prepare_analysis",
        dispatch_batches,
        ["analyse_batch", "merge_and_compute"],
    )
    builder.add_edge("analyse_batch", "merge_and_compute")

    builder.add_edge("merge_and_compute", "write_brief")
    builder.add_edge("write_brief", "save_preferences")
    builder.add_edge("save_preferences", "render_outputs")
    builder.add_edge("render_outputs", END)

    active_checkpointer = checkpointer if checkpointer is not None else create_checkpointer()
    active_store = store if store is not None else create_store()
    return builder.compile(checkpointer=active_checkpointer, store=active_store)

