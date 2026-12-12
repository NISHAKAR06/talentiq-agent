"""FastAPI OOP server exposing the TalentIQ Web UI and LangGraph HITL endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field

from talentiq.graph.workflow import TalentIQWorkflow

STATIC_DIR = Path(__file__).parent / "static"


class StartRunRequest(BaseModel):
    request: str = Field(min_length=2, description="Hiring request, e.g. 'Engineer, Texas'")
    user_id: str = Field(default="default")
    seniority: Optional[str] = None
    work_mode: Optional[str] = None
    currency: str = ""
    require_plan_approval: bool = True


class ResumeRunRequest(BaseModel):
    payload: Any


class TalentIQWebServer:
    """Encapsulates the FastAPI application, compiled LangGraph workflow, Store, and HTTP routes."""

    def __init__(self, workflow: TalentIQWorkflow | None = None) -> None:
        self._workflow = workflow or TalentIQWorkflow()
        self.store = self._workflow.create_store()
        self.checkpointer = self._workflow.create_checkpointer(use_sqlite=True)
        self.graph = self._workflow.compile(checkpointer=self.checkpointer, store=self.store)
        self.app = FastAPI(title="TalentIQ Agent", version="0.1.0")
        self.app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
        self._register_routes()

    @staticmethod
    def format_graph_response(thread_id: str, result: dict[str, Any]) -> dict[str, Any]:
        interrupts = result.get("__interrupt__")
        if interrupts:
            first = interrupts[0]
            payload = getattr(first, "value", first)
            return {
                "status": "interrupted",
                "thread_id": thread_id,
                "interrupt": payload,
            }
        brief = result.get("market_brief")
        return {
            "status": "completed",
            "thread_id": thread_id,
            "brief": brief.model_dump() if brief else None,
            "markdown": result.get("brief_markdown", ""),
        }

    def _register_routes(self) -> None:
        @self.app.get("/")
        def serve_ui() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

        @self.app.get("/api/health")
        def health_check() -> dict[str, str]:
            return {"status": "ok"}

        @self.app.get("/api/preferences/{user_id}")
        def get_preferences(user_id: str) -> dict[str, Any]:
            item = self.store.get(("preferences", user_id), "defaults")
            return {"user_id": user_id, "preferences": item.value if item else {}}

        @self.app.post("/api/runs")
        def start_run(body: StartRunRequest) -> dict[str, Any]:
            thread_id = f"web-{uuid.uuid4().hex[:10]}"
            config = {"configurable": {"thread_id": thread_id}}
            initial_state = {
                "user_id": body.user_id,
                "raw_request": body.request.strip(),
                "role": "",
                "location": "",
                "country_code": "",
                "seniority": body.seniority or None,
                "work_mode": body.work_mode or None,
                "currency": (body.currency or "").strip().upper(),
                "require_plan_approval": body.require_plan_approval,
            }
            try:
                result = self.graph.invoke(initial_state, config=config)
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"Agent execution failed: {exc}") from exc
            return self.format_graph_response(thread_id, result)

        @self.app.post("/api/runs/{thread_id}/resume")
        def resume_run(thread_id: str, body: ResumeRunRequest) -> dict[str, Any]:
            config = {"configurable": {"thread_id": thread_id}}
            try:
                result = self.graph.invoke(Command(resume=body.payload), config=config)
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"Failed to resume thread '{thread_id}': {exc}") from exc
            return self.format_graph_response(thread_id, result)


server = TalentIQWebServer()
app = server.app
