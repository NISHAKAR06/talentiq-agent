"""FastAPI OOP server exposing the TalentIQ REST API, LangGraph HITL workflows, and React UI."""

from __future__ import annotations

import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, field_validator

from talentiq.core.config import COUNTRY_CURRENCY, Settings, get_settings
from talentiq.core.logging import configure_logging, register_redacted_secrets
from talentiq.core.schemas import PostingAnnotation, RawPosting, SavedPosting
from talentiq.core.store import RunHistoryStore, SavedJobStore
from talentiq.graph.workflow import TalentIQWorkflow
from talentiq.services.adzuna_client import AdzunaClient
from talentiq.services.deduper import PostingDeduplicator
from talentiq.services.salary_analyzer import SalaryAnalyzer

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[4] / "frontend" / "dist"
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


class UpdatePreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_currency: str = Field(default="USD", min_length=3, max_length=3)
    default_country_code: str = Field(default="us", min_length=2, max_length=2)
    default_work_mode: Optional[Literal["remote", "hybrid", "onsite"]] = None
    default_require_plan_approval: bool = True
    default_target_postings: int = Field(default=60, ge=15, le=250)

    @field_validator("preferred_currency")
    @classmethod
    def _norm_currency(cls, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("Currency must be a 3-letter ISO code.")
        return cleaned

    @field_validator("default_country_code")
    @classmethod
    def _norm_country(cls, value: str) -> str:
        cleaned = (value or "us").strip().lower()
        if cleaned not in COUNTRY_CURRENCY:
            raise ValueError(f"Unsupported Adzuna country code '{cleaned}'.")
        return cleaned


class SaveJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    posting: SavedPosting


class TalentIQWebServer:
    """Encapsulates the FastAPI application, compiled LangGraph workflow, Stores, and HTTP routes."""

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
        self._adzuna = AdzunaClient(settings=self._settings)
        self._deduper = PostingDeduplicator()
        self.store = self._workflow.create_store()
        self.checkpointer = self._workflow.create_checkpointer(use_sqlite=True)
        pg_pool = self._workflow.get_pg_pool()
        workspace_db_path = Path(self._settings.talentiq_db_path).with_name("workspace.db")
        self.history_store = RunHistoryStore(workspace_db_path, pg_pool=pg_pool)
        self.saved_jobs_store = SavedJobStore(workspace_db_path, pg_pool=pg_pool)
        self.graph = self._workflow.compile(checkpointer=self.checkpointer, store=self.store)

        @asynccontextmanager
        async def lifespan(_app: FastAPI):
            for warning in self._settings.validate_environment():
                logger.warning("Startup configuration notice: %s", warning)
            yield
            self._workflow.close()
            self.history_store.close()
            self.saved_jobs_store.close()

        self.app = FastAPI(title="TalentIQ Agent API", version="0.2.0", lifespan=lifespan)
        cors_regex = (self._settings.talentiq_cors_origin_regex or "").strip() or None
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=self._settings.cors_allow_origins(),
            allow_origin_regex=cors_regex,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        if FRONTEND_DIST_DIR.exists() and (FRONTEND_DIST_DIR / "assets").exists():
            self.app.mount(
                "/assets",
                StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
                name="frontend-assets",
            )
        if STATIC_DIR.exists():
            self.app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
        self._register_routes()

    @staticmethod
    def _serialize_postings(
        raw_postings: list[Any],
        annotations: list[Any],
    ) -> list[dict[str, Any]]:
        ann_map: dict[str, PostingAnnotation] = {}
        for item in annotations or []:
            ann = item if isinstance(item, PostingAnnotation) else PostingAnnotation.model_validate(item)
            if ann.posting_id and ann.posting_id not in ann_map:
                ann_map[ann.posting_id] = ann

        serialized: list[dict[str, Any]] = []
        for raw in raw_postings or []:
            posting = raw if isinstance(raw, RawPosting) else RawPosting.model_validate(raw)
            ann = ann_map.get(posting.id)
            row = posting.model_dump()
            row["experience_level"] = SalaryAnalyzer.classify_experience_level(posting.title)
            row["is_relevant"] = ann.is_relevant if ann is not None else True
            row["relevance_reason"] = ann.relevance_reason if ann is not None else None
            row["skills"] = list(ann.skills) if ann is not None else []
            serialized.append(row)
        return serialized

    def _effective_settings(self, request: Request) -> tuple[Settings, bool]:
        updates: dict[str, str] = {}
        gemini_hdr = (request.headers.get("x-gemini-api-key") or "").strip()
        adzuna_id_hdr = (request.headers.get("x-adzuna-app-id") or "").strip()
        adzuna_key_hdr = (request.headers.get("x-adzuna-app-key") or "").strip()
        if gemini_hdr:
            updates["gemini_api_key"] = gemini_hdr
        if adzuna_id_hdr:
            updates["adzuna_app_id"] = adzuna_id_hdr
        if adzuna_key_hdr:
            updates["adzuna_app_key"] = adzuna_key_hdr
        if not updates:
            return self._settings, False
        register_redacted_secrets(updates.values())
        return self._settings.model_copy(update=updates), True

    @staticmethod
    def _ensure_credentials(settings: Settings, require_gemini: bool = True) -> None:
        try:
            settings.require_adzuna_credentials()
            if require_gemini:
                settings.require_gemini_api_key()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _resolve_graph(self, settings: Settings, has_override: bool):
        if not has_override:
            return self.graph
        req_workflow = TalentIQWorkflow(
            settings=settings,
            adzuna_client=AdzunaClient(settings=settings),
            deduper=self._deduper,
        )
        return req_workflow.compile(checkpointer=self.checkpointer, store=self.store)

    @classmethod
    def format_graph_response(cls, thread_id: str, result: dict[str, Any]) -> dict[str, Any]:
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
        postings = cls._serialize_postings(
            result.get("raw_postings") or [],
            result.get("batch_annotations") or [],
        )
        return {
            "status": "completed",
            "thread_id": thread_id,
            "brief": brief.model_dump() if brief else None,
            "markdown": result.get("brief_markdown", ""),
            "postings": postings,
        }

    def _record_run_snapshot(self, thread_id: str, user_id: str, raw_request: str, response: dict[str, Any]) -> None:
        try:
            if response.get("status") == "interrupted":
                intr = response.get("interrupt") or {}
                plan = intr.get("search_plan") or {}
                self.history_store.record_run(
                    thread_id=thread_id,
                    user_id=user_id,
                    raw_request=raw_request,
                    status="interrupted",
                    role=str(intr.get("role") or (plan.get("title_variants") or [""])[0] or ""),
                    location=str(intr.get("location") or plan.get("location") or ""),
                    country_code=str(plan.get("country_code") or ""),
                )
            elif response.get("brief"):
                brief = response["brief"]
                metrics = brief.get("metrics") or {}
                salary = metrics.get("salary") or {}
                outlook = brief.get("hiring_outlook") or {}
                self.history_store.record_run(
                    thread_id=thread_id,
                    user_id=user_id,
                    raw_request=raw_request,
                    status="completed",
                    role=str(brief.get("role") or ""),
                    location=str(brief.get("location") or ""),
                    country_code=str(brief.get("country_code") or ""),
                    currency=str(brief.get("currency") or ""),
                    relevant_postings_count=int(metrics.get("relevant_postings_count") or 0),
                    deduped_postings_count=int(metrics.get("deduped_postings_count") or 0),
                    median_pay=salary.get("median_pay"),
                    hiring_outlook=outlook.get("label"),
                )
        except Exception as exc:
            logger.warning("Failed to record run snapshot for thread %s: %s", thread_id, exc)

    def _register_routes(self) -> None:
        @self.app.get("/")
        def serve_ui():
            dist_index = FRONTEND_DIST_DIR / "index.html"
            if os.environ.get("VERCEL"):
                return JSONResponse({"service": "TalentIQ API", "status": "ok", "health": "/api/health"})
            if dist_index.exists():
                return FileResponse(dist_index)
            static_index = STATIC_DIR / "index.html"
            if static_index.exists():
                return FileResponse(static_index)
            return JSONResponse({"service": "TalentIQ API", "status": "ok", "health": "/api/health"})

        @self.app.get("/api/health")
        def health_check() -> dict[str, Any]:
            return {
                "status": "ok",
                "database": "postgres" if self._settings.has_database_url else "sqlite",
                "server_keys_configured": self._settings.has_server_keys,
                "supported_countries": sorted(COUNTRY_CURRENCY.keys()),
                "country_currency": COUNTRY_CURRENCY,
            }

        @self.app.get("/api/preferences/{user_id}")
        def get_preferences(user_id: str) -> dict[str, Any]:
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            item = self.store.get(("preferences", clean_uid), "defaults")
            return {"user_id": clean_uid, "preferences": item.value if item else {}}

        @self.app.put("/api/preferences/{user_id}")
        def update_preferences(user_id: str, body: UpdatePreferencesRequest) -> dict[str, Any]:
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            prefs = body.model_dump()
            self.store.put(("preferences", clean_uid), "defaults", prefs)
            return {"user_id": clean_uid, "preferences": prefs}

        @self.app.get("/api/runs")
        def list_runs(
            user_id: Optional[str] = Query(default=None),
            limit: int = Query(default=30, ge=1, le=100),
        ) -> dict[str, Any]:
            clean_uid: Optional[str] = None
            if user_id and user_id.strip():
                try:
                    clean_uid = validate_user_id(user_id)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"runs": self.history_store.list_runs(user_id=clean_uid, limit=limit)}

        @self.app.post("/api/runs")
        def start_run(body: StartRunRequest, request: Request) -> dict[str, Any]:
            eff_settings, has_override = self._effective_settings(request)
            self._ensure_credentials(eff_settings, require_gemini=True)
            active_graph = self._resolve_graph(eff_settings, has_override)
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
                result = active_graph.invoke(initial_state, config=config)
            except Exception:
                error_id = uuid.uuid4().hex[:8]
                logger.exception(
                    "Agent execution failed [error_id=%s] [thread_id=%s] [user_id=%s]",
                    error_id,
                    thread_id,
                    body.user_id,
                )
                raise HTTPException(
                    status_code=500,
                    detail=f"Unable to generate market brief right now (reference: {error_id}).",
                )
            formatted = self.format_graph_response(thread_id, result)
            self._record_run_snapshot(thread_id, body.user_id, body.request, formatted)
            return formatted

        @self.app.get("/api/runs/{thread_id}")
        def get_run_status(thread_id: str) -> dict[str, Any]:
            config = {"configurable": {"thread_id": thread_id}}
            snapshot = self.graph.get_state(config)
            values = dict(getattr(snapshot, "values", {}) or {})
            if not values:
                raise HTTPException(
                    status_code=404,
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
        def resume_run(thread_id: str, body: ResumeRunRequest, request: Request) -> dict[str, Any]:
            eff_settings, has_override = self._effective_settings(request)
            self._ensure_credentials(eff_settings, require_gemini=True)
            active_graph = self._resolve_graph(eff_settings, has_override)
            config = {"configurable": {"thread_id": thread_id}}
            existing_meta = self.history_store.get_run(thread_id)
            try:
                result = active_graph.invoke(Command(resume=body.payload), config=config)
            except Exception:
                error_id = uuid.uuid4().hex[:8]
                logger.exception(
                    "Failed to resume thread [error_id=%s] [thread_id=%s]",
                    error_id,
                    thread_id,
                )
                raise HTTPException(
                    status_code=500,
                    detail=f"Unable to resume run thread right now (reference: {error_id}).",
                )
            formatted = self.format_graph_response(thread_id, result)
            user_id = (existing_meta or {}).get("user_id") or str(result.get("user_id") or "default")
            raw_req = (existing_meta or {}).get("raw_request") or str(result.get("raw_request") or "")
            self._record_run_snapshot(thread_id, user_id, raw_req, formatted)
            return formatted

        @self.app.get("/api/jobs/search")
        def search_jobs_direct(
            request: Request,
            query: str = Query(min_length=1, max_length=160),
            location: str = Query(default="", max_length=120),
            country: str = Query(default="us", min_length=2, max_length=2),
            max_days_old: int = Query(default=30, ge=1, le=180),
            page: int = Query(default=1, ge=1, le=10),
            results_per_page: int = Query(default=25, ge=1, le=50),
        ) -> dict[str, Any]:
            eff_settings, has_override = self._effective_settings(request)
            self._ensure_credentials(eff_settings, require_gemini=False)
            adzuna_client = AdzunaClient(settings=eff_settings) if has_override else self._adzuna
            res = adzuna_client.fetch_postings(
                query=query,
                location=location,
                country=country.lower(),
                max_days_old=max_days_old,
                page=page,
                results_per_page=results_per_page,
            )
            deduped, removed = self._deduper.deduplicate(res.get("postings") or [])
            rows = self._serialize_postings(deduped, [])
            return {
                "status": res["status"],
                "error": res.get("error"),
                "total_available": res.get("total_available", 0),
                "duplicates_removed": removed,
                "postings": rows,
            }

        @self.app.get("/api/saved-jobs/{user_id}")
        def list_saved_jobs(user_id: str) -> dict[str, Any]:
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"user_id": clean_uid, "jobs": self.saved_jobs_store.list_saved_jobs(clean_uid)}

        @self.app.post("/api/saved-jobs/{user_id}")
        def save_job(user_id: str, body: SaveJobRequest) -> dict[str, Any]:
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            self.saved_jobs_store.save_job(clean_uid, body.posting)
            return {"status": "saved", "posting_id": body.posting.id}

        @self.app.delete("/api/saved-jobs/{user_id}/{posting_id}")
        def remove_saved_job(user_id: str, posting_id: str) -> dict[str, Any]:
            try:
                clean_uid = validate_user_id(user_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            removed = self.saved_jobs_store.remove_job(clean_uid, posting_id)
            return {"status": "deleted" if removed else "not_found", "posting_id": posting_id}

        @self.app.get("/{full_path:path}")
        def serve_spa_fallback(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            if not os.environ.get("VERCEL"):
                dist_index = FRONTEND_DIST_DIR / "index.html"
                if dist_index.exists():
                    return FileResponse(dist_index)
                static_index = STATIC_DIR / "index.html"
                if static_index.exists():
                    return FileResponse(static_index)
            raise HTTPException(status_code=404, detail="Not found.")


server = TalentIQWebServer()
app = server.app
