"""Unit tests for PostingDeduplicator, SalaryAnalyzer, and MarketAggregator."""

from __future__ import annotations

from talentiq.core.schemas import PostingAnnotation, RawPosting
from talentiq.services.deduper import PostingDeduplicator
from talentiq.services.market_aggregator import MarketAggregator
from talentiq.services.salary_analyzer import SalaryAnalyzer


def _posting(
    pid: str,
    title: str = "Data Analyst",
    company: str = "Acme",
    location: str = "Bangalore",
    salary_min: float | None = None,
    salary_max: float | None = None,
    predicted: bool = False,
    currency: str = "INR",
    url: str = "",
) -> RawPosting:
    return RawPosting(
        id=pid,
        title=title,
        company=company,
        location=location,
        country_code="in" if currency == "INR" else "us",
        salary_min=salary_min,
        salary_max=salary_max,
        salary_is_predicted=predicted,
        currency=currency,
        redirect_url=url or f"https://www.adzuna.com/land/ad/{pid}?se=abc",
        description="Requires Python, Postgres, PostgreSQL, and SQL.",
    )


def test_deduplicate_by_id_url_and_fingerprint():
    items = [
        _posting("1", "Data Analyst", "Acme", "Bangalore", url="https://www.adzuna.com/land/ad/1?se=111"),
        _posting("1", "Data Analyst", "Acme", "Bangalore", url="https://www.adzuna.com/land/ad/1?se=222"),
        _posting("2", "Data Analyst", "Acme", "Bangalore", url="https://www.adzuna.com/land/ad/1?se=333"),
        _posting("3", "Data Analyst!", "Acme", "Bangalore", url="https://www.adzuna.com/land/ad/3"),
        _posting("4", "Senior Data Analyst", "Beta", "Bangalore", url="https://www.adzuna.com/land/ad/4"),
    ]
    deduped, removed = PostingDeduplicator().deduplicate(items)
    assert len(deduped) == 2
    assert removed == 3
    assert [p.id for p in deduped] == ["1", "4"]


def test_messy_salary_normalization_and_zero_bounds():
    postings = [
        _posting("1", salary_min=50, salary_max=60, currency="USD"),
        _posting("2", salary_min=8000, salary_max=10000, currency="USD"),
        _posting("3", salary_min=0, salary_max=120000, currency="USD"),
        _posting("4", salary_min=100000, salary_max=140000, currency="USD", predicted=True),
        _posting("5", salary_min=None, salary_max=None, currency="USD"),
    ]
    summary, assumptions = SalaryAnalyzer().summarize(postings, target_currency="USD")
    assert summary.disclosed_count == 3
    assert summary.total_relevant_count == 5
    assert summary.disclosure_rate_pct == 60.0
    assert summary.predicted_excluded_count == 1
    assert summary.median_pay == 114400.0
    assert summary.min_pay == 108000.0
    assert summary.max_pay == 120000.0
    assert any("predicted" in a.lower() for a in assumptions)
    assert any("hourly" in a.lower() for a in assumptions)


def test_no_disclosed_salaries_graceful():
    postings = [_posting("1", salary_min=None, salary_max=None, currency="USD")]
    summary, _ = SalaryAnalyzer().summarize(postings, target_currency="USD")
    assert summary.disclosed_count == 0
    assert summary.median_pay is None
    assert summary.disclosure_rate_pct == 0.0


def test_skills_counted_once_per_posting_and_merged():
    postings = [
        _posting("p1", company="Alpha", currency="INR", salary_min=800000, salary_max=1000000),
        _posting("p2", company="Beta", currency="INR", salary_min=1000000, salary_max=1200000),
        _posting("p3", company="Gamma", currency="INR"),
    ]
    annotations = [
        PostingAnnotation(
            posting_id="p1",
            is_relevant=True,
            relevance_reason="Match",
            skills=["Postgres", "PostgreSQL", "python", "PowerBI"],
        ),
        PostingAnnotation(
            posting_id="p2",
            is_relevant=True,
            relevance_reason="Match",
            skills=["PostgreSQL", "SQL"],
        ),
        PostingAnnotation(
            posting_id="p3",
            is_relevant=False,
            relevance_reason="Mechanical engineer",
            skills=["AutoCAD"],
        ),
    ]
    metrics, _ = MarketAggregator().compute_metrics(
        raw_postings=postings,
        annotations=annotations,
        raw_postings_count=3,
        total_api_reported_openings=50,
        target_currency="INR",
    )
    assert metrics.relevant_postings_count == 2
    skill_map = {s.skill: s.posting_count for s in metrics.top_skills}
    assert skill_map["PostgreSQL"] == 2
    assert skill_map["Python"] == 1
    assert "AutoCAD" not in skill_map


def test_salary_sample_size_validation_and_experience_segmentation():
    postings = [
        _posting("1", title="Junior Data Analyst", salary_min=55000, salary_max=65000, currency="USD"),
        _posting("2", title="Senior Data Analyst", salary_min=135000, salary_max=155000, currency="USD"),
        _posting("3", title="Lead Data Analyst", salary_min=150000, salary_max=170000, currency="USD"),
    ]
    summary, assumptions = SalaryAnalyzer().summarize(postings, target_currency="USD")
    assert summary.disclosed_count == 3
    assert summary.sample_size_status == "insufficient"
    assert any("thin" in a.lower() for a in assumptions)
    seg_map = {seg.level: seg for seg in summary.experience_segments}
    assert "Entry / Junior" in seg_map
    assert seg_map["Entry / Junior"].disclosed_count == 1
    assert seg_map["Entry / Junior"].median_pay == 60000.0
    assert seg_map["Entry / Junior"].p25_pay is None
    assert "Senior / Lead" in seg_map
    assert seg_map["Senior / Lead"].disclosed_count == 2
    assert seg_map["Senior / Lead"].median_pay == 152500.0


def test_salary_configurable_fx_rates_and_outlier_exclusion():
    analyzer = SalaryAnalyzer(
        exchange_rates={"USD": 1.0, "EUR": 0.5},
        fx_rate_source="env_configured",
    )
    postings = [
        _posting("1", title="Mid-Level Engineer", salary_min=50000, salary_max=50000, currency="EUR"),
        _posting("2", title="Too Low", salary_min=100, salary_max=100, currency="USD"),  # $208k hourly -> valid
        _posting("3", title="Extreme Glitch", salary_min=5000000, salary_max=5000000, currency="USD"),
    ]
    summary, assumptions = analyzer.summarize(postings, target_currency="USD")
    assert summary.fx_rate_source == "env_configured"
    assert summary.disclosed_count == 2
    assert summary.min_pay == 100000.0
    assert any("configured fx overrides" in a.lower() for a in assumptions)
    assert any("outlier" in a.lower() for a in assumptions)
