"""Application configuration, currency/country constants, and OOP Gemini LLM gateway."""

from __future__ import annotations

from functools import lru_cache
from typing import TypeVar

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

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

USD_EXCHANGE_RATES: dict[str, float] = {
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

DEFAULT_BATCH_SIZE = 40
MAX_SEARCH_RETRIES = 2
MIN_RELEVANT_POSTINGS = 15
DEFAULT_TARGET_POSTINGS = 60


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str
    gemini_primary_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    gemini_tertiary_model: str = "gemini-3.6-flash"

    adzuna_app_id: str
    adzuna_app_key: str

    talentiq_db_path: str = "data/talentiq.db"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings loaded from .env."""
    return Settings()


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
        kwargs: dict[str, object] = {
            "model": model_name,
            "google_api_key": self._settings.gemini_api_key,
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
        """Return a tool-bound Gemini runnable with multi-model real-Gemini fallback."""
        primary = self.build_chat(self._settings.gemini_primary_model, temperature=temperature).bind_tools(
            tools
        )
        fallbacks = [
            self.build_chat(m, temperature=temperature).bind_tools(tools)
            for m in self._fallback_models()
        ]
        return primary.with_fallbacks(fallbacks) if fallbacks else primary

    def structured(self, schema: type[T], temperature: float | None = None):
        """Return a Pydantic structured-output runnable with retry + real Gemini fallback chain."""
        primary = (
            self.build_chat(self._settings.gemini_primary_model, temperature=temperature)
            .with_structured_output(schema)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
        )
        fallbacks = [
            self.build_chat(m, temperature=temperature)
            .with_structured_output(schema)
            .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
            for m in self._fallback_models()
        ]
        return primary.with_fallbacks(fallbacks) if fallbacks else primary

