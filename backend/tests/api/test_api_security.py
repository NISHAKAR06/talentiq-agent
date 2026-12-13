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
        database_url="",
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
        assert client.get("/api/health").json()["status"] == "ok"

        pref = client.get("/api/preferences/alice")
        assert pref.status_code == 200
        assert pref.json()["preferences"]["preferred_currency"] == "INR"

        put_pref = client.put(
            "/api/preferences/alice",
            json={
                "preferred_currency": "EUR",
                "default_country_code": "de",
                "default_work_mode": "remote",
                "default_require_plan_approval": False,
                "default_target_postings": 80,
            },
        )
        assert put_pref.status_code == 200
        assert put_pref.json()["preferences"]["preferred_currency"] == "EUR"

        start = client.post("/api/runs", json={"request": "Engineer, Texas", "user_id": "alice"})
        assert start.status_code == 200
        assert start.json()["status"] == "interrupted"

        history = client.get("/api/runs", params={"user_id": "alice"})
        assert history.status_code == 200
        assert len(history.json()["runs"]) == 1
        assert history.json()["runs"][0]["thread_id"] == start.json()["thread_id"]

        save_job = client.post(
            "/api/saved-jobs/alice",
            json={
                "posting": {
                    "id": "job-101",
                    "title": "Senior Python Engineer",
                    "company": "Acme",
                    "location": "Berlin",
                    "country_code": "de",
                    "experience_level": "Senior / Lead",
                    "skills": ["Python", "FastAPI"],
                    "is_relevant": True,
                }
            },
        )
        assert save_job.status_code == 200
        saved = client.get("/api/saved-jobs/alice")
        assert saved.status_code == 200
        assert len(saved.json()["jobs"]) == 1
        assert saved.json()["jobs"][0]["experience_level"] == "Senior / Lead"
        assert saved.json()["jobs"][0]["skills"] == ["Python", "FastAPI"]

        del_job = client.delete("/api/saved-jobs/alice/job-101")
        assert del_job.status_code == 200
        assert client.get("/api/saved-jobs/alice").json()["jobs"] == []

        missing_run = client.get("/api/runs/nonexistent-thread")
        assert missing_run.status_code == 404

        unknown_api = client.get("/api/unknown-endpoint")
        assert unknown_api.status_code == 404

        spa_route = client.get("/salary")
        assert spa_route.status_code == 200
        assert "TalentIQ" in spa_route.text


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


def test_vercel_serverless_db_path_and_cors_configuration(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    vercel_settings = Settings(
        gemini_api_key="test-key",
        adzuna_app_id="test-id",
        adzuna_app_key="test-key",
        database_url="",
        talentiq_cors_origins="https://custom-talentiq.example.com/",
    )
    assert vercel_settings.talentiq_db_path == "/tmp/talentiq_data/talentiq.db"
    assert "https://custom-talentiq.example.com" in vercel_settings.cors_allow_origins()

    pg_settings = Settings(
        gemini_api_key="test-key",
        adzuna_app_id="test-id",
        adzuna_app_key="test-key",
        database_url="'postgres://user:secret_pg_pass@host.neon.tech/neondb?sslmode=require'",
    )
    assert pg_settings.has_database_url is True
    assert pg_settings.database_url == "postgresql://user:secret_pg_pass@host.neon.tech/neondb?sslmode=require"
    assert pg_settings.database_url in pg_settings.secret_values()

    monkeypatch.delenv("VERCEL", raising=False)
    srv = _build_server(tmp_path)
    with TestClient(srv.app) as client:
        assert client.get("/api/health").json()["database"] == "sqlite"
        preflight = client.options(
            "/api/health",
            headers={
                "Origin": "https://talentiq-ui.vercel.app",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "https://talentiq-ui.vercel.app"


def test_postgres_backend_wiring_with_mocked_pool(monkeypatch):
    from unittest.mock import patch

    from talentiq.core.schemas import RawPosting
    from talentiq.core.store import RunHistoryStore, SavedJobStore

    mock_conn = MagicMock()
    mock_conn.execute.return_value = MagicMock(rowcount=1, fetchall=lambda: [], fetchone=lambda: None)
    mock_pool = MagicMock()
    mock_pool.connection.return_value.__enter__.return_value = mock_conn

    history = RunHistoryStore(pg_pool=mock_pool)
    history.record_run(thread_id="t-1", user_id="u1", raw_request="Engineer, TX", status="completed")
    assert history.list_runs(user_id="u1") == []

    saved = SavedJobStore(pg_pool=mock_pool)
    saved.save_job(
        "u1",
        RawPosting(id="j-1", title="Senior Data Analyst", company="Co", location="Austin", country_code="us"),
    )
    assert any("%s" in str(call.args[0]) for call in mock_conn.execute.call_args_list)

    pg_settings = Settings(database_url="postgresql://user:pass@localhost/neondb")
    wf = TalentIQWorkflow(settings=pg_settings)
    with (
        patch("talentiq.graph.workflow.create_pg_pool", return_value=mock_pool),
        patch("talentiq.graph.workflow.PostgresSaver") as saver_cls,
        patch("talentiq.graph.workflow.PostgresStore") as store_cls,
    ):
        ckpt = wf.create_checkpointer()
        store = wf.create_store()
        assert ckpt is saver_cls.return_value
        assert store is store_cls.return_value
        saver_cls.return_value.setup.assert_called_once()
        store_cls.return_value.setup.assert_called_once()
        wf.close()
        mock_pool.close.assert_called_once()


def test_byok_request_headers_and_missing_credentials_handling(tmp_path: Path):
    from unittest.mock import patch

    no_key_settings = Settings(
        gemini_api_key="",
        adzuna_app_id="",
        adzuna_app_key="",
        talentiq_db_path=str(tmp_path / "nokey.db"),
        database_url="",
    )
    wf = TalentIQWorkflow(settings=no_key_settings)
    srv = TalentIQWebServer(workflow=wf, settings=no_key_settings)

    with TestClient(srv.app) as client:
        health = client.get("/api/health").json()
        assert health["server_keys_configured"] is False

        # Missing credentials returns 400 so UI can prompt user cleanly
        no_cred_run = client.post("/api/runs", json={"request": "Data Analyst, Bangalore"})
        assert no_cred_run.status_code == 400

        # Supplying BYOK headers unblocks /api/jobs/search cleanly with per-request AdzunaClient
        with patch("talentiq.web.app.AdzunaClient.fetch_postings") as mock_fetch:
            mock_fetch.return_value = {"status": "ok", "error": None, "total_available": 0, "postings": []}
            res = client.get(
                "/api/jobs/search",
                params={"query": "Data Analyst"},
                headers={
                    "X-Adzuna-App-Id": "user-id-1",
                    "X-Adzuna-App-Key": "user-key-secret-xyz",
                },
            )
            assert res.status_code == 200
            mock_fetch.assert_called_once()


def test_vercel_api_entrypoint_exports_fastapi_app():
    import importlib.util

    entry_path = Path(__file__).resolve().parents[2] / "main.py"
    spec = importlib.util.spec_from_file_location("vercel_main_entry", entry_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.app.title == "TalentIQ Agent API"
