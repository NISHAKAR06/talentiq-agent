"""Application configuration, currency/country constants, and OOP Gemini LLM gateway."""

from __future__ import annotations

import json
import logging
import math
import os
from functools import lru_cache
from typing import Any, TypeVar

from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

COUNTRY_CURRENCY: dict[str, str] = {
    "us": "USD",
    "in": "INR",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "at": "EUR",
    "be": "EUR",
    "ch": "CHF",
    "es": "EUR",
    "it": "EUR",
    "pl": "PLN",
    "nz": "NZD",
    "sg": "SGD",
    "za": "ZAR",
    "br": "BRL",
    "mx": "MXN",
}

# Static reference FX table (units of currency per 1 USD, reference snapshot).
# Can be overridden via Settings.talentiq_fx_rates / TALENTIQ_FX_RATES JSON.
DEFAULT_USD_EXCHANGE_RATES: dict[str, float] = {
    "USD": 1.0,
    "INR": 84.5,
    "GBP": 0.79,
    "EUR": 0.93,
    "CAD": 1.40,
    "AUD": 1.54,
    "SGD": 1.34,
    "CHF": 0.88,
    "NZD": 1.68,
    "PLN": 4.05,
    "ZAR": 18.0,
    "BRL": 5.80,
    "MXN": 20.2,
}
USD_EXCHANGE_RATES = DEFAULT_USD_EXCHANGE_RATES

DEFAULT_BATCH_SIZE = 40
MAX_SEARCH_RETRIES = 2
MIN_RELEVANT_POSTINGS = 15
DEFAULT_TARGET_POSTINGS = 60


