"""LLM @tool-calling node: lets Gemini invoke @tool search_jobs and deduplicates results."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from talentiq.core.config import LLMGateway
from talentiq.core.schemas import RawPosting
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.deduper import PostingDeduplicator


class FetchPostingsNode(BaseNode):
    """Binds Adzuna @tool search_jobs to Gemini so the model drives live job queries."""

    def __init__(
        self,
        llm_gateway: LLMGateway | None = None,
        adzuna_client: AdzunaClient | None = None,
        deduper: PostingDeduplicator | None = None,
        max_tool_calls: int = 6,
    ) -> None:
        self._llm = llm_gateway or LLMGateway()
        self._adzuna = adzuna_client or AdzunaClient()
        self._deduper = deduper or PostingDeduplicator()
        self._search_tool = self._adzuna.as_tool()
        self._max_tool_calls = max_tool_calls

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        plan = state["search_plan"]
        assert plan is not None

        llm_with_tools = self._llm.with_tools([self._search_tool])
        messages: list[Any] = [
            SystemMessage(content=PromptTemplates.FETCH_TOOL),
            HumanMessage(
                content=(
                    f"Execute searches for this SearchPlan:\n"
                    f"{plan.model_dump_json(indent=2)}\n\n"
                    f"Currently accumulated deduped postings from earlier steps: {len(state.get('raw_postings') or [])}.\n"
                    f"Call `search_jobs` now. Note that results_per_page max is 50; use page=1, 2, etc. if more results exist."
                )
            ),
        ]

        newly_fetched: list[RawPosting] = []
        new_errors: list[str] = []
        max_reported_total = state.get("total_api_reported_openings")
        tool_calls_executed = 0

        for turn in range(3):
            ai_msg = llm_with_tools.invoke(messages)
            messages.append(ai_msg)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []

            if not tool_calls:
                if turn == 0 and tool_calls_executed == 0:
                    messages.append(
                        HumanMessage(
                            content="Please invoke the `search_jobs` tool now using the SearchPlan parameters."
                        )
                    )
                    continue
                break

            for tc in tool_calls:
                if tool_calls_executed >= self._max_tool_calls:
                    messages.append(
                        ToolMessage(
                            tool_call_id=tc["id"],
                            content=json.dumps({"status": "skipped", "reason": "per-turn tool call cap reached"}),
                        )
                    )
                    continue

                args = tc.get("args") or {}
                res = self._adzuna.fetch_postings(
                    query=str(args.get("query") or plan.title_variants[0]),
                    location=str(args.get("location") if args.get("location") is not None else plan.location),
                    country=str(args.get("country") or plan.country_code),
                    max_days_old=int(args.get("max_days_old") or plan.max_days_old),
                    page=int(args.get("page") or 1),
                    results_per_page=int(args.get("results_per_page") or 50),
                )
                tool_calls_executed += 1

                postings: list[RawPosting] = res.get("postings", [])
                newly_fetched.extend(postings)
                if res.get("error"):
                    new_errors.append(res["error"])

                total_avail = int(res.get("total_available") or 0)
                if max_reported_total is None or total_avail > max_reported_total:
                    max_reported_total = total_avail

                compact_summary = {
                    "status": res["status"],
                    "error": res["error"],
                    "total_available": total_avail,
                    "returned_count": len(postings),
                    "sample_titles": [p.title for p in postings[:5]],
                }
                messages.append(
                    ToolMessage(tool_call_id=tc["id"], content=json.dumps(compact_summary))
                )

            if len(newly_fetched) >= plan.target_postings or tool_calls_executed >= self._max_tool_calls:
                break

        combined = list(state.get("raw_postings") or []) + newly_fetched
        deduped, _ = self._deduper.deduplicate(combined)
        total_raw_count = int(state.get("raw_postings_count", 0)) + len(newly_fetched)

        return {
            "raw_postings": deduped,
            "raw_postings_count": total_raw_count,
            "total_api_reported_openings": max_reported_total,
            "api_errors": new_errors,
        }

