"""API validation, sanitized error handling, thread status, and secret-redaction tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from talentiq.core.config import Settings
from talentiq.core.logging import SecretRedactingFilter
from talentiq.graph.workflow import TalentIQWorkflow
from talentiq.web.app import TalentIQWebServer


def _build_server(tmp_path: Path) -> TalentIQWebServer:
    settings = Settings(
        gemini_api_key="test-secret-gemini-key",
        adzuna_app_id="test-secret-app-id",
        adzuna_app_key="test-secret-app-key",
        talentiq_db_path=str(tmp_path / "talentiq.db"),
    )
    workflow = TalentIQWorkflow(settings=settings)
    return TalentIQWebServer(workflow=workflow, settings=settings)


def test_api_endpoints_and_thread_lifecycle_without_auth_gate(tmp_path: Path):
    srv = _build_server(tmp_path)
    srv.store.put(("preferences", "alice"), "defaults", {"preferred_currency": "INR"})
    srv.graph = MagicMock()
    srv.graph.invoke.return_value = {
        "__interrupt__": [{"type": "clarification", "questions": ["Which engineering field?"]}]
    }
    srv.graph.get_state.return_value = MagicMock(values={}, tasks=())

    with TestClient(srv.app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}

        pref = client.get("/api/preferences/alice")
        assert pref.status_code == 200
        assert pref.json()["preferences"]["preferred_currency"] == "INR"

        start = client.post("/api/runs", json={"request": "Engineer, Texas", "user_id": "alice"})
        assert start.status_code == 200
        assert start.json()["status"] == "interrupted"

        missing_run = client.get("/api/runs/nonexistent-thread")
        assert missing_run.status_code == 404


def test_payload_validation_and_sanitized_internal_errors(tmp_path: Path):
    srv = _build_server(tmp_path)
    srv.graph = MagicMock()
    srv.graph.invoke.side_effect = RuntimeError("BOOM test-secret-gemini-key leaked internally")

    with TestClient(srv.app) as client:
        # Extra unexpected fields rejected
        bad_extra = client.post(
            "/api/runs",
            json={"request": "Data Analyst, Bangalore", "unexpected_field": 123},
        )
        assert bad_extra.status_code == 422

        # Invalid currency rejected
        bad_curr = client.post(
            "/api/runs",
            json={"request": "Data Analyst, Bangalore", "currency": "US1"},
        )
        assert bad_curr.status_code == 422

        # Invalid user_id characters rejected
        bad_uid = client.post(
            "/api/runs",
            json={"request": "Data Analyst, Bangalore", "user_id": "../bad"},
        )
        assert bad_uid.status_code == 422
        assert client.get("/api/preferences/bad!user").status_code == 422

        # Short whitespace-only request rejected
        bad_req = client.post("/api/runs", json={"request": " a "})
        assert bad_req.status_code == 422

        # Internal exception returns safe 500 without leaking secret or raw exception text
        err_resp = client.post("/api/runs", json={"request": "Data Analyst, Bangalore"})
        assert err_resp.status_code == 500
        detail = err_resp.json()["detail"]
        assert "test-secret-gemini-key" not in detail
        assert "BOOM" not in detail
        assert "reference:" in detail


def test_secret_redacting_filter_masks_api_keys():
    filt = SecretRedactingFilter(secrets=["secret-key-1234"])
    masked = filt.redact("Failed calling key secret-key-1234 with api_key=abcxyz&app_key=zzz")
    assert "secret-key-1234" not in masked
    assert "abcxyz" not in masked
    assert "zzz" not in masked
    assert "[REDACTED]" in masked
