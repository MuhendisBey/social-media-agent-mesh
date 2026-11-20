"""QA refinement loop: DeterministicSecurityAgent -> FinalIronerAuditor -> RevisionAgent."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from google.adk.agents import BaseAgent, InvocationContext, LlmAgent, LoopAgent
from google.adk.events import Event, EventActions
from google.genai import types
from typing_extensions import override

from social_media_mesh.prompts import (
    build_auditor_instruction,
    build_revision_instruction,
    make_runtime_model_callback,
)
from social_media_mesh.settings import load_runtime_config
from social_media_mesh.tools.qa_tools import (
    approve_and_exit_loop,
    record_qa_feedback,
    update_ig_script,
    update_linkedin_draft,
    update_x_draft,
)
from social_media_mesh.tools.security_scanner import scan_campaign_drafts


class DeterministicSecurityAgent(BaseAgent):
    """Deterministic BaseAgent scanning drafts for leaks, private IPs, and length limits."""

    def __init__(self, name: str = "DeterministicSecurityAgent") -> None:
        super().__init__(
            name=name,
            description=(
                "Runs deterministic regex, entropy, sensitive-term, and character-limit checks "
                "against all campaign drafts."
            ),
        )

    @override
    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        cfg = load_runtime_config()
        state = ctx.session.state
        report = scan_campaign_drafts(
            linkedin_draft=state.get("linkedin_draft"),
            x_draft=state.get("x_draft"),
            ig_script=state.get("ig_script"),
            config=cfg,
        )
        summary = (
            "Deterministic security scan PASSED (0 findings)."
            if report.passed
            else f"Deterministic security scan FAILED ({len(report.findings)} finding(s)): "
            + "; ".join(report.findings[:5])
        )
        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part(text=summary)]),
            actions=EventActions(state_delta={"security_scan_report": report.model_dump()}),
        )


def create_final_ironer_auditor() -> LlmAgent:
    """Create FinalIronerAuditor (tools ONLY, NO output_schema)."""
    cfg = load_runtime_config()
    role = "final_ironer_auditor"
    return LlmAgent(
        name="FinalIronerAuditor",
        description="Audits security scan output, technical accuracy, voice, and platform rules.",
        model=cfg.get_model(role),
        instruction=build_auditor_instruction(),
        tools=[approve_and_exit_loop, record_qa_feedback],
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )


def create_revision_agent() -> LlmAgent:
    """Create RevisionAgent (tools ONLY, NO output_schema)."""
    cfg = load_runtime_config()
    role = "revision_agent"
    return LlmAgent(
        name="RevisionAgent",
        description="Applies surgical schema-validated fixes to drafts flagged in qa_feedback.",
        model=cfg.get_model(role),
        instruction=build_revision_instruction(),
        tools=[update_linkedin_draft, update_x_draft, update_ig_script],
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )


def create_qa_refinement_loop(max_iterations: int = 3) -> LoopAgent:
    """Create LoopAgent orchestrating security scan, LLM audit, and targeted revision."""
    return LoopAgent(
        name="QARefinementLoop",
        description="Iteratively scans, audits, and refines drafts until clean or max_iterations.",
        max_iterations=max_iterations,
        sub_agents=[
            DeterministicSecurityAgent(),
            create_final_ironer_auditor(),
            create_revision_agent(),
        ],
    )
