"""Pydantic schemas for structured LLM outputs, intermediate analysis, and final MarketBrief."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

ConfidenceLevel = Literal["High", "Medium", "Low"]
HiringOutlookLabel = Literal["Favourable", "Competitive", "Hard to fill"]


class RawPosting(BaseModel):
    """Normalized job posting retrieved from the live Adzuna API."""

    id: str
    title: str
    company: str
    location: str
    location_area: list[str] = Field(default_factory=list)
    country_code: str
    created_at: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_is_predicted: bool = False
    currency: str = "USD"
    contract_time: Optional[str] = None
    contract_type: Optional[str] = None
    category: Optional[str] = None
    redirect_url: str = ""
    description: str = ""


class SavedPosting(RawPosting):
    """Job posting enriched with experience, relevance, and skill tags for persistence."""

    experience_level: Optional[str] = None
    is_relevant: Optional[bool] = None
    relevance_reason: Optional[str] = None
    skills: list[str] = Field(default_factory=list)


class ClarificationAssessment(BaseModel):
    """LLM assessment of whether the hiring request is clear enough to search."""

    is_clear: bool = Field(
        description="True if role and target geography are specific enough to search without guessing; False if ambiguous."
    )
    role: str = Field(description="Parsed job role or title from the request.")
    location: str = Field(description="Parsed city, metro, state, or country.")
    country_code: str = Field(
        description="Two-letter lowercase Adzuna country code (e.g. 'us', 'in', 'gb', 'ca', 'au', 'de', 'sg')."
    )
    seniority: Optional[str] = Field(
        default=None, description="Optional seniority if explicitly stated (e.g. 'junior', 'mid', 'senior', 'lead')."
    )
    work_mode: Optional[Literal["remote", "hybrid", "onsite"]] = Field(
        default=None, description="Optional work arrangement if stated."
    )
    currency: Optional[str] = Field(
        default=None, description="Optional 3-letter ISO currency code if explicitly requested (e.g. 'USD', 'INR')."
    )
    questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="1 to 3 targeted clarifying questions if is_clear is False; empty list if is_clear is True.",
    )
    reasoning: str = Field(description="Brief justification for why the request is clear or ambiguous.")


    @field_validator("country_code")
    @classmethod
    def _normalize_country(cls, v: str) -> str:
        return (v or "us").strip().lower()[:2]

    @field_validator("currency")
    @classmethod
    def _normalize_currency(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned if cleaned else None


class SearchPlan(BaseModel):
    """Structured search strategy used by the tool-calling fetch node."""

    title_variants: list[str] = Field(
        min_length=1,
        max_length=5,
        description="1 to 4 realistic job title search variants to query.",
    )
    location: str = Field(
        description="Location string to pass to Adzuna 'where' parameter (empty string for country-wide)."
    )
    country_code: str = Field(description="Two-letter lowercase Adzuna country code.")
    currency: Optional[str] = Field(
        default=None,
        description="Three-letter uppercase ISO currency code if the user specified or corrected currency in the request or clarifying answers, else null.",
    )
    max_days_old: int = Field(default=30, ge=7, le=180, description="Lookback window in days.")
    target_postings: int = Field(default=60, ge=15, le=250, description="Target number of postings to gather.")
    rationale: str = Field(description="Short explanation of the search plan.")

    @field_validator("country_code")
    @classmethod
    def _normalize_plan_country(cls, v: str) -> str:
        return (v or "us").strip().lower()[:2]

    @field_validator("currency")
    @classmethod
    def _normalize_plan_currency(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip().upper()
        return cleaned if cleaned else None


class PostingAnnotation(BaseModel):
    """Per-posting LLM extraction produced during parallel batch analysis."""

    posting_id: str = Field(description="Exact RawPosting.id from the input batch.")
    is_relevant: bool = Field(description="True if the posting genuinely matches the requested role/discipline.")
    relevance_reason: str = Field(description="Short 1-clause reason for relevance decision.")
    skills: list[str] = Field(
        default_factory=list,
        description="Canonicalized technical and domain skills mentioned in the posting (e.g. 'PostgreSQL', 'Python', 'SQL').",
    )


class BatchAnalysisOutput(BaseModel):
    """Structured batch output returned by each Send() worker."""

    annotations: list[PostingAnnotation] = Field(default_factory=list)


class ExperienceSalarySegment(BaseModel):
    """Deterministic compensation statistics segmented by experience level from posting titles."""

    level: Literal["Entry / Junior", "Mid-Level", "Senior / Lead", "Unspecified"]
    disclosed_count: int = Field(ge=0)
    median_pay: Optional[float] = None
    p25_pay: Optional[float] = None
    p75_pay: Optional[float] = None


class SalarySummary(BaseModel):
    """Deterministic compensation statistics computed in one currency and annual period."""

    currency: str
    period: Literal["annual"] = "annual"
    disclosed_count: int = Field(ge=0)
    total_relevant_count: int = Field(ge=0)
    disclosure_rate_pct: float = Field(ge=0.0, le=100.0)
    sample_size_status: Literal["none", "insufficient", "moderate", "sufficient"] = "none"
    fx_rate_source: Literal["static_reference", "env_configured"] = "static_reference"
    min_pay: Optional[float] = None
    p25_pay: Optional[float] = None
    median_pay: Optional[float] = None
    p75_pay: Optional[float] = None
    max_pay: Optional[float] = None
    predicted_excluded_count: int = Field(default=0, ge=0)
    experience_segments: list[ExperienceSalarySegment] = Field(default_factory=list)


class EmployerCount(BaseModel):
    """Hiring employer frequency from deduplicated relevant postings."""

    company: str
    posting_count: int = Field(ge=1)


class SkillCount(BaseModel):
    """Skill demand frequency counted at most once per posting."""

    skill: str
    posting_count: int = Field(ge=1)
    share_pct: float = Field(ge=0.0, le=100.0)


class RecencyBreakdown(BaseModel):
    """Recency profile of relevant postings."""

    last_7_days: int = Field(ge=0)
    days_8_to_30: int = Field(ge=0)
    older_than_30_days: int = Field(ge=0)
    unknown_date: int = Field(ge=0)


class MarketMetrics(BaseModel):
    """Deterministic, auditable statistics computed from real postings."""

    total_api_reported_openings: Optional[int] = None
    raw_postings_fetched: int = Field(ge=0)
    deduped_postings_count: int = Field(ge=0)
    relevant_postings_count: int = Field(ge=0)
    recency: RecencyBreakdown
    top_employers: list[EmployerCount] = Field(default_factory=list)
    salary: SalarySummary
    top_skills: list[SkillCount] = Field(default_factory=list)


class InsightItem(BaseModel):
    """A single evidence-backed market finding with confidence tag and posting count."""

    category: Literal["demand", "compensation", "skills", "competition"]
    finding: str = Field(description="Specific, data-grounded finding referencing actual computed numbers.")
    confidence: ConfidenceLevel
    supporting_postings: int = Field(ge=0, description="Exact count of postings backing this insight.")
    caveat: Optional[str] = Field(default=None, description="Explicit caveat for Medium/Low confidence or sparse pay.")


class Recommendation(BaseModel):
    """Actionable hiring recommendations a Customer Success Manager can hand to a client."""

    suggested_job_title: str
    salary_band: str = Field(
        description="Recommended target pay band in the brief currency & annual period, or explicit caveat if pay data is insufficient."
    )
    top_skills_to_lead: list[str] = Field(min_length=0, max_length=10)
    ad_positioning_note: str = Field(description="Short practical note on how to position the job ad.")


class HiringOutlook(BaseModel):
    """Single overall market difficulty classification per brief."""

    label: HiringOutlookLabel
    reason: str = Field(description="Concise one-line reason grounded in the observed volume, competition, and pay data.")


class RunNotes(BaseModel):
    """Full audit trail of HITL questions, search retries, data volume, and assumptions."""

    questions_asked: list[str] = Field(default_factory=list)
    answers_given: dict[str, str] = Field(default_factory=dict)
    postings_fetched_raw: int = Field(ge=0)
    postings_deduped: int = Field(ge=0)
    postings_analysed: int = Field(ge=0)
    search_retries: int = Field(ge=0, le=2)
    broadening_applied: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    api_errors: list[str] = Field(default_factory=list)


class BriefNarrative(BaseModel):
    """LLM-synthesized narrative components constrained by computed MarketMetrics."""

    summary: str = Field(description="2 to 3 concise sentences summarizing the market for this role and location.")
    insights: list[InsightItem] = Field(min_length=3, max_length=6)
    recommendations: Recommendation
    hiring_outlook: HiringOutlook


class DataProvenance(BaseModel):
    """Explicit separation between retrieved source data, computed stats, and AI synthesis."""

    retrieved_data: list[str] = Field(
        default_factory=lambda: [
            "Adzuna Jobs API raw job postings (`metrics.raw_postings_fetched`, `metrics.deduped_postings_count`, `metrics.total_api_reported_openings`)."
        ]
    )
    calculated_statistics: list[str] = Field(
        default_factory=lambda: [
            "Deterministic Python calculations via `PostingDeduplicator`, `SalaryAnalyzer`, and `MarketAggregator` (`metrics.salary`, `metrics.top_skills`, `metrics.top_employers`, `metrics.recency`, and confidence caps)."
        ]
    )
    ai_interpretation: list[str] = Field(
        default_factory=lambda: [
            "Gemini structured synthesis (`summary`, `insights`, `recommendations`, `hiring_outlook`) constrained to computed metrics."
        ]
    )


class MarketBrief(BaseModel):
    """Complete structured Market Brief output (JSON & rendered to Markdown)."""

    role: str
    location: str
    country_code: str
    currency: str
    generated_at: str
    summary: str
    metrics: MarketMetrics
    insights: list[InsightItem]
    recommendations: Recommendation
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
    provenance: DataProvenance = Field(default_factory=DataProvenance)

