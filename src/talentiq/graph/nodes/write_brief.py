"""LLM synthesis node: writes grounded MarketBrief with deterministic confidence clamping."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import LLMGateway
from talentiq.core.schemas import BriefNarrative, InsightItem, MarketBrief, MarketMetrics, RunNotes
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates
from talentiq.services.market_aggregator import MarketAggregator


class WriteBriefNode(BaseNode):
    """Generates Pydantic MarketBrief grounded in MarketMetrics and clamps confidence tags."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    @staticmethod
    def calibrate_insights(
        insights: list[InsightItem],
        metrics: MarketMetrics,
    ) -> list[InsightItem]:
        """Deterministically enforce confidence thresholds so tags never overclaim evidence."""
        rank = {"Low": 0, "Medium": 1, "High": 2}
        calibrated: list[InsightItem] = []

        for item in insights:
            if item.category == "compensation":
                max_allowed = (
                    "High"
                    if metrics.salary.disclosed_count >= 15
                    else ("Medium" if metrics.salary.disclosed_count >= 5 else "Low")
                )
                eff_count = (
                    min(item.supporting_postings, metrics.salary.disclosed_count)
                    or metrics.salary.disclosed_count
                )
            else:
                eff_count = (
                    min(item.supporting_postings, metrics.relevant_postings_count)
                    if metrics.relevant_postings_count > 0
                    else 0
                )
                max_allowed = "High" if eff_count >= 30 else ("Medium" if eff_count >= 10 else "Low")

            final_conf = item.confidence if rank[item.confidence] <= rank[max_allowed] else max_allowed
            calibrated.append(
                item.model_copy(update={"confidence": final_conf, "supporting_postings": eff_count})
            )
        return calibrated

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        metrics = state["computed_metrics"]
        assert metrics is not None

        runnable = self._llm.structured(BriefNarrative)
        guidance = MarketAggregator.confidence_guidance_text(metrics)
        qa_pairs = state.get("clarifying_answers") or {}

        prompt = (
            f"Role: {state['role']}\n"
            f"Location: {state['location']} ({state['country_code'].upper()})\n"
            f"Target Currency: {state['currency']}\n"
            f"Clarifying Q&A: {json.dumps(qa_pairs, ensure_ascii=False)}\n"
            f"Search Retries Used: {state.get('retry_count', 0)}/2\n"
            f"Broadening History: {json.dumps(state.get('broadening_history') or [], ensure_ascii=False)}\n"
            f"Assumptions: {json.dumps(state.get('assumptions') or [], ensure_ascii=False)}\n"
            f"API Errors: {json.dumps(state.get('api_errors') or [], ensure_ascii=False)}\n\n"
            f"{guidance}\n\n"
            f"Exact Deterministic MarketMetrics:\n{metrics.model_dump_json(indent=2)}"
        )
        narrative: BriefNarrative = runnable.invoke(
            [
                SystemMessage(content=PromptTemplates.WRITE_BRIEF),
                HumanMessage(content=prompt),
            ]
        )

        calibrated_insights = self.calibrate_insights(narrative.insights, metrics)

        run_notes = RunNotes(
            questions_asked=list(state.get("clarifying_questions") or []),
            answers_given=dict(qa_pairs),
            postings_fetched_raw=int(state.get("raw_postings_count", 0)),
            postings_deduped=metrics.deduped_postings_count,
            postings_analysed=metrics.relevant_postings_count,
            search_retries=int(state.get("retry_count", 0)),
            broadening_applied=list(state.get("broadening_history") or []),
            assumptions=list(dict.fromkeys(state.get("assumptions") or [])),
            api_errors=list(dict.fromkeys(state.get("api_errors") or [])),
        )

        brief = MarketBrief(
            role=state["role"],
            location=state["location"],
            country_code=state["country_code"],
            currency=state["currency"],
            generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            summary=narrative.summary,
            metrics=metrics,
            insights=calibrated_insights,
            recommendations=narrative.recommendations,
            hiring_outlook=narrative.hiring_outlook,
            run_notes=run_notes,
        )
        return {"market_brief": brief}

