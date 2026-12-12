"""Deterministic salary normalization (hourly/monthly/annual, FX) and IQR service."""

from __future__ import annotations

from typing import Optional

from talentiq.core.config import USD_EXCHANGE_RATES
from talentiq.core.schemas import RawPosting, SalarySummary


class SalaryAnalyzer:
    """Computes exact median and middle-50% (P25-P75) compensation metrics from real postings."""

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
    def _convert_currency(amount: float, from_currency: str, to_currency: str) -> Optional[float]:
        src = (from_currency or "USD").upper()
        dst = (to_currency or "USD").upper()
        if src == dst:
            return amount
        if src not in USD_EXCHANGE_RATES or dst not in USD_EXCHANGE_RATES:
            return None
        usd_val = amount / USD_EXCHANGE_RATES[src]
        return usd_val * USD_EXCHANGE_RATES[dst]

    def summarize(
        self,
        postings: list[RawPosting],
        target_currency: str,
    ) -> tuple[SalarySummary, list[str]]:
        """Compute SalarySummary in target_currency (annual) plus explicit normalization assumptions."""
        dst_currency = (target_currency or "USD").upper()
        assumptions: list[str] = []
        midpoints: list[float] = []
        predicted_excluded = 0
        zero_bound_cleaned = 0
        hourly_converted = 0
        monthly_converted = 0
        fx_pairs_used: set[tuple[str, str]] = set()
        outliers_dropped = 0

        for p in postings:
            if p.salary_is_predicted:
                predicted_excluded += 1
                continue

            s_min = p.salary_min if (p.salary_min is not None and p.salary_min > 0) else None
            s_max = p.salary_max if (p.salary_max is not None and p.salary_max > 0) else None
            if (p.salary_min is not None and p.salary_min <= 0) or (
                p.salary_max is not None and p.salary_max <= 0
            ):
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
                continue
            if p.currency.upper() != dst_currency:
                fx_pairs_used.add((p.currency.upper(), dst_currency))

            usd_equiv = self._convert_currency(converted, dst_currency, "USD") or converted
            if usd_equiv < 2000 or usd_equiv > 2_000_000:
                outliers_dropped += 1
                continue

            midpoints.append(round(converted, 2))

        total_relevant = len(postings)
        disclosed_count = len(midpoints)
        disclosure_pct = round((disclosed_count / total_relevant) * 100.0, 1) if total_relevant else 0.0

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
        for src, dst in sorted(fx_pairs_used):
            assumptions.append(
                f"Converted {src} salaries to {dst} using reference FX table (1 USD = {USD_EXCHANGE_RATES[src]} {src}, {USD_EXCHANGE_RATES[dst]} {dst})."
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
                    predicted_excluded_count=predicted_excluded,
                ),
                assumptions,
            )

        midpoints.sort()
        return (
            SalarySummary(
                currency=dst_currency,
                period="annual",
                disclosed_count=disclosed_count,
                total_relevant_count=total_relevant,
                disclosure_rate_pct=disclosure_pct,
                min_pay=round(midpoints[0], 0),
                p25_pay=round(self._percentile(midpoints, 25.0), 0),
                median_pay=round(self._percentile(midpoints, 50.0), 0),
                p75_pay=round(self._percentile(midpoints, 75.0), 0),
                max_pay=round(midpoints[-1], 0),
                predicted_excluded_count=predicted_excluded,
            ),
            assumptions,
        )

