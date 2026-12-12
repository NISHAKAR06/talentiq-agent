"""Deterministic deduplication for job postings."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from talentiq.schemas import RawPosting


def _norm_text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (value or "").lower())).strip()


def _canonical_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url.strip())
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/").lower()


def deduplicate_postings(postings: list[RawPosting]) -> tuple[list[RawPosting], int]:
    """Remove duplicate postings by ID, canonical URL, and (title, company, location).

    Returns:
        Tuple of (deduplicated postings list, number of duplicates removed).
    """
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    seen_fingerprints: set[tuple[str, str, str]] = set()
    deduped: list[RawPosting] = []

    for posting in postings:
        pid = (posting.id or "").strip()
        canon_url = _canonical_url(posting.redirect_url)
        fingerprint = (
            _norm_text(posting.title),
            _norm_text(posting.company),
            _norm_text(posting.location),
        )

        if pid and pid in seen_ids:
            continue
        if canon_url and canon_url in seen_urls:
            continue
        if fingerprint[0] and fingerprint in seen_fingerprints:
            continue

        if pid:
            seen_ids.add(pid)
        if canon_url:
            seen_urls.add(canon_url)
        if fingerprint[0]:
            seen_fingerprints.add(fingerprint)
        deduped.append(posting)

    return deduped, len(postings) - len(deduped)

