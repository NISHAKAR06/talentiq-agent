"""Pytest session configuration keeping default offline tests isolated from live .env services."""

from __future__ import annotations

import os


def pytest_configure(config) -> None:
    markexpr = (getattr(config.option, "markexpr", "") or "").strip()
    if markexpr != "live":
        os.environ.setdefault("DATABASE_URL", "")
        if os.environ["DATABASE_URL"]:
            os.environ["DATABASE_URL"] = ""

