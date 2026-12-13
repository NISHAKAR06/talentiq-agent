-- TalentIQ Database Schema (PostgreSQL & SQLite Compatible Workspace Tables)
-- Source of truth: backend/src/talentiq/core/store.py

-- 1. Persisted workflow run summaries indexed per user for Dashboard & Saved Searches
CREATE TABLE IF NOT EXISTS run_history (
    thread_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    raw_request TEXT NOT NULL,
    status TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    country_code TEXT NOT NULL DEFAULT '',
    currency TEXT NOT NULL DEFAULT '',
    relevant_postings_count INTEGER NOT NULL DEFAULT 0,
    deduped_postings_count INTEGER NOT NULL DEFAULT 0,
    median_pay DOUBLE PRECISION,
    hiring_outlook TEXT,
    updated_at TEXT NOT NULL
);

-- 2. User-bookmarked job postings preserving experience_level & skills (SavedPosting JSON)
CREATE TABLE IF NOT EXISTS saved_jobs (
    user_id TEXT NOT NULL,
    posting_id TEXT NOT NULL,
    posting_json TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    PRIMARY KEY (user_id, posting_id)
);

-- Note on LangGraph tables:
-- When DATABASE_URL is configured (PostgreSQL / Neon):
--   PostgresSaver.setup() and PostgresStore.setup() from `langgraph-checkpoint-postgres`
--   automatically create and migrate LangGraph's `checkpoints`, `checkpoint_blobs`,
--   `checkpoint_writes`, `checkpoint_migrations`, `store`, and `store_migrations` tables.
--
-- When DATABASE_URL is unset (Local SQLite fallback):
--   SqliteSaver creates `checkpoints` and `writes` in `data/talentiq.db`,
--   `run_history` and `saved_jobs` live in `data/workspace.db`,
--   and user preference defaults persist in `data/preferences_store.json`.

