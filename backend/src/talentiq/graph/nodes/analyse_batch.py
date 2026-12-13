"""LLM Send() worker node: screens relevance and extracts canonical skills for a posting batch."""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from talentiq.core.config import LLMGateway
from talentiq.core.schemas import BatchAnalysisOutput
from talentiq.core.state import BatchWorkerState
from talentiq.graph.nodes.base import BaseNode
from talentiq.prompts.templates import PromptTemplates

logger = logging.getLogger(__name__)


class AnalyseBatchNode(BaseNode):
    """Parallel Send() worker extracting per-posting relevance and canonicalized skill lists."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self._llm = llm_gateway or LLMGateway()

    def __call__(self, state: BatchWorkerState) -> dict[str, Any]:
        postings = state["postings"]
        if not postings:
            return {"batch_annotations": []}

        runnable = self._llm.structured(BatchAnalysisOutput)
        compact_items = [
            {
                "posting_id": p.id,
                "title": p.title,
                "company": p.company,
                "location": p.location,
                "description_excerpt": (p.description or "")[:650],
            }
            for p in postings
        ]
        user_prompt = (
            f"Target role: {state['role']}\n"
            f"Target location: {state['location']}\n"
            f"Seniority: {state.get('seniority') or 'any'} | Work mode: {state.get('work_mode') or 'any'}\n"
            f"Batch {state['batch_index']} of {state['total_batches']} ({len(compact_items)} postings):\n"
            f"{json.dumps(compact_items, ensure_ascii=False)}"
        )
        try:
            result: BatchAnalysisOutput = runnable.invoke(
                [
                    SystemMessage(content=PromptTemplates.ANALYSE_BATCH),
                    HumanMessage(content=user_prompt),
                ]
            )
            return {"batch_annotations": list(result.annotations or [])}
        except Exception as exc:
            logger.warning(
                "AnalyseBatchNode batch %s/%s failed: %s",
                state.get("batch_index"),
                state.get("total_batches"),
                exc,
            )
            return {
                "batch_annotations": [],
                "api_errors": [
                    f"Batch {state.get('batch_index')}/{state.get('total_batches')} LLM screening error ({type(exc).__name__}); postings retained conservatively."
                ],
            }
