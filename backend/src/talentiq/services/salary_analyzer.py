"""Deterministic salary normalization (hourly/monthly/annual, FX), segmentation, and IQR service."""

from __future__ import annotations

import math
import re
from typing import Literal, Optional

from talentiq.core.config import DEFAULT_USD_EXCHANGE_RATES, Settings, get_settings
from talentiq.core.schemas import ExperienceSalarySegment, RawPosting, SalarySummary

ExperienceLevel = Literal["Entry / Junior", "Mid-Level", "Senior / Lead", "Unspecified"]

_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|manager|director|head|architect|vp|iii|iv)\b",
    re.IGNORECASE,
)
_ENTRY_RE = re.compile(
    r"\b(junior|jr\.?|entry[\s-]*level|intern|internship|trainee|graduate|apprentice|fresher|associate)\b",
    re.IGNORECASE,
)
_MID_RE = re.compile(
    r"\b(mid[\s-]*level|intermediate|level\s*(?:2|ii)|\bii\b)\b",
    re.IGNORECASE,
)

MIN_RELIABLE_SALARY_SAMPLE = 5


class SalaryAnalyzer:
    """Computes exact median, P25-P75 IQR, sample validation, and experience segmentation."""

    def __init__(
        self,
        settings: Settings | None = None,
        exchange_rates: dict[str, float] | None = None,
        fx_rate_source: Literal["static_reference", "env_configured"] | None = None,
    ) -> None:
        if exchange_rates is not None:
            self._rates = dict(exchange_rates)
            self._rates["USD"] = 1.0
            self._fx_source: Literal["static_reference", "env_configured"] = (
                fx_rate_source or "env_configured"
            )
        elif settings is not None:
            rates, src = settings.get_exchange_rates()
            self._rates = rates
            self._fx_source = "env_configured" if src == "env_configured" else "static_reference"
        else:
            try:
                rates, src = get_settings().get_exchange_rates()
                self._rates = rates
                self._fx_source = "env_configured" if src == "env_configured" else "static_reference"
            except Exception:
                self._rates = dict(DEFAULT_USD_EXCHANGE_RATES)
                self._fx_source = "static_reference"

    @property
    def exchange_rates(self) -> dict[str, float]:
        return dict(self._rates)

    @property
    def fx_rate_source(self) -> Literal["static_reference", "env_configured"]:
        return self._fx_source

    @staticmethod
    def _percentile(sorted_values: list[float], pct: float) -> float:
        """Compute linear-interpolated percentile (0..100) from a sorted non-empty list."""
        if len(sorted_values) == 1:
            return sorted_values[0]
        k = (len(sorted_values) - 1) * (pct / 100.0)
        f = int(k)
        c = min(f + 1, len(sorted_values) - 1)
        if f == c:
            return sorted_values[f]
        return sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f)

    @staticmethod
    def _annualize_value(value: float, currency: str) -> tuple[float, Optional[str]]:
        """Heuristic normalization of hourly/monthly salary values into annual pay."""
        curr = (currency or "USD").upper()
        if curr == "INR":
            if value <= 1500:
                return value * 2080.0, "hourly_to_annual"
            if value <= 150000:
                return value * 12.0, "monthly_to_annual"
            return value, None
        if curr in {"PLN", "ZAR", "BRL", "MXN"}:
            if value <= 500:
                return value * 2080.0, "hourly_to_annual"
            if value <= 40000:
                return value * 12.0, "monthly_to_annual"
            return value, None
        if value <= 300:
            return value * 2080.0, "hourly_to_annual"
        if value <= 12000:
            return value * 12.0, "monthly_to_annual"
        return value, None

    @staticmethod
    def classify_experience_level(title: str) -> ExperienceLevel:
        """Classify experience seniority deterministically from job title keywords."""
        text = (title or "").strip()
        if not text:
            return "Unspecified"
        if _SENIOR_RE.search(text):
            return "Senior / Lead"
        if _ENTRY_RE.search(text):
            return "Entry / Junior"
        if _MID_RE.search(text):
            return "Mid-Level"
        return "Unspecified"

    def _convert_currency(self, amount: float, from_currency: str, to_currency: str) -> Optional[float]:
        src = (from_currency or "USD").upper()
        dst = (to_currency or "USD").upper()
        if src == dst:
            return amount
        if src not in self._rates or dst not in self._rates:
            return None
        usd_val = amount / self._rates[src]
        return usd_val * self._rates[dst]

    def _compute_experience_segments(
        self, segmented: dict[ExperienceLevel, list[float]]
    ) -> list[ExperienceSalarySegment]:
        order: tuple[ExperienceLevel, ...] = (
            "Entry / Junior",
            "Mid-Level",
            "Senior / Lead",
            "Unspecified",
        )
        results: list[ExperienceSalarySegment] = []
        for level in order:
            vals = sorted(segmented.get(level) or [])
            if not vals:
                continue
            results.append(
                ExperienceSalarySegment(
                    level=level,
                    disclosed_count=len(vals),
                    median_pay=round(self._percentile(vals, 50.0), 0),
                    p25_pay=round(self._percentile(vals, 25.0), 0) if len(vals) >= 2 else None,
                    p75_pay=round(self._percentile(vals, 75.0), 0) if len(vals) >= 2 else None,
                )
            )
        return results

    def summarize(
        self,
        postings: list[RawPosting],
        target_currency: str,
    ) -> tuple[SalarySummary, list[str]]:
        """Compute SalarySummary in target_currency (annual) plus explicit normalization assumptions."""
        dst_currency = (target_currency or "USD").upper()
        assumptions: list[str] = []
        midpoints: list[float] = []
        segmented: dict[ExperienceLevel, list[float]] = {}
        predicted_excluded = 0
        zero_bound_cleaned = 0
        hourly_converted = 0
        monthly_converted = 0
        fx_pairs_used: set[tuple[str, str]] = set()
        unsupported_currencies: set[str] = set()
        outliers_dropped = 0

        for p in postings:
            if p.salary_is_predicted:
                predicted_excluded += 1
                continue

            raw_min = p.salary_min if (p.salary_min is not None and math.isfinite(p.salary_min)) else None
            raw_max = p.salary_max if (p.salary_max is not None and math.isfinite(p.salary_max)) else None

            s_min = raw_min if (raw_min is not None and raw_min > 0) else None
            s_max = raw_max if (raw_max is not None and raw_max > 0) else None
            if (raw_min is not None and raw_min <= 0) or (raw_max is not None and raw_max <= 0):
                zero_bound_cleaned += 1

            if s_min is None and s_max is None:
                continue

            if s_min is not None and s_max is not None:
                raw_mid = (min(s_min, s_max) + max(s_min, s_max)) / 2.0
            else:
                raw_mid = s_min if s_min is not None else float(s_max)

            annual_native, period_note = self._annualize_value(raw_mid, p.currency)
            if period_note == "hourly_to_annual":
                hourly_converted += 1
            elif period_note == "monthly_to_annual":
                monthly_converted += 1

            converted = self._convert_currency(annual_native, p.currency, dst_currency)
            if converted is None:
                unsupported_currencies.add((p.currency or "UNKNOWN").upper())
                continue
            if p.currency.upper() != dst_currency:
                fx_pairs_used.add((p.currency.upper(), dst_currency))

            usd_equiv = self._convert_currency(converted, dst_currency, "USD")
            if usd_equiv is None:
                usd_equiv = converted
            if usd_equiv < 2000 or usd_equiv > 2_000_000:
                outliers_dropped += 1
                continue

            rounded = round(converted, 2)
            midpoints.append(rounded)
            level = self.classify_experience_level(p.title)
            segmented.setdefault(level, []).append(rounded)

        total_relevant = len(postings)
        disclosed_count = len(midpoints)
        disclosure_pct = round((disclosed_count / total_relevant) * 100.0, 1) if total_relevant else 0.0

        if disclosed_count == 0:
            sample_status: Literal["none", "insufficient", "moderate", "sufficient"] = "none"
        elif disclosed_count < MIN_RELIABLE_SALARY_SAMPLE:
            sample_status = "insufficient"
        elif disclosed_count < 15:
            sample_status = "moderate"
        else:
            sample_status = "sufficient"

        if predicted_excluded:
            assumptions.append(
                f"Excluded {predicted_excluded} posting(s) with Adzuna-predicted salaries from disclosed pay stats."
            )
        if zero_bound_cleaned:
            assumptions.append(
                f"Ignored non-positive (<=0) lower/upper salary bounds on {zero_bound_cleaned} posting(s)."
            )
        if hourly_converted:
            assumptions.append(
                f"Annualized {hourly_converted} likely hourly pay posting(s) using 2,080 hours/year."
            )
        if monthly_converted:
            assumptions.append(
                f"Annualized {monthly_converted} likely monthly pay posting(s) using 12 months/year."
            )
        fx_label = "configured FX overrides" if self._fx_source == "env_configured" else "static reference FX table"
        for src, dst in sorted(fx_pairs_used):
            assumptions.append(
                f"Converted {src} salaries to {dst} using {fx_label} (1 USD = {self._rates[src]} {src}, {self._rates[dst]} {dst})."
            )
        if unsupported_currencies:
            assumptions.append(
                f"Skipped disclosed salaries in unsupported FX currency code(s): {', '.join(sorted(unsupported_currencies))}."
            )
        if outliers_dropped:
            assumptions.append(
                f"Excluded {outliers_dropped} outlier salary value(s) outside $2k–$2M USD annual equivalent."
            )

        if not midpoints:
            return (
                SalarySummary(
                    currency=dst_currency,
                    period="annual",
                    disclosed_count=0,
                    total_relevant_count=total_relevant,
                    disclosure_rate_pct=0.0,
                    sample_size_status=sample_status,
                    fx_rate_source=self._fx_source,
                    predicted_excluded_count=predicted_excluded,
                    experience_segments=[],
                ),
                assumptions,
            )

        midpoints.sort()
        p25 = round(self._percentile(midpoints, 25.0), 0)
        median = round(self._percentile(midpoints, 50.0), 0)
        p75 = round(self._percentile(midpoints, 75.0), 0)

        if len(midpoints) >= 8:
            iqr = p75 - p25
            if iqr > 0:
                lower_fence = p25 - 3.0 * iqr
                upper_fence = p75 + 3.0 * iqr
                extreme_count = sum(1 for v in midpoints if v < lower_fence or v > upper_fence)
                if extreme_count:
                    assumptions.append(
                        f"Detected {extreme_count} statistical skew outlier(s) beyond 3.0×IQR; median/IQR remain robust."
                    )

        if sample_status == "insufficient":
            assumptions.append(
                f"Disclosed salary sample is thin ({disclosed_count} posting(s) < {MIN_RELIABLE_SALARY_SAMPLE}); percentiles are directional only."
            )

        return (
            SalarySummary(
                currency=dst_currency,
                period="annual",
                disclosed_count=disclosed_count,
                total_relevant_count=total_relevant,
                disclosure_rate_pct=disclosure_pct,
                sample_size_status=sample_status,
                fx_rate_source=self._fx_source,
                min_pay=round(midpoints[0], 0),
                p25_pay=p25,
                median_pay=median,
                p75_pay=p75,
                max_pay=round(midpoints[-1], 0),
                predicted_excluded_count=predicted_excluded,
                experience_segments=self._compute_experience_segments(segmented),
            ),
            assumptions,
        )
