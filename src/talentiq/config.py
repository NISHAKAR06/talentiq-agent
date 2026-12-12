"""Application configuration, model factories, and currency/country constants."""

from __future__ import annotations

from functools import lru_cache
from typing import TypeVar

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

T = TypeVar("T", bound=BaseModel)

# Adzuna API supported country codes -> native currency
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

# Approximate reference FX rates relative to 1 USD for cross-currency normalization.
# Any conversion performed is explicitly documented in brief RunNotes.assumptions.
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


def _build_gemini_chat(model_name: str, temperature: float | None = None, timeout: float = 45.0) -> ChatGoogleGenerativeAI:
    settings = get_settings()
    kwargs = {
        "model": model_name,
        "google_api_key": settings.gemini_api_key,
        "timeout": timeout,
        "max_retries": 1,
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    return ChatGoogleGenerativeAI(**kwargs)


def get_primary_llm(temperature: float | None = None, timeout: float = 45.0) -> ChatGoogleGenerativeAI:
    """Return the primary real Gemini chat model."""
    return _build_gemini_chat(get_settings().gemini_primary_model, temperature=temperature, timeout=timeout)


def get_fallback_llm(temperature: float | None = None, timeout: float = 45.0) -> ChatGoogleGenerativeAI:
    """Return the secondary real Gemini model used if the primary fails or hits rate limits."""
    return _build_gemini_chat(get_settings().gemini_fallback_model, temperature=temperature, timeout=timeout)


def get_tool_calling_llm(tools: list, temperature: float | None = None):
    """Return a tool-bound Gemini runnable with multi-model real-Gemini fallback."""
    settings = get_settings()
    primary = _build_gemini_chat(settings.gemini_primary_model, temperature=temperature).bind_tools(tools)
    fallbacks = [
        _build_gemini_chat(m, temperature=temperature).bind_tools(tools)
        for m in (settings.gemini_fallback_model, settings.gemini_tertiary_model)
        if m and m != settings.gemini_primary_model
    ]
    return primary.with_fallbacks(fallbacks) if fallbacks else primary


def get_structured_runnable(schema: type[T], temperature: float | None = None):
    """Return a structured-output runnable backed by primary Gemini + retry + real Gemini fallbacks."""
    settings = get_settings()
    primary = (
        _build_gemini_chat(settings.gemini_primary_model, temperature=temperature)
        .with_structured_output(schema)
        .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
    )
    fallbacks = [
        _build_gemini_chat(m, temperature=temperature)
        .with_structured_output(schema)
        .with_retry(stop_after_attempt=2, wait_exponential_jitter=True)
        for m in (settings.gemini_fallback_model, settings.gemini_tertiary_model)
        if m and m != settings.gemini_primary_model
    ]
    return primary.with_fallbacks(fallbacks) if fallbacks else primary

