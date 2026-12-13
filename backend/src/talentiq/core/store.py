"""Persistent LangGraph Store and SQLite stores for run history & saved job postings."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langgraph.store.memory import InMemoryStore
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from talentiq.core.schemas import RawPosting, SavedPosting
from talentiq.services.salary_analyzer import SalaryAnalyzer

logger = logging.getLogger(__name__)


def create_pg_pool(database_url: str) -> ConnectionPool:
    """Create a PgBouncer/Neon-compatible psycopg connection pool."""
    return ConnectionPool(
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


class _SqlBackend:
    """Thin shared SQLite/PostgreSQL adapter avoiding duplicated table SQL across stores."""

    def __init__(
        self,
        db_path: str | Path = "data/workspace.db",
        database_url: str = "",
        pg_pool: ConnectionPool | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._owns_pool = False
        self._pool: ConnectionPool | None = pg_pool
        self._conn: sqlite3.Connection | None = None
        if self._pool is None and database_url:
            self._pool = create_pg_pool(database_url)
            self._owns_pool = True
        if self._pool is None:
            self._conn = open_healthy_sqlite(db_path)
            self._conn.row_factory = sqlite3.Row
        self.ph = "%s" if self._pool is not None else "?"

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        if self._pool is not None:
            with self._pool.connection() as conn:
                cur = conn.execute(sql, params)
                return int(cur.rowcount or 0)
        assert self._conn is not None
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return int(cur.rowcount or 0)

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        if self._pool is not None:
            with self._pool.connection() as conn:
                rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        assert self._conn is not None
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        if self._pool is not None:
            with self._pool.connection() as conn:
                row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None
        assert self._conn is not None
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def close(self) -> None:
        if self._owns_pool and self._pool is not None:
            self._pool.close()
            self._pool = None
        if self._conn is not None:
            with self._lock:
                self._conn.close()
                self._conn = None


def open_healthy_sqlite(db_path: str | Path) -> sqlite3.Connection:
    """Open a WAL-enabled SQLite connection with busy timeout, replacing corrupt DB files safely."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def _connect() -> sqlite3.Connection:
        conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=10000;")
        return conn

    conn = _connect()
    corrupt = False
    try:
        rows = conn.execute("PRAGMA quick_check;").fetchall()
        if not rows or rows[0][0] != "ok":
            corrupt = True
    except sqlite3.DatabaseError:
        corrupt = True

    if corrupt:
        conn.close()
        stamp = int(time.time())
        logger.warning("Corrupt SQLite file detected at %s; rotating to backup and recreating.", path)
        try:
            for suffix in ("", "-wal", "-shm"):
                target = Path(f"{path}{suffix}")
                if target.exists():
                    backup = Path(f"{target}.corrupt.{stamp}")
                    target.replace(backup)
        except OSError as exc:
            fallback = path.with_name(f"{path.stem}_recovery_{stamp}{path.suffix}")
            logger.error(
                "Corrupt SQLite file %s is locked by another process (%s); opening clean file %s instead.",
                path,
                exc,
                fallback,
            )
            path = fallback
        conn = _connect()

    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


class PersistentPreferencesStore(InMemoryStore):
    """InMemoryStore backed by a local JSON file so preferences survive process restarts."""

    def __init__(self, file_path: str | Path = "data/preferences_store.json") -> None:
        super().__init__()
        self._file_path = Path(file_path)
        self._load_from_disk()

    def _load_from_disk(self) -> None:
        if not self._file_path.exists():
            return
        try:
            data = json.loads(self._file_path.read_text(encoding="utf-8"))
        except Exception:
            return
        for entry in data.get("items", []):
            ns = tuple(entry.get("namespace", []))
            key = entry.get("key")
            val = entry.get("value")
            if ns and key and isinstance(val, dict):
                super().put(ns, key, val)

    def _flush_to_disk(self) -> None:
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for ns in self.list_namespaces():
            for item in self.search(ns, limit=100):
                items.append(
                    {
                        "namespace": list(item.namespace),
                        "key": item.key,
                        "value": item.value,
                    }
                )
        self._file_path.write_text(json.dumps({"items": items}, indent=2), encoding="utf-8")

    def put(self, namespace: tuple[str, ...], key: str, value: dict[str, Any], index=None, *, ttl=None) -> None:
        super().put(namespace, key, value, index=index, ttl=ttl)
        self._flush_to_disk()


