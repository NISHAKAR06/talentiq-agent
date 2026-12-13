"""Adzuna Jobs API OOP client and LangChain @tool wrapper with retry/timeout handling."""

from __future__ import annotations

import logging
import math
from typing import Any

import httpx
from langchain_core.tools import tool
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from talentiq.core.config import COUNTRY_CURRENCY, Settings, get_settings
from talentiq.core.schemas import RawPosting

logger = logging.getLogger(__name__)

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"


class AdzunaTransientError(RuntimeError):
    """Raised on transient HTTP 429/5xx or network timeout so tenacity retries cleanly."""


def _safe_float(value: Any) -> float | None:
    """Safely parse a finite non-boolean numeric value, returning None if malformed."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            num = float(cleaned)
        except ValueError:
            return None
    else:
        return None

    if not math.isfinite(num):
        return None
    return num


def _safe_int(value: Any, default: int = 0) -> int:
    """Safely parse a non-boolean integer, returning default on malformed input."""
    parsed = _safe_float(value)
    if parsed is None:
        return default
    return int(parsed)


def _safe_str(value: Any, default: str = "") -> str:
    """Safely coerce optional scalar values to a trimmed string."""
    if value is None or isinstance(value, (dict, list, tuple)):
        return default
    return str(value).strip()


class AdzunaClient:
    """HTTP client and normalizer for live Adzuna job postings."""

    def __init__(self, settings: Settings | None = None, timeout: float = 15.0) -> None:
        self._settings = settings
        self._timeout = timeout

    @property
    def settings(self) -> Settings:
        return self._settings or get_settings()

    @staticmethod
    def normalize_posting(raw: dict[str, Any], country: str) -> RawPosting:
        """Convert a raw Adzuna JSON item into a typed RawPosting, handling messy fields safely."""
        if not isinstance(raw, dict):
            raise ValueError("Posting record must be a JSON object.")

        country_lower = (_safe_str(country, "us") or "us").lower()
        currency = COUNTRY_CURRENCY.get(country_lower, "USD")

        pid = _safe_str(raw.get("id"))
        raw_title = _safe_str(raw.get("title"))
        if not pid and not raw_title:
            raise ValueError("Posting record is missing both 'id' and 'title'.")

        company_obj = raw.get("company")
        if isinstance(company_obj, dict):
            company_name = _safe_str(company_obj.get("display_name")) or "Undisclosed Employer"
        elif isinstance(company_obj, str):
            company_name = company_obj.strip() or "Undisclosed Employer"
        else:
            company_name = "Undisclosed Employer"

        loc_obj = raw.get("location")
        if isinstance(loc_obj, dict):
            location_name = _safe_str(loc_obj.get("display_name")) or country_lower.upper()
            raw_area = loc_obj.get("area")
            location_area = (
                [_safe_str(item) for item in raw_area if _safe_str(item)]
                if isinstance(raw_area, (list, tuple))
                else []
            )
        elif isinstance(loc_obj, str):
            location_name = loc_obj.strip() or country_lower.upper()
            location_area = []
        else:
            location_name = country_lower.upper()
            location_area = []

        cat_obj = raw.get("category")
        if isinstance(cat_obj, dict):
            category_label = _safe_str(cat_obj.get("label")) or None
        elif isinstance(cat_obj, str):
            category_label = cat_obj.strip() or None
        else:
            category_label = None

        raw_predicted = raw.get("salary_is_predicted")
        if isinstance(raw_predicted, bool):
            is_predicted = raw_predicted
        else:
            is_predicted = _safe_str(raw_predicted).lower() in {"1", "true", "yes"}

        salary_min = _safe_float(raw.get("salary_min"))
        salary_max = _safe_float(raw.get("salary_max"))
        if salary_min is not None and salary_min < 0:
            salary_min = None
        if salary_max is not None and salary_max < 0:
            salary_max = None

        return RawPosting(
            id=pid or f"anon-{abs(hash((raw_title, company_name, location_name))) % 10_000_000}",
            title=raw_title or "Untitled Role",
            company=company_name,
            location=location_name,
            location_area=location_area,
            country_code=country_lower,
            created_at=_safe_str(raw.get("created")) or None,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_is_predicted=is_predicted,
            currency=currency,
            contract_time=_safe_str(raw.get("contract_time")) or None,
            contract_type=_safe_str(raw.get("contract_type")) or None,
            category=category_label,
            redirect_url=_safe_str(raw.get("redirect_url")),
            description=_safe_str(raw.get("description")),
        )

    @retry(
        retry=retry_if_exception_type(AdzunaTransientError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def _request_page(self, country: str, page: int, params: dict[str, Any]) -> dict[str, Any]:
        """Execute one HTTP GET against Adzuna with automatic retry on 429/5xx/timeouts."""
        url = f"{ADZUNA_BASE_URL}/{country}/search/{page}"
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.get(url, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise AdzunaTransientError(f"Network error contacting Adzuna: {exc}") from exc

        if response.status_code == 429 or response.status_code >= 500:
            raise AdzunaTransientError(
                f"Adzuna HTTP {response.status_code} on {country}/page={page}: {response.text[:200]}"
            )
        if response.status_code != 200:
            raise RuntimeError(
                f"Adzuna HTTP {response.status_code} on {country}/page={page}: {response.text[:200]}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError(f"Adzuna returned non-JSON response on {country}/page={page}.") from exc

        if not isinstance(payload, dict):
            raise RuntimeError(
                f"Unexpected Adzuna response shape ({type(payload).__name__}) on {country}/page={page}."
            )
        return payload

    def fetch_postings(
        self,
        query: str,
        location: str = "",
        country: str = "us",
        max_days_old: int = 30,
        page: int = 1,
        results_per_page: int = 50,
    ) -> dict[str, Any]:
        """Fetch live postings from Adzuna and return normalized RawPosting objects + metadata."""
        country_code = (country or "us").strip().lower()
        if country_code not in COUNTRY_CURRENCY:
            return {
                "status": "error",
                "error": f"Unsupported Adzuna country code '{country_code}'. Supported: {', '.join(sorted(COUNTRY_CURRENCY))}",
                "total_available": 0,
                "postings": [],
                "skipped_malformed": 0,
            }

        try:
            app_id, app_key = self.settings.require_adzuna_credentials()
        except ValueError as exc:
            return {
                "status": "error",
                "error": str(exc),
                "total_available": 0,
                "postings": [],
                "skipped_malformed": 0,
            }

        params: dict[str, Any] = {
            "app_id": app_id,
            "app_key": app_key,
            "what": (query or "").strip(),
            "results_per_page": max(1, min(int(results_per_page), 50)),
            "max_days_old": max(1, min(int(max_days_old), 180)),
            "sort_by": "relevance",
        }
        if location and location.strip():
            params["where"] = location.strip()

        try:
            payload = self._request_page(country=country_code, page=max(1, int(page)), params=params)
        except Exception as exc:
            logger.warning("Adzuna request failed: %s", exc)
            return {
                "status": "error",
                "error": str(exc),
                "total_available": 0,
                "postings": [],
                "skipped_malformed": 0,
            }

        raw_results = payload.get("results")
        if raw_results is None:
            raw_results = []
        if not isinstance(raw_results, list):
            return {
                "status": "error",
                "error": f"Unexpected Adzuna 'results' field type ({type(raw_results).__name__}).",
                "total_available": 0,
                "postings": [],
                "skipped_malformed": 0,
            }

        postings: list[RawPosting] = []
        skipped_malformed = 0
        for item in raw_results:
            try:
                postings.append(self.normalize_posting(item, country=country_code))
            except Exception as exc:
                skipped_malformed += 1
                logger.warning("Skipped malformed Adzuna posting record: %s", exc)

        total_avail = max(0, _safe_int(payload.get("count"), default=len(postings)))
        warning_msg = (
            f"Skipped {skipped_malformed} malformed posting record(s) from Adzuna page {page}."
            if skipped_malformed
            else None
        )
        return {
            "status": "ok",
            "error": warning_msg,
            "total_available": total_avail,
            "postings": postings,
            "skipped_malformed": skipped_malformed,
        }

    def as_tool(self):
        """Return a LangChain @tool bound to this AdzunaClient instance."""
        client_ref = self

        @tool
        def search_jobs(
            query: str,
            location: str = "",
            country: str = "us",
            max_days_old: int = 30,
            page: int = 1,
            results_per_page: int = 50,
        ) -> dict[str, Any]:
            """Search live job postings from the Adzuna Jobs API.

            Args:
                query: Job title or role keywords (e.g., "Data Analyst", "Software Engineer").
                location: City, metro, or state name (leave empty "" for country-wide search).
                country: Two-letter lowercase Adzuna country code (e.g., "in", "us", "gb", "ca", "au").
                max_days_old: Maximum age of postings in days (default 30, up to 180).
                page: 1-based result page number (up to 6).
                results_per_page: Number of postings per page (1 to 50, default 50).

            Returns:
                Compact search result summary including total_available, returned_count, and sample postings.
            """
            result = client_ref.fetch_postings(
                query=query,
                location=location,
                country=country,
                max_days_old=max_days_old,
                page=page,
                results_per_page=results_per_page,
            )
            postings: list[RawPosting] = result.get("postings", [])
            return {
                "status": result["status"],
                "error": result["error"],
                "query": query,
                "location": location,
                "country": country,
                "page": page,
                "total_available": result["total_available"],
                "returned_count": len(postings),
                "skipped_malformed": result.get("skipped_malformed", 0),
                "sample_titles": [p.title for p in postings[:5]],
            }

        return search_jobs


_default_client = AdzunaClient()
search_jobs = _default_client.as_tool()
