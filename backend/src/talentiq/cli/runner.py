"""Interactive OOP CLI runner and sample-run exporter for TalentIQ Agent."""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path
from typing import Any

from langgraph.types import Command
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import IntPrompt, Prompt

from talentiq.graph.workflow import TalentIQWorkflow


class TalentIQCLI:
    """Interactive terminal interface handling HITL interrupts and sample exports."""

    def __init__(self, workflow: TalentIQWorkflow | None = None, console: Console | None = None) -> None:
        self._workflow = workflow or TalentIQWorkflow()
        self._console = console or Console()

    @staticmethod
    def extract_interrupt_payload(result: dict[str, Any]) -> dict[str, Any] | None:
        interrupts = result.get("__interrupt__")
        if not interrupts:
            return None
        first = interrupts[0]
        return getattr(first, "value", first)

    def prompt_for_interrupt(self, payload: dict[str, Any]) -> Any:
        ptype = payload.get("type")
        if ptype == "clarification":
            questions: list[str] = payload.get("questions") or []
            self._console.print(
                Panel.fit(
                    f"[bold yellow]Clarification needed[/bold yellow] for "
                    f"[cyan]{payload.get('role')}[/cyan] in [cyan]{payload.get('location')}[/cyan]",
                    border_style="yellow",
                )
            )
            answers: dict[str, str] = {}
            for idx, q in enumerate(questions, start=1):
                ans = Prompt.ask(f"[bold]Q{idx}[/bold] {q}")
                answers[q] = ans.strip()
            return answers

        if ptype == "plan_approval":
            plan = payload.get("search_plan") or {}
            self._console.print(
                Panel(
                    f"[bold cyan]Proposed Search Plan[/bold cyan]\n"
                    f"• Titles: {', '.join(plan.get('title_variants', []))}\n"
                    f"• Location: {plan.get('location') or '(country-wide)'} ({plan.get('country_code')})\n"
                    f"• Lookback: {plan.get('max_days_old')} days | Target postings: {plan.get('target_postings')}\n"
                    f"• Rationale: {plan.get('rationale')}",
                    border_style="cyan",
                )
            )
            choice = Prompt.ask(
                "Plan action",
                choices=["approve", "edit", "reject"],
                default="approve",
            )
            if choice == "approve":
                return {"approved": True}
            if choice == "reject":
                reason = Prompt.ask("Optional rejection reason", default="Cancelled by user")
                return {"approved": False, "reason": reason.strip()}
            titles_raw = Prompt.ask(
                "Title variants (comma-separated)",
                default=", ".join(plan.get("title_variants", [])),
            )
            loc = Prompt.ask("Location", default=plan.get("location", ""))
            days = IntPrompt.ask("Max days old", default=int(plan.get("max_days_old", 30)))
            target = IntPrompt.ask("Target postings", default=int(plan.get("target_postings", 60)))
            return {
                "title_variants": [t.strip() for t in titles_raw.split(",") if t.strip()],
                "location": loc.strip(),
                "max_days_old": days,
                "target_postings": target,
            }

        return Prompt.ask(f"Agent paused ({ptype}). Enter response")

    def run(
        self,
        request: str,
        *,
        user_id: str = "default",
        seniority: str | None = None,
        work_mode: str | None = None,
        currency: str = "",
        require_plan_approval: bool = False,
        output_dir: str | None = None,
        scripted_answers: dict[str, str] | list[str] | None = None,
    ) -> dict[str, Any]:
        """Run the TalentIQ graph interactively (or with scripted HITL answers)."""
        graph = self._workflow.compile()
        thread_id = f"cli-{uuid.uuid4().hex[:8]}"
        config = {"configurable": {"thread_id": thread_id}}

        initial_state: dict[str, Any] = {
            "user_id": user_id,
            "raw_request": request,
            "role": "",
            "location": "",
            "country_code": "",
            "seniority": seniority,
            "work_mode": work_mode,
            "currency": currency,
            "require_plan_approval": require_plan_approval,
        }

        self._console.print(f"[bold green]Starting TalentIQ[/bold green] (thread={thread_id})")
        result = graph.invoke(initial_state, config=config)

        while (payload := self.extract_interrupt_payload(result)) is not None:
            if payload.get("type") == "clarification" and scripted_answers is not None:
                questions = payload.get("questions") or []
                if isinstance(scripted_answers, list):
                    resume_val: Any = {
                        q: scripted_answers[i] if i < len(scripted_answers) else ""
                        for i, q in enumerate(questions)
                    }
                else:
                    resume_val = scripted_answers
            elif payload.get("type") == "plan_approval" and scripted_answers is not None:
                resume_val = {"approved": True}
            else:
                resume_val = self.prompt_for_interrupt(payload)

            result = graph.invoke(Command(resume=resume_val), config=config)

        brief = result["market_brief"]
        markdown_text = result["brief_markdown"]

        self._console.print()
        self._console.print(Markdown(markdown_text))

        if output_dir:
            out = Path(output_dir)
            out.mkdir(parents=True, exist_ok=True)
            (out / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
            (out / "brief.md").write_text(markdown_text, encoding="utf-8")

            transcript_lines = [
                f"# Run Transcript — {request}",
                f"- **Thread ID:** `{thread_id}`",
                f"- **Clarifying Pause Triggered:** {'Yes' if brief.run_notes.questions_asked else 'No (skipped — request was clear)'}",
            ]
            if brief.run_notes.questions_asked:
                transcript_lines.append("")
                transcript_lines.append("## Questions Asked & Answers Given")
                for q in brief.run_notes.questions_asked:
                    transcript_lines.append(f"- **Q:** {q}")
                    transcript_lines.append(f"  - **A:** {brief.run_notes.answers_given.get(q, '')}")
            (out / "transcript.md").write_text("\n".join(transcript_lines) + "\n", encoding="utf-8")
            self._console.print(
                f"\n[bold green]Saved brief.json, brief.md, and transcript.md to {out}[/bold green]"
            )

        return result


def run_interactive(
    request: str,
    *,
    user_id: str = "default",
    seniority: str | None = None,
    work_mode: str | None = None,
    currency: str = "",
    require_plan_approval: bool = False,
    output_dir: str | None = None,
    scripted_answers: dict[str, str] | list[str] | None = None,
) -> dict[str, Any]:
    """Convenience wrapper preserving functional CLI API."""
    return TalentIQCLI().run(
        request,
        user_id=user_id,
        seniority=seniority,
        work_mode=work_mode,
        currency=currency,
        require_plan_approval=require_plan_approval,
        output_dir=output_dir,
        scripted_answers=scripted_answers,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="TalentIQ Agent CLI")
    parser.add_argument("request", nargs="?", help='Hiring request, e.g. "Data Analyst, Bangalore"')
    parser.add_argument("--user-id", default="default", help="User ID for LangGraph Store preferences")
    parser.add_argument("--seniority", default=None, help="Optional seniority filter")
    parser.add_argument("--work-mode", default=None, choices=["remote", "hybrid", "onsite"])
    parser.add_argument("--currency", default="", help="Target output currency (e.g. USD, INR)")
    parser.add_argument(
        "--approve-plan",
        action="store_true",
        help="Pause for search plan approval/editing before fetching Adzuna postings",
    )
    parser.add_argument("--output-dir", default=None, help="Directory to export brief.json, brief.md, transcript.md")

    args = parser.parse_args()
    request_text = args.request or Prompt.ask("Enter hiring request (role, location, details)")

    run_interactive(
        request_text,
        user_id=args.user_id,
        seniority=args.seniority,
        work_mode=args.work_mode,
        currency=args.currency,
        require_plan_approval=args.approve_plan,
        output_dir=args.output_dir,
    )


if __name__ == "__main__":
    main()