class RunHistoryStore:
    """SQLite or PostgreSQL-backed index of executed TalentIQ runs for Dashboard and Saved Searches."""

    def __init__(
        self,
        db_path: str | Path = "data/workspace.db",
        *,
        database_url: str = "",
        pg_pool: ConnectionPool | None = None,
    ) -> None:
        self._db = _SqlBackend(db_path=db_path, database_url=database_url, pg_pool=pg_pool)
        self._db.execute(
            """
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
            )
            """
        )

    def record_run(
        self,
        *,
        thread_id: str,
        user_id: str,
        raw_request: str,
        status: str,
        role: str = "",
        location: str = "",
        country_code: str = "",
        currency: str = "",
        relevant_postings_count: int = 0,
        deduped_postings_count: int = 0,
        median_pay: float | None = None,
        hiring_outlook: str | None = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        p = self._db.ph
        placeholders = ", ".join([p] * 13)
        self._db.execute(
            f"""
            INSERT INTO run_history (
                thread_id, user_id, raw_request, status, role, location, country_code,
                currency, relevant_postings_count, deduped_postings_count, median_pay,
                hiring_outlook, updated_at
            )
            VALUES ({placeholders})
            ON CONFLICT(thread_id) DO UPDATE SET
                status=excluded.status,
                role=CASE WHEN excluded.role != '' THEN excluded.role ELSE run_history.role END,
                location=CASE WHEN excluded.location != '' THEN excluded.location ELSE run_history.location END,
                country_code=CASE WHEN excluded.country_code != '' THEN excluded.country_code ELSE run_history.country_code END,
                currency=CASE WHEN excluded.currency != '' THEN excluded.currency ELSE run_history.currency END,
                relevant_postings_count=excluded.relevant_postings_count,
                deduped_postings_count=excluded.deduped_postings_count,
                median_pay=excluded.median_pay,
                hiring_outlook=excluded.hiring_outlook,
                updated_at=excluded.updated_at
            """,
            (
                thread_id,
                user_id,
                raw_request,
                status,
                role,
                location,
                country_code,
                currency,
                int(relevant_postings_count),
                int(deduped_postings_count),
                median_pay,
                hiring_outlook,
                now_iso,
            ),
        )

    def list_runs(self, user_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 100))
        p = self._db.ph
        if user_id:
            return self._db.fetchall(
                f"SELECT * FROM run_history WHERE user_id = {p} ORDER BY updated_at DESC LIMIT {p}",
                (user_id, safe_limit),
            )
        return self._db.fetchall(
            f"SELECT * FROM run_history ORDER BY updated_at DESC LIMIT {p}",
            (safe_limit,),
        )

    def get_run(self, thread_id: str) -> dict[str, Any] | None:
        p = self._db.ph
        return self._db.fetchone(
            f"SELECT * FROM run_history WHERE thread_id = {p}",
            (thread_id,),
        )

    def close(self) -> None:
        self._db.close()


class SavedJobStore:
    """SQLite or PostgreSQL-backed bookmarked jobs table for the Job Discovery page."""

    def __init__(
        self,
        db_path: str | Path = "data/workspace.db",
        *,
        database_url: str = "",
        pg_pool: ConnectionPool | None = None,
    ) -> None:
        self._db = _SqlBackend(db_path=db_path, database_url=database_url, pg_pool=pg_pool)
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_jobs (
                user_id TEXT NOT NULL,
                posting_id TEXT NOT NULL,
                posting_json TEXT NOT NULL,
                saved_at TEXT NOT NULL,
                PRIMARY KEY (user_id, posting_id)
            )
            """
        )

    def save_job(self, user_id: str, posting: RawPosting) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = SavedPosting.model_validate(posting.model_dump())
        if not payload.experience_level:
            payload.experience_level = SalaryAnalyzer.classify_experience_level(payload.title)
        p = self._db.ph
        self._db.execute(
            f"""
            INSERT INTO saved_jobs (user_id, posting_id, posting_json, saved_at)
            VALUES ({p}, {p}, {p}, {p})
            ON CONFLICT(user_id, posting_id) DO UPDATE SET
                posting_json=excluded.posting_json,
                saved_at=excluded.saved_at
            """,
            (user_id, payload.id, payload.model_dump_json(), now_iso),
        )

    def remove_job(self, user_id: str, posting_id: str) -> bool:
        p = self._db.ph
        removed = self._db.execute(
            f"DELETE FROM saved_jobs WHERE user_id = {p} AND posting_id = {p}",
            (user_id, posting_id),
        )
        return removed > 0

    def list_saved_jobs(self, user_id: str) -> list[dict[str, Any]]:
        p = self._db.ph
        rows = self._db.fetchall(
            f"SELECT posting_json, saved_at FROM saved_jobs WHERE user_id = {p} ORDER BY saved_at DESC",
            (user_id,),
        )
        items: list[dict[str, Any]] = []
        for r in rows:
            try:
                data = json.loads(r["posting_json"])
                if not data.get("experience_level"):
                    data["experience_level"] = SalaryAnalyzer.classify_experience_level(
                        str(data.get("title") or "")
                    )
                if "skills" not in data or data["skills"] is None:
                    data["skills"] = []
                data["saved_at"] = r["saved_at"]
                items.append(data)
            except Exception:
                continue
        return items

    def close(self) -> None:
        self._db.close()
