"""Structured logging setup with automatic secret redaction for TalentIQ."""

from __future__ import annotations

import json
import logging
import re
from typing import Iterable

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]+", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(r"(app_key|api_key|google_api_key|token|secret)=([^&\s]+)", re.IGNORECASE)


class SecretRedactingFilter(logging.Filter):
    """Redacts known API keys, secrets, and bearer tokens from log records."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets: tuple[str, ...] = tuple(dict.fromkeys(s for s in secrets if s and len(s) >= 4))

    def update_secrets(self, secrets: Iterable[str]) -> None:
        self._secrets = tuple(dict.fromkeys(s for s in secrets if s and len(s) >= 4))

    def add_secrets(self, secrets: Iterable[str]) -> None:
        merged = list(self._secrets)
        for s in secrets:
            if s and len(s) >= 4 and s not in merged:
                merged.append(s)
        self._secrets = tuple(merged)

    def redact(self, text: str) -> str:
        masked = text
        for secret in self._secrets:
            if secret in masked:
                masked = masked.replace(secret, "[REDACTED]")
        masked = _BEARER_RE.sub(r"\1[REDACTED]", masked)
        masked = _QUERY_SECRET_RE.sub(r"\1=[REDACTED]", masked)
        return masked

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            clean = self.redact(rendered)
            if clean != rendered:
                record.msg = clean
                record.args = ()
        except Exception:
            pass
        return True


class StructuredFormatter(logging.Formatter):
    """Formats logs cleanly with optional structured JSON context."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("thread_id", "user_id", "node", "error_id"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_REDACT_FILTER = SecretRedactingFilter()


def configure_logging(
    level: str = "INFO",
    json_format: bool = False,
    secrets: Iterable[str] = (),
) -> SecretRedactingFilter:
    """Configure application logging with secret redaction and optional JSON format."""
    _REDACT_FILTER.update_secrets(secrets)
    pkg_logger = logging.getLogger("talentiq")
    pkg_logger.setLevel(getattr(logging, (level or "INFO").upper(), logging.INFO))

    if not pkg_logger.handlers:
        handler = logging.StreamHandler()
        handler.addFilter(_REDACT_FILTER)
        pkg_logger.addHandler(handler)

    formatter: logging.Formatter = (
        StructuredFormatter()
        if json_format
        else logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    for handler in pkg_logger.handlers:
        handler.setFormatter(formatter)
        if _REDACT_FILTER not in handler.filters:
            handler.addFilter(_REDACT_FILTER)

    return _REDACT_FILTER


def register_redacted_secrets(secrets: Iterable[str]) -> None:
    """Register transient per-request API keys for redaction without reconfiguring handlers."""
    _REDACT_FILTER.add_secrets(secrets)

