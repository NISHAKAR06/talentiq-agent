"""LLM synthesis node: writes grounded MarketBrief with deterministic confidence clamping."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import LLMGateway
from talentiq.core.schemas import (
    BriefNarrative,
    HiringOutlook,
    InsightItem,
    MarketBrief,
    MarketMetrics,
    Recommendation,
    RunNotes,
)
from talentiq.core.state import TalentIQState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates
from talentiq.services.market_aggregator import MarketAggregator

logger = logging.getLogger(__name__)


class WriteBriefNode(BaseNode):
    """Generates Pydantic MarketBrief grounded in MarketMetrics and clamps confidence tags."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    @staticmethod
    def _coerce_non_negative_int(value: Any) -> int:
        if isinstance(value, bool) or value is None:
            return 0
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 0
        return max(0, parsed)

    @classmethod
    def calibrate_insights(
        cls,
        insights: list[InsightItem],
        metrics: MarketMetrics,
    ) -> list[InsightItem]:
        """Deterministically enforce confidence thresholds without inflating zero evidence."""
        rank = {"Low": 0, "Medium": 1, "High": 2}
        calibrated: list[InsightItem] = []

        disclosed_count = max(0, int(metrics.salary.disclosed_count))
        relevant_count = max(0, int(metrics.relevant_postings_count))

        for item in insights:
            raw_support = cls._coerce_non_negative_int(getattr(item, "supporting_postings", 0))
            if item.category == "compensation":
                eff_count = min(raw_support, disclosed_count)
                max_allowed = (
                    "High"
                    if eff_count >= 15
                    else ("Medium" if eff_count >= 5 else "Low")
                )
            else:
                eff_count = min(raw_support, relevant_count)
                max_allowed = (
                    "High"
                    if eff_count >= 30
                    else ("Medium" if eff_count >= 10 else "Low")
                )

            final_conf = item.confidence if rank[item.confidence] <= rank[max_allowed] else max_allowed
            calibrated.append(
                item.model_copy(update={"confidence": final_conf, "supporting_postings": eff_count})
            )
        return calibrated

    @staticmethod
    def _deterministic_fallback_narrative(
        role: str,
        location: str,
        metrics: MarketMetrics,
        plan_approved: bool,
        errors: list[str],
    ) -> BriefNarrative:
        """Build a strictly factual, non-fabricated narrative if plan was rejected or LLM failed."""
        if not plan_approved:
            return BriefNarrative(
                summary=(
                    f"Search execution for {role or 'the requested role'} in {location or 'target market'} "
                    "was cancelled because the proposed search plan was rejected before querying external APIs."
                ),
                insights=[
                    InsightItem(
                        category="demand",
                        finding="0 job postings gathered because the search plan was rejected prior to execution.",
                        confidence="Low",
                        supporting_postings=0,
                        caveat="Search cancelled by user during HITL plan review.",
                    ),
                    InsightItem(
                        category="compensation",
                        finding="No compensation data retrieved because search execution was cancelled.",
                        confidence="Low",
                        supporting_postings=0,
                        caveat="0 disclosed postings.",
                    ),
                    InsightItem(
                        category="skills",
                        finding="No skill extraction performed because no postings were fetched.",
                        confidence="Low",
                        supporting_postings=0,
                        caveat="0 relevant postings.",
                    ),
                ],
                recommendations=Recommendation(
                    suggested_job_title=role or "Unspecified Role",
                    salary_band="Unavailable — search plan rejected before querying job market data.",
                    top_skills_to_lead=[],
                    ad_positioning_note="Re-run with an approved search plan to gather live market evidence.",
                ),
                hiring_outlook=HiringOutlook(
                    label="Competitive",
                    reason="No live market postings retrieved due to user-cancelled search plan.",
                ),
            )

        rel = metrics.relevant_postings_count
        sal = metrics.salary
        vol_conf = "High" if rel >= 30 else ("Medium" if rel >= 10 else "Low")
        pay_conf = "High" if sal.disclosed_count >= 15 else ("Medium" if sal.disclosed_count >= 5 else "Low")
        top_skill_names = [s.skill for s in metrics.top_skills[:5]]
        salary_desc = (
            f"{sal.currency} {sal.p25_pay:,.0f} – {sal.p75_pay:,.0f} annual (median {sal.currency} {sal.median_pay:,.0f})"
            if sal.disclosed_count > 0 and sal.p25_pay and sal.p75_pay and sal.median_pay
            else "Insufficient disclosed salary data in retrieved postings."
        )
        notice = f" LLM synthesis unavailable ({'; '.join(errors[:2])})." if errors else ""

        return BriefNarrative(
            summary=(
                f"Retrieved {rel} relevant postings for {role} in {location} "
                f"from {metrics.deduped_postings_count} deduplicated listings.{notice}"
            ),
            insights=[
                InsightItem(
                    category="demand",
                    finding=f"Identified {rel} relevant job postings in {location}.",
                    confidence=vol_conf,
                    supporting_postings=rel,
                    caveat="Thin sample size (<10 postings)." if rel < 10 else None,
                ),
                InsightItem(
                    category="compensation",
                    finding=f"Disclosed compensation spans {salary_desc} across {sal.disclosed_count} posting(s).",
                    confidence=pay_conf,
                    supporting_postings=sal.disclosed_count,
                    caveat="Insufficient pay disclosure (<5 postings)." if sal.disclosed_count < 5 else None,
                ),
                InsightItem(
                    category="skills",
                    finding=(
                        f"Top extracted skills: {', '.join(top_skill_names)}."
                        if top_skill_names
                        else "No recurring technical skills extracted from retrieved postings."
                    ),
                    confidence=vol_conf,
                    supporting_postings=rel,
                    caveat="Extracted from truncated job snippets." if top_skill_names else "Insufficient data.",
                ),
            ],
            recommendations=Recommendation(
                suggested_job_title=role or "Target Role",
                salary_band=salary_desc,
                top_skills_to_lead=top_skill_names,
                ad_positioning_note="Anchor expectations directly to the verified posting volume and disclosed pay band.",
            ),
            hiring_outlook=HiringOutlook(
                label="Hard to fill" if rel < 10 else "Competitive",
                reason="Based strictly on retrieved relevant posting volume and disclosed employer supply.",
            ),
        )

    def __call__(self, state: TalentIQState) -> dict[str, Any]:
        metrics = state["computed_metrics"]
        assert metrics is not None

        qa_pairs = state.get("clarifying_answers") or {}
        extra_errors: list[str] = []
        plan_approved = state.get("plan_approved", True)

        if not plan_approved:
            narrative = self._deterministic_fallback_narrative(
                role=state["role"],
                location=state["location"],
                metrics=metrics,
                plan_approved=False,
                errors=[],
            )
        else:
            runnable = self._llm.structured(BriefNarrative)
            guidance = MarketAggregator.confidence_guidance_text(metrics)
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
            try:
                narrative = runnable.invoke(
                    [
                        SystemMessage(content=PromptTemplates.WRITE_BRIEF),
                        HumanMessage(content=prompt),
                    ]
                )
            except Exception as exc:
                logger.warning("WriteBriefNode LLM synthesis failed; using deterministic summary: %s", exc)
                err_msg = f"LLM brief synthesis fallback triggered: {type(exc).__name__}"
                extra_errors.append(err_msg)
                narrative = self._deterministic_fallback_narrative(
                    role=state["role"],
                    location=state["location"],
                    metrics=metrics,
                    plan_approved=True,
                    errors=extra_errors,
                )

        calibrated_insights = self.calibrate_insights(narrative.insights, metrics)
        all_errors = list(dict.fromkeys((state.get("api_errors") or []) + extra_errors))

        run_notes = RunNotes(
            questions_asked=list(state.get("clarifying_questions") or []),
            answers_given=dict(qa_pairs),
            postings_fetched_raw=int(state.get("raw_postings_count", 0)),
            postings_deduped=metrics.deduped_postings_count,
            postings_analysed=metrics.relevant_postings_count,
            search_retries=int(state.get("retry_count", 0)),
            broadening_applied=list(state.get("broadening_history") or []),
            assumptions=list(dict.fromkeys(state.get("assumptions") or [])),
            api_errors=all_errors,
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
        return {"market_brief": brief, "api_errors": extra_errors}
