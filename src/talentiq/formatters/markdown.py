"""Human-readable Markdown and currency formatter for MarketBrief."""

from __future__ import annotations

from talentiq.core.schemas import MarketBrief


class BriefFormatter:
    """Formats validated MarketBrief Pydantic models into client-ready Markdown."""

    @staticmethod
    def format_currency(amount: float | None, currency: str) -> str:
        """Format an annual compensation figure cleanly with currency code."""
        if amount is None:
            return "N/A"
        return f"{currency} {amount:,.0f}"

    def to_markdown(self, brief: MarketBrief) -> str:
        """Render a validated MarketBrief into a client-ready Markdown document."""
        m = brief.metrics
        s = m.salary
        lines: list[str] = [
            f"# Talent Market Brief: {brief.role} — {brief.location}",
            f"*Generated: {brief.generated_at} | Target Currency: {brief.currency}/year*",
            "",
            "## Summary (AI Synthesis)",
            brief.summary,
            "",
            "## Hiring Outlook (AI Synthesis)",
            f"**{brief.hiring_outlook.label}** — {brief.hiring_outlook.reason}",
            "",
            "## Market Snapshot (Deterministic Statistics from Live Postings)",
            f"- **Adzuna Total Matching Openings:** {m.total_api_reported_openings if m.total_api_reported_openings is not None else 'N/A'}",
            f"- **Postings Fetched / Deduplicated / Relevant:** {m.raw_postings_fetched} fetched → {m.deduped_postings_count} deduped → **{m.relevant_postings_count} relevant**",
            f"- **Recency:** ≤7d: {m.recency.last_7_days} | 8–30d: {m.recency.days_8_to_30} | >30d: {m.recency.older_than_30_days}",
            f"- **Pay Disclosure:** {s.disclosed_count}/{s.total_relevant_count} relevant postings ({s.disclosure_rate_pct:.1f}% | sample: `{s.sample_size_status}` | FX: `{s.fx_rate_source}`)",
        ]

        if s.disclosed_count > 0:
            lines.append(
                f"- **Annual Compensation ({s.currency}):** Median **{self.format_currency(s.median_pay, s.currency)}** | "
                f"Middle 50% (P25–P75): {self.format_currency(s.p25_pay, s.currency)} – {self.format_currency(s.p75_pay, s.currency)} | "
                f"Range: {self.format_currency(s.min_pay, s.currency)} – {self.format_currency(s.max_pay, s.currency)}"
            )
            if s.experience_segments:
                seg_text = "; ".join(
                    f"{seg.level}: {self.format_currency(seg.median_pay, s.currency)} median ({seg.disclosed_count})"
                    for seg in s.experience_segments
                )
                lines.append(f"- **Compensation by Experience Level:** {seg_text}")
        else:
            lines.append("- **Annual Compensation:** No non-predicted salary data disclosed in retrieved postings.")

        if m.top_employers:
            emp_str = ", ".join(f"{e.company} ({e.posting_count})" for e in m.top_employers[:6])
            lines.append(f"- **Top Hiring Employers:** {emp_str}")

        if m.top_skills:
            lines.extend(["", "## Most-Requested Skills (Once per Posting)"])
            for sk in m.top_skills[:10]:
                lines.append(f"- **{sk.skill}**: {sk.posting_count} postings ({sk.share_pct:.1f}%)")

        lines.extend(["", "## Key Insights (Calibrated AI Interpretation)"])
        for item in brief.insights:
            caveat = f" *Caveat: {item.caveat}*" if item.caveat else ""
            lines.append(
                f"- **[{item.confidence} | {item.supporting_postings} postings] ({item.category.title()}):** "
                f"{item.finding}{caveat}"
            )

        rec = brief.recommendations
        lines.extend(
            [
                "",
                "## Recommendations (AI Synthesis)",
                f"- **Suggested Job Title:** {rec.suggested_job_title}",
                f"- **Recommended Salary Band:** {rec.salary_band}",
                f"- **Top Skills to Lead JD With:** {', '.join(rec.top_skills_to_lead) if rec.top_skills_to_lead else 'Insufficient skill data'}",
                f"- **Ad Positioning:** {rec.ad_positioning_note}",
                "",
                "## Run Notes",
                f"- **Postings Analysed:** {brief.run_notes.postings_analysed} relevant (from {brief.run_notes.postings_deduped} deduped / {brief.run_notes.postings_fetched_raw} raw)",
                f"- **Search Retries (Broadening):** {brief.run_notes.search_retries}/2",
            ]
        )

        if brief.run_notes.questions_asked:
            lines.append("- **Clarifying Questions & Answers:**")
            for q in brief.run_notes.questions_asked:
                ans = brief.run_notes.answers_given.get(q, "(no answer)")
                lines.append(f"  - Q: {q} → A: {ans}")
        else:
            lines.append("- **Clarifying Questions:** None (request was clear; pause skipped).")

        if brief.run_notes.broadening_applied:
            lines.append("- **Search Broadening Applied:**")
            for b in brief.run_notes.broadening_applied:
                lines.append(f"  - {b}")

        if brief.run_notes.assumptions:
            lines.append("- **Assumptions & Caveats:**")
            for a in brief.run_notes.assumptions:
                lines.append(f"  - {a}")

        if brief.run_notes.api_errors:
            lines.append("- **API Notices:**")
            for err in brief.run_notes.api_errors:
                lines.append(f"  - {err}")

        lines.extend(
            [
                "",
                "## Data Provenance",
                f"- **Retrieved Data:** {' '.join(brief.provenance.retrieved_data)}",
                f"- **Calculated Statistics:** {' '.join(brief.provenance.calculated_statistics)}",
                f"- **AI Interpretation:** {' '.join(brief.provenance.ai_interpretation)}",
            ]
        )

        return "\n".join(lines) + "\n"
