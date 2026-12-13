"""Deterministic aggregation service merging batch annotations and real posting stats."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

from talentiq.core.schemas import (
    EmployerCount,
    MarketMetrics,
    PostingAnnotation,
    RawPosting,
    RecencyBreakdown,
    SkillCount,
)
from talentiq.services.salary_analyzer import SalaryAnalyzer

SKILL_ALIASES: dict[str, str] = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "mysql": "MySQL",
    "mssql": "SQL Server",
    "ms sql": "SQL Server",
    "sql server": "SQL Server",
    "t-sql": "SQL Server",
    "sql": "SQL",
    "python": "Python",
    "py": "Python",
    "r": "R",
    "r programming": "R",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "ms power bi": "Power BI",
    "tableau": "Tableau",
    "excel": "Excel",
    "ms excel": "Excel",
    "microsoft excel": "Excel",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "azure": "Azure",
    "microsoft azure": "Azure",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "docker": "Docker",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
    "spark": "Apache Spark",
    "pyspark": "Apache Spark",
    "apache spark": "Apache Spark",
    "airflow": "Apache Airflow",
    "apache airflow": "Apache Airflow",
    "dbt": "dbt",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "google bigquery": "BigQuery",
    "looker": "Looker",
    "etl": "ETL",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "git": "Git",
    "github": "Git",
    "golang": "Go",
    "go": "Go",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
    ".net": ".NET",
    "dotnet": ".NET",
    "java": "Java",
    "llm": "LLMs",
    "llms": "LLMs",
    "genai": "Generative AI",
    "generative ai": "Generative AI",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "nlp": "NLP",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "statistics": "Statistics",
    "statistical analysis": "Statistics",
    "data visualization": "Data Visualization",
    "data modelling": "Data Modeling",
    "data modeling": "Data Modeling",
    "terraform": "Terraform",
    "linux": "Linux",
}


class MarketAggregator:
    """Computes exact MarketMetrics and deterministic confidence rules from postings + annotations."""

    def __init__(self, salary_analyzer: SalaryAnalyzer | None = None) -> None:
        self._salary_analyzer = salary_analyzer or SalaryAnalyzer()

    @staticmethod
    def canonicalize_skill(skill: str) -> str:
        """Normalize a skill string to a canonical display label."""
        cleaned = re.sub(r"\s+", " ", (skill or "").strip())
        if not cleaned:
            return ""
        key = cleaned.lower()
        if key in SKILL_ALIASES:
            return SKILL_ALIASES[key]
        if cleaned.isupper() and len(cleaned) <= 6:
            return cleaned
        return cleaned

    @staticmethod
    def _compute_recency(postings: list[RawPosting], now_utc: datetime) -> RecencyBreakdown:
        last_7 = 0
        d8_30 = 0
        older = 0
        unknown = 0
        for p in postings:
            if not p.created_at:
                unknown += 1
                continue
            try:
                dt = datetime.fromisoformat(p.created_at.replace("Z", "+00:00"))
                age_days = max(0.0, (now_utc - dt).total_seconds() / 86400.0)
                if age_days <= 7.0:
                    last_7 += 1
                elif age_days <= 30.0:
                    d8_30 += 1
                else:
                    older += 1
            except ValueError:
                unknown += 1
        return RecencyBreakdown(
            last_7_days=last_7,
            days_8_to_30=d8_30,
            older_than_30_days=older,
            unknown_date=unknown,
        )

    def compute_metrics(
        self,
        raw_postings: list[RawPosting],
        annotations: list[PostingAnnotation],
        raw_postings_count: int,
        total_api_reported_openings: int | None,
        target_currency: str,
    ) -> tuple[MarketMetrics, list[str]]:
        """Merge parallel batch annotations with deduplicated postings and compute exact metrics."""
        assumptions: list[str] = []
        ann_by_id: dict[str, PostingAnnotation] = {}
        for ann in annotations:
            if ann.posting_id and ann.posting_id not in ann_by_id:
                ann_by_id[ann.posting_id] = ann

        relevant_postings: list[RawPosting] = []
        unannotated_count = 0
        for p in raw_postings:
            ann = ann_by_id.get(p.id)
            if ann is None:
                unannotated_count += 1
                relevant_postings.append(p)
            elif ann.is_relevant:
                relevant_postings.append(p)

        if unannotated_count:
            assumptions.append(
                f"{unannotated_count} posting(s) did not receive an LLM relevance tag and were retained conservatively."
            )

        excluded_irrelevant = len(raw_postings) - len(relevant_postings)
        if excluded_irrelevant > 0:
            assumptions.append(
                f"Filtered out {excluded_irrelevant} off-target posting(s) during LLM relevance screening."
            )

        now_utc = datetime.now(timezone.utc)
        recency = self._compute_recency(relevant_postings, now_utc)

        employer_counter: Counter[str] = Counter()
        for p in relevant_postings:
            name = (p.company or "").strip()
            if name and name.lower() != "undisclosed employer":
                employer_counter[name] += 1

        top_employers = [
            EmployerCount(company=company, posting_count=count)
            for company, count in employer_counter.most_common(8)
        ]

        skill_counter: Counter[str] = Counter()
        for p in relevant_postings:
            ann = ann_by_id.get(p.id)
            if not ann:
                continue
            per_posting_skills = {
                norm for s in ann.skills if (norm := self.canonicalize_skill(s))
            }
            for skill in per_posting_skills:
                skill_counter[skill] += 1

        rel_count = len(relevant_postings)
        top_skills = [
            SkillCount(
                skill=skill,
                posting_count=count,
                share_pct=round((count / rel_count) * 100.0, 1) if rel_count else 0.0,
            )
            for skill, count in skill_counter.most_common(12)
        ]

        salary_summary, salary_assumptions = self._salary_analyzer.summarize(
            relevant_postings, target_currency=target_currency
        )
        assumptions.extend(salary_assumptions)

        metrics = MarketMetrics(
            total_api_reported_openings=total_api_reported_openings,
            raw_postings_fetched=raw_postings_count,
            deduped_postings_count=len(raw_postings),
            relevant_postings_count=rel_count,
            recency=recency,
            top_employers=top_employers,
            salary=salary_summary,
            top_skills=top_skills,
        )
        return metrics, assumptions

    @staticmethod
    def confidence_guidance_text(metrics: MarketMetrics) -> str:
        """Return strict, transparent confidence tag rules anchored to current metrics."""
        rel = metrics.relevant_postings_count
        pay = metrics.salary.disclosed_count
        vol_tag = "High" if rel >= 30 else ("Medium" if rel >= 10 else "Low")
        pay_tag = "High" if pay >= 15 else ("Medium" if pay >= 5 else "Low")
        return (
            f"Confidence tag thresholds (MUST follow strictly):\n"
            f"- High: >=30 relevant postings (or >=15 disclosed non-predicted salaries for compensation).\n"
            f"- Medium: 10-29 relevant postings (or 5-14 disclosed salaries for compensation).\n"
            f"- Low: <10 relevant postings (or <5 disclosed salaries for compensation) — directional only.\n"
            f"For this run: relevant_postings={rel} (max tag for demand/skills/competition = {vol_tag}), "
            f"disclosed_salaries={pay} (max tag for compensation = {pay_tag})."
        )

