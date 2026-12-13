"""OOP LangGraph workflow assembler compiling all 13 nodes, router edges, Checkpointer, and Store."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.postgres import PostgresStore
from psycopg_pool import ConnectionPool

from talentiq.core.config import LLMGateway, Settings, get_settings
from talentiq.core.state import TalentIQState
from talentiq.core.store import PersistentPreferencesStore, create_pg_pool, open_healthy_sqlite
from talentiq.formatters.markdown import BriefFormatter
from talentiq.graph.nodes import (
    AnalyseBatchNode,
    ApprovePlanNode,
    AssessRequestNode,
    BroadenSearchNode,
    ClarifyWithUserNode,
    FetchPostingsNode,
    IntakeRequestNode,
    MergeAndComputeNode,
    PlanSearchNode,
    PrepareAnalysisNode,
    RenderOutputsNode,
    SavePreferencesNode,
    WriteBriefNode,
)
from talentiq.graph.router import GraphRouter
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.deduper import PostingDeduplicator
from talentiq.services.market_aggregator import MarketAggregator
from talentiq.services.salary_analyzer import SalaryAnalyzer


class TalentIQWorkflow:
    """Assembles and compiles the TalentIQ LangGraph StateGraph with injected OOP services."""

    def __init__(
        self,
        settings: Settings | None = None,
        llm_gateway: LLMGateway | None = None,
        adzuna_client: AdzunaClient | None = None,
        deduper: PostingDeduplicator | None = None,
        aggregator: MarketAggregator | None = None,
        formatter: BriefFormatter | None = None,
        router: GraphRouter | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm = llm_gateway or LLMGateway(self._settings)
        self._adzuna = adzuna_client or AdzunaClient(self._settings)
        self._deduper = deduper or PostingDeduplicator()
        salary_analyzer = SalaryAnalyzer(settings=self._settings)
        self._aggregator = aggregator or MarketAggregator(salary_analyzer=salary_analyzer)
        self._formatter = formatter or BriefFormatter()
        self._router = router or GraphRouter()
        self._sqlite_conn: sqlite3.Connection | None = None
        self._pg_pool: ConnectionPool | None = None

    def get_pg_pool(self) -> ConnectionPool | None:
        """Lazily create and return a shared psycopg ConnectionPool when DATABASE_URL is configured."""
        if not self._settings.has_database_url:
            return None
        if self._pg_pool is None:
            self._pg_pool = create_pg_pool(self._settings.database_url)
        return self._pg_pool

    def create_checkpointer(self, use_sqlite: bool = True):
        """Create a thread checkpointer (PostgreSQL when DATABASE_URL is set, else SqliteSaver)."""
        pg_pool = self.get_pg_pool()
        if pg_pool is not None:
            saver = PostgresSaver(pg_pool)
            saver.setup()
            return saver
        if not use_sqlite:
            return MemorySaver()
        db_path = Path(self._settings.talentiq_db_path)
        self._sqlite_conn = open_healthy_sqlite(db_path)
        return SqliteSaver(self._sqlite_conn)

    def create_store(self) -> BaseStore:
        """Create the persistent LangGraph Store for cross-run user preferences."""
        pg_pool = self.get_pg_pool()
        if pg_pool is not None:
            pg_store = PostgresStore(pg_pool)
            pg_store.setup()
            return pg_store
        db_path = Path(self._settings.talentiq_db_path)
        store_path = db_path.parent / "preferences_store.json"
        return PersistentPreferencesStore(store_path)

    def close(self) -> None:
        """Close any open SQLite or PostgreSQL pool connections cleanly on shutdown."""
        if self._sqlite_conn is not None:
            self._sqlite_conn.close()
            self._sqlite_conn = None
        if self._pg_pool is not None:
            self._pg_pool.close()
            self._pg_pool = None

    def compile(self, checkpointer=None, store: BaseStore | None = None):
        """Build and compile the StateGraph with all 13 dedicated node classes."""
        active_checkpointer = checkpointer if checkpointer is not None else self.create_checkpointer()
        active_store = store if store is not None else self.create_store()

        builder = StateGraph(TalentIQState)

        # Register 7 deterministic + 6 LLM-powered node instances
        builder.add_node("intake_request", IntakeRequestNode(store=active_store))
        builder.add_node("assess_request", AssessRequestNode(llm_gateway=self._llm))
        builder.add_node("clarify_with_user", ClarifyWithUserNode())
        builder.add_node("plan_search", PlanSearchNode(llm_gateway=self._llm))
        builder.add_node("approve_plan", ApprovePlanNode())
        builder.add_node(
            "fetch_postings",
            FetchPostingsNode(
                llm_gateway=self._llm,
                adzuna_client=self._adzuna,
                deduper=self._deduper,
            ),
        )
        builder.add_node("broaden_search", BroadenSearchNode(llm_gateway=self._llm))
        builder.add_node("prepare_analysis", PrepareAnalysisNode())
        builder.add_node("analyse_batch", AnalyseBatchNode(llm_gateway=self._llm))
        builder.add_node("merge_and_compute", MergeAndComputeNode(aggregator=self._aggregator))
        builder.add_node("write_brief", WriteBriefNode(llm_gateway=self._llm))
        builder.add_node("save_preferences", SavePreferencesNode(store=active_store))
        builder.add_node("render_outputs", RenderOutputsNode(formatter=self._formatter))

        # Wire edges & conditional routing
        builder.add_edge(START, "intake_request")
        builder.add_edge("intake_request", "assess_request")
        builder.add_conditional_edges(
            "assess_request",
            self._router.route_after_assess,
            {
                "clarify_with_user": "clarify_with_user",
                "plan_search": "plan_search",
            },
        )
        builder.add_edge("clarify_with_user", "plan_search")

        builder.add_conditional_edges(
            "plan_search",
            self._router.route_after_plan,
            {
                "approve_plan": "approve_plan",
                "fetch_postings": "fetch_postings",
            },
        )
        builder.add_conditional_edges(
            "approve_plan",
            self._router.route_after_approve,
            {
                "fetch_postings": "fetch_postings",
                "merge_and_compute": "merge_and_compute",
            },
        )

        builder.add_conditional_edges(
            "fetch_postings",
            self._router.route_after_fetch,
            {
                "broaden_search": "broaden_search",
                "prepare_analysis": "prepare_analysis",
            },
        )
        builder.add_edge("broaden_search", "fetch_postings")

        builder.add_conditional_edges(
            "prepare_analysis",
            self._router.dispatch_batches,
            ["analyse_batch", "merge_and_compute"],
        )
        builder.add_edge("analyse_batch", "merge_and_compute")

        builder.add_edge("merge_and_compute", "write_brief")
        builder.add_edge("write_brief", "save_preferences")
        builder.add_edge("save_preferences", "render_outputs")
        builder.add_edge("render_outputs", END)

        return builder.compile(checkpointer=active_checkpointer, store=active_store)


def create_checkpointer(use_sqlite: bool = True):
    """Convenience factory returning a SqliteSaver or MemorySaver checkpointer."""
    return TalentIQWorkflow().create_checkpointer(use_sqlite=use_sqlite)


def create_store() -> PersistentPreferencesStore:
    """Convenience factory returning the persistent LangGraph Store."""
    return TalentIQWorkflow().create_store()


def build_talentiq_graph(checkpointer=None, store: BaseStore | None = None):
    """Convenience factory compiling the TalentIQ StateGraph."""
    return TalentIQWorkflow().compile(checkpointer=checkpointer, store=store)