def _is_placeholder(val: str) -> bool:
    cleaned = (val or "").strip()
    return not cleaned or cleaned.lower().startswith("your_")


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", repr=False)
    gemini_primary_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    gemini_tertiary_model: str = "gemini-3.6-flash"

    adzuna_app_id: str = Field(default="", repr=False)
    adzuna_app_key: str = Field(default="", repr=False)

    talentiq_db_path: str = "data/talentiq.db"
    database_url: str = Field(default="", repr=False)
    talentiq_fx_rates: str = ""
    talentiq_log_level: str = "INFO"
    talentiq_log_json: bool = False
    talentiq_cors_origins: str = ""
    talentiq_cors_origin_regex: str = r"^https://[a-zA-Z0-9-]+\.vercel\.app$"

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        cleaned = (value or "").strip().strip("'\"")
        if cleaned.startswith("postgres://"):
            cleaned = "postgresql://" + cleaned[len("postgres://") :]
        return cleaned

    @property
    def has_database_url(self) -> bool:
        """Return True when a non-placeholder PostgreSQL DATABASE_URL is configured."""
        cleaned = (self.database_url or "").strip()
        return not _is_placeholder(cleaned) and cleaned.startswith("postgresql://")

    @property
    def has_server_keys(self) -> bool:
        """Return True when server-level Gemini and Adzuna credentials are configured."""
        return not (
            _is_placeholder(self.gemini_api_key)
            or _is_placeholder(self.adzuna_app_id)
            or _is_placeholder(self.adzuna_app_key)
        )

    @model_validator(mode="after")
    def _adjust_for_serverless_fs(self) -> "Settings":
        # Vercel serverless deployments mount the app directory read-only; only /tmp is writable.
        if os.environ.get("VERCEL") and not self.has_database_url and self.talentiq_db_path == "data/talentiq.db":
            self.talentiq_db_path = "/tmp/talentiq_data/talentiq.db"
        return self

    def cors_allow_origins(self) -> list[str]:
        """Return local dev origins merged with any comma-separated TALENTIQ_CORS_ORIGINS."""
        origins = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ]
        extra = [o.strip().rstrip("/") for o in (self.talentiq_cors_origins or "").split(",") if o.strip()]
        for origin in extra:
            if origin not in origins:
                origins.append(origin)
        return origins

    def secret_values(self) -> list[str]:
        """Return active secret strings for log redaction."""
        vals = [self.gemini_api_key, self.adzuna_app_id, self.adzuna_app_key, self.database_url]
        return [v for v in vals if v and not _is_placeholder(v)]

    def require_gemini_api_key(self) -> str:
        """Return configured Gemini API key or raise an explicit configuration error."""
        if _is_placeholder(self.gemini_api_key):
            raise ValueError("GEMINI_API_KEY is not configured. Set a real key in .env or environment variables.")
        return self.gemini_api_key.strip()

    def require_adzuna_credentials(self) -> tuple[str, str]:
        """Return (app_id, app_key) or raise an explicit configuration error."""
        if _is_placeholder(self.adzuna_app_id) or _is_placeholder(self.adzuna_app_key):
            raise ValueError(
                "ADZUNA_APP_ID and ADZUNA_APP_KEY are not configured. Set them in .env or environment variables."
            )
        return self.adzuna_app_id.strip(), self.adzuna_app_key.strip()

    def get_exchange_rates(self) -> tuple[dict[str, float], str]:
        """Return (FX rates per 1 USD, source_tag) merging static defaults with env overrides."""
        rates = dict(DEFAULT_USD_EXCHANGE_RATES)
        raw = (self.talentiq_fx_rates or "").strip()
        if not raw:
            return rates, "static_reference"
        try:
            overrides = json.loads(raw)
            if isinstance(overrides, dict):
                applied = False
                for code, rate in overrides.items():
                    code_u = str(code).strip().upper()
                    if len(code_u) == 3 and isinstance(rate, (int, float)) and not isinstance(rate, bool):
                        if math.isfinite(float(rate)) and float(rate) > 0:
                            rates[code_u] = float(rate)
                            applied = True
                if applied:
                    rates["USD"] = 1.0
                    return rates, "env_configured"
        except Exception:
            logger.warning("Invalid TALENTIQ_FX_RATES JSON; falling back to static reference FX rates.")
        return rates, "static_reference"

    def validate_environment(self) -> list[str]:
        """Return startup warnings for missing optional or API configuration."""
        warnings: list[str] = []
        if _is_placeholder(self.gemini_api_key):
            warnings.append("GEMINI_API_KEY missing or placeholder; live LLM calls will fail.")
        if _is_placeholder(self.adzuna_app_id) or _is_placeholder(self.adzuna_app_key):
            warnings.append("ADZUNA_APP_ID/ADZUNA_APP_KEY missing; live job fetches will fail.")
        return warnings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings loaded from .env."""
    return Settings()


def _validate_structured_output(schema: type[T]):
    """Validate that structured LLM output is a non-None instance matching the Pydantic schema."""

    def _check(result: Any) -> T:
        if result is None:
            raise ValueError(f"LLM returned empty/None response for schema {schema.__name__}.")
        if isinstance(result, schema):
            return result
        return schema.model_validate(result)

    return RunnableLambda(_check)


class LLMGateway:
    """Encapsulates Gemini model instantiation, tool binding, and multi-model fallback chains."""

    def __init__(self, settings: Settings | None = None, timeout: float = 45.0) -> None:
        self._settings = settings or get_settings()
        self._timeout = timeout

    def build_chat(
        self,
        model_name: str,
        temperature: float | None = None,
    ) -> ChatGoogleGenerativeAI:
        """Instantiate a real ChatGoogleGenerativeAI client for the given model."""
        api_key = self._settings.require_gemini_api_key()
        kwargs: dict[str, object] = {
            "model": model_name,
            "google_api_key": api_key,
            "timeout": self._timeout,
            "max_retries": 1,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        return ChatGoogleGenerativeAI(**kwargs)

    def _fallback_models(self) -> list[str]:
        return [
            m
            for m in (self._settings.gemini_fallback_model, self._settings.gemini_tertiary_model)
            if m and m != self._settings.gemini_primary_model
        ]

    def with_tools(self, tools: list, temperature: float | None = None):
        """Return a tool-bound Gemini runnable with retry + multi-model real-Gemini fallback."""
        primary = (
            self.build_chat(self._settings.gemini_primary_model, temperature=temperature)
            .bind_tools(tools)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
        )
        fallbacks = [
            self.build_chat(m, temperature=temperature)
            .bind_tools(tools)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
            for m in self._fallback_models()
        ]
        return primary.with_fallbacks(fallbacks) if fallbacks else primary

    def structured(self, schema: type[T], temperature: float | None = None):
        """Return a Pydantic structured-output runnable with non-empty check, retry, and fallback."""
        validator = _validate_structured_output(schema)
        primary = (
            self.build_chat(self._settings.gemini_primary_model, temperature=temperature)
            .with_structured_output(schema)
            .pipe(validator)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
        )
        fallbacks = [
            self.build_chat(m, temperature=temperature)
            .with_structured_output(schema)
            .pipe(validator)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
            for m in self._fallback_models()
        ]
        return primary.with_fallbacks(fallbacks) if fallbacks else primary
