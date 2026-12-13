"""FastAPI OOP server exposing the TalentIQ Web UI and LangGraph HITL endpoints."""

from __future__ import annotations

import logging
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, field_validator

from talentiq.core.config import Settings, get_settings
from talentiq.core.logging import configure_logging
from talentiq.graph.workflow import TalentIQWorkflow

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"
USER_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


def validate_user_id(user_id: str) -> str:
    """Validate and normalize a user/workspace identifier."""
    cleaned = (user_id or "").strip()
    if not USER_ID_PATTERN.match(cleaned):
        raise ValueError("Invalid user_id format. Use 1-64 alphanumeric, '.', '_', or '-' characters.")
    return cleaned


class StartRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=2, max_length=500, description="Hiring request, e.g. 'Engineer, Texas'")
    user_id: str = Field(default="default", min_length=1, max_length=64)
    seniority: Optional[str] = Field(default=None, max_length=64)
    work_mode: Optional[Literal["remote", "hybrid", "onsite"]] = None
    currency: str = Field(default="", max_length=3)
    require_plan_approval: bool = True

    @field_validator("request")
    @classmethod
    def _strip_request(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Hiring request must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("user_id")
    @classmethod
    def _validate_user(cls, value: str) -> str:
        return validate_user_id(value)

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if cleaned and (len(cleaned) != 3 or not cleaned.isalpha()):
            raise ValueError("Currency must be a 3-letter ISO code (e.g. USD, INR).")
        return cleaned


class ResumeRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: Any


class TalentIQWebServer:
    """Encapsulates the FastAPI application, compiled LangGraph workflow, Store, and HTTP routes."""

    def __init__(
        self,
        workflow: TalentIQWorkflow | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        configure_logging(
            level=self._settings.talentiq_log_level,
            json_format=self._settings.talentiq_log_json,
            secrets=self._settings.secret_values(),
        )
        self._workflow = workflow or TalentIQWorkflow(settings=self._settings)
        self.store = self._workflow.create_store()
        self.checkpointer = self._workflow.create_checkpointer(use_sqlite=True)
        self.graph = self._workflow.compile(checkpointer=self.checkpointer, store=self.store)

        @asynccontextmanager
        async def lifespan(_app: FastAPI):
            for warning in self._settings.validate_environment():
                logger.warning("Startup configuration notice: %s", warning)
            yield
            self._workflow.close()

        self.app = FastAPI(title="TalentIQ Agent", version="0.1.0", lifespan=lifespan)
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
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(
                    status_code=422,
                    detail=str(exc),
                ) from exc
            item = self.store.get(("preferences", clean_uid), "defaults")
            return {"user_id": clean_uid, "preferences": item.value if item else {}}

        @self.app.post("/api/runs")
        def start_run(body: StartRunRequest) -> dict[str, Any]:
            thread_id = f"web-{uuid.uuid4().hex[:12]}"
            config = {"configurable": {"thread_id": thread_id}}
            initial_state = {
                "user_id": body.user_id,
                "raw_request": body.request,
                "role": "",
                "location": "",
                "country_code": "",
                "seniority": body.seniority or None,
                "work_mode": body.work_mode or None,
                "currency": body.currency,
                "require_plan_approval": body.require_plan_approval,
            }
            try:
                result = self.graph.invoke(initial_state, config=config)
            except Exception:
                error_id = uuid.uuid4().hex[:8]
                logger.exception(
                    "Agent execution failed [error_id=%s] [thread_id=%s] [user_id=%s]",
                    error_id,
                    thread_id,
                    body.user_id,
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Unable to generate market brief right now (reference: {error_id}).",
                )
            return self.format_graph_response(thread_id, result)

        @self.app.get("/api/runs/{thread_id}")
        def get_run_status(thread_id: str) -> dict[str, Any]:
            config = {"configurable": {"thread_id": thread_id}}
            snapshot = self.graph.get_state(config)
            values = dict(getattr(snapshot, "values", {}) or {})
            if not values:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Run thread '{thread_id}' was not found.",
                )
            interrupt_list = []
            for task in getattr(snapshot, "tasks", ()) or ():
                for intr in getattr(task, "interrupts", ()) or ():
                    interrupt_list.append(intr)
            if interrupt_list:
                values["__interrupt__"] = interrupt_list
            return self.format_graph_response(thread_id, values)

        @self.app.post("/api/runs/{thread_id}/resume")
        def resume_run(thread_id: str, body: ResumeRunRequest) -> dict[str, Any]:
            config = {"configurable": {"thread_id": thread_id}}
            try:
                result = self.graph.invoke(Command(resume=body.payload), config=config)
            except Exception:
                error_id = uuid.uuid4().hex[:8]
                logger.exception(
                    "Failed to resume thread [error_id=%s] [thread_id=%s]",
                    error_id,
                    thread_id,
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Unable to resume run thread right now (reference: {error_id}).",
                )
            return self.format_graph_response(thread_id, result)


server = TalentIQWebServer()
app = server.app
