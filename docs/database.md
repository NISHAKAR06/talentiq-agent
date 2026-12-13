---
noteId: "391558f0f70a11f1985a79868454ac47"
tags: []

---

# TalentIQ Database & Persistence Architecture

TalentIQ supports dual-mode persistence via `backend/src/talentiq/core/store.py`, `backend/src/talentiq/graph/workflow.py`, and `backend/src/talentiq/core/config.py`:
- **PostgreSQL Mode (`DATABASE_URL` configured):** Recommended for production and serverless deployments (tested live with **Neon PostgreSQL**). All 4 persistence stores connect over a shared `psycopg_pool.ConnectionPool`.
- **SQLite + JSON Mode (`DATABASE_URL` unset):** Zero-setup default for local development, offline tests, and single-container Docker deployments.

---

## 1. Persistence Components

| Component | PostgreSQL Backend (`DATABASE_URL` set) | Local / SQLite Fallback (`DATABASE_URL` unset) | Purpose |
| :--- | :--- | :--- | :--- |
| **LangGraph Checkpointer** | `PostgresSaver` (`langgraph-checkpoint-postgres`) | `SqliteSaver` (`data/talentiq.db`) | Saves step-by-step graph state, `Send()` fan-out writes, and paused HITL threads (`thread_id`) |
| **LangGraph Store** | `PostgresStore` (`langgraph-checkpoint-postgres`) | `PersistentPreferencesStore` (`data/preferences_store.json`) | Cross-run user defaults keyed by `("preferences", user_id)` / `"defaults"` |
| **Run History Index** | `run_history` table in PostgreSQL | `run_history` table in `data/workspace.db` | Fast listing of past & interrupted scans for Dashboard and Saved Searches |
| **Saved Job Bookmarks** | `saved_jobs` table in PostgreSQL | `saved_jobs` table in `data/workspace.db` | Bookmarked `SavedPosting` records preserving `experience_level` and `skills` |

---

## 2. Neon / PgBouncer Connection Pool (`create_pg_pool`)

`backend/src/talentiq/core/store.py` creates a shared pool with:

```python
ConnectionPool(
    conninfo=database_url,
    min_size=1,
    max_size=5,
    timeout=15.0,
    kwargs={
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
    },
)
```

- **`prepare_threshold=0`** disables implicit server-side prepared statements, preventing errors across Neon `-pooler` (PgBouncer transaction pooling) connections.
- **`min_size=1, max_size=5`** bounds connection count cleanly for serverless function instances.
- **URL normalization (`Settings._normalize_database_url`):** Trims whitespace/quotes and converts legacy `postgres://` URIs to `postgresql://`.
- **Secret redaction:** `Settings.database_url` uses `Field(repr=False)` and is registered inside `Settings.secret_values()` so `SecretRedactingFilter` masks credentials if an error occurs.
- **Shared server pool (`TalentIQWebServer`):** `self._workflow.get_pg_pool()` supplies a single shared `ConnectionPool` to `PostgresSaver`, `PostgresStore`, `RunHistoryStore`, and `SavedJobStore`. Both `.setup()` calls initialize LangGraph tables automatically on startup.

---

## 3. Shared SQL Adapter (`_SqlBackend`)

`RunHistoryStore` and `SavedJobStore` share `_SqlBackend` (`backend/src/talentiq/core/store.py`), avoiding duplicated SQL logic between PostgreSQL and SQLite:
- Uses `%s` parameter placeholders when `pg_pool` or `database_url` is supplied, and `?` placeholders for SQLite.
- Normalizes returned rows uniformly to `dict[str, Any]` via `dict_row` (PostgreSQL) or `sqlite3.Row` (SQLite).
- Executes standard `INSERT ... ON CONFLICT (...) DO UPDATE SET ...` upserts compatible with both engines.

---

## 4. SQLite Hardening & Corrupt-File Recovery (`open_healthy_sqlite`)

When `DATABASE_URL` is not set:
1. **Separated DB files:** LangGraph checkpoints stay in `data/talentiq.db`, while `RunHistoryStore` and `SavedJobStore` write to sibling `data/workspace.db` to avoid multi-connection contention during parallel `Send()` branches.
2. **WAL & Busy Timeout:** `open_healthy_sqlite()` configures `timeout=30.0`, `PRAGMA busy_timeout=10000`, and `PRAGMA journal_mode=WAL`.
3. **Integrity Auto-Recovery:** On open, it runs `PRAGMA quick_check`. If corruption is detected (`DatabaseError` or non-`ok` result), it closes the handle, rotates `.db`, `.db-wal`, and `.db-shm` to `.corrupt.<timestamp>` backups, and creates a fresh healthy database. If an external OS process still locks the corrupt file (`WinError 32`), it falls back to `<stem>_recovery_<timestamp>.db` and logs an error.
4. **Vercel `/tmp` Fallback:** When `VERCEL` is present without `DATABASE_URL`, `Settings._adjust_for_serverless_fs()` redirects default `"data/talentiq.db"` to `"/tmp/talentiq_data/talentiq.db"` because `/var/task` is read-only. Note that `/tmp` is ephemeral across cold starts, so `DATABASE_URL` is required for true persistence on Vercel.

---

## 5. Offline Test Isolation (`backend/tests/conftest.py`)

`pytest_configure()` ensures `os.environ["DATABASE_URL"] = ""` whenever tests run under the default offline profile (`-m 'not live'`), guaranteeing local `.env` Neon credentials are never touched during offline CI/unit runs while `-m live` retains real `.env` values.
