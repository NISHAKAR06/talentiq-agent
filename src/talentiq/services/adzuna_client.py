"""Adzuna Jobs API OOP client and LangChain @tool wrapper with retry/timeout handling."""

from __future__ import annotations

import logging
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
        """Convert a raw Adzuna JSON item into a typed RawPosting."""
        country_lower = (country or "us").lower()
        currency = COUNTRY_CURRENCY.get(country_lower, "USD")

        company_obj = raw.get("company") or {}
        company_name = (company_obj.get("display_name") or "").strip() or "Undisclosed Employer"

        loc_obj = raw.get("location") or {}
        location_name = (loc_obj.get("display_name") or "").strip() or country_lower.upper()
        location_area = [str(item) for item in (loc_obj.get("area") or []) if item]

        cat_obj = raw.get("category") or {}
        category_label = (cat_obj.get("label") or "").strip() or None

        raw_predicted = raw.get("salary_is_predicted")
        is_predicted = str(raw_predicted).strip().lower() in {"1", "true", "yes"}

        salary_min = raw.get("salary_min")
        salary_max = raw.get("salary_max")

        return RawPosting(
            id=str(raw.get("id") or ""),
            title=(raw.get("title") or "").strip() or "Untitled Role",
            company=company_name,
            location=location_name,
            location_area=location_area,
            country_code=country_lower,
            created_at=raw.get("created"),
            salary_min=float(salary_min) if salary_min is not None else None,
            salary_max=float(salary_max) if salary_max is not None else None,
            salary_is_predicted=is_predicted,
            currency=currency,
            contract_time=raw.get("contract_time"),
            contract_type=raw.get("contract_type"),
            category=category_label,
            redirect_url=(raw.get("redirect_url") or "").strip(),
            description=(raw.get("description") or "").strip(),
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
        return response.json()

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
            }

        params: dict[str, Any] = {
            "app_id": self.settings.adzuna_app_id,
            "app_key": self.settings.adzuna_app_key,
            "what": query.strip(),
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
            }

        raw_results = payload.get("results") or []
        postings = [self.normalize_posting(item, country=country_code) for item in raw_results]
        return {
            "status": "ok",
            "error": None,
            "total_available": int(payload.get("count") or len(postings)),
            "postings": postings,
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
                "sample_titles": [p.title for p in postings[:5]],
            }

        return search_jobs


_default_client = AdzunaClient()
search_jobs = _default_client.as_tool()

