"""Modular prompt builders and runtime model/thinking-level callbacks."""

from __future__ import annotations

import json
from typing import Any, Callable

from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models import LlmRequest, LlmResponse
from google.genai import types

from social_media_mesh.settings import RuntimeConfig, load_runtime_config


def _format_state_json(value: Any) -> str:
    if value is None:
        return "(none)"
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2, ensure_ascii=False)


def _voice_and_guardrails_block(cfg: RuntimeConfig) -> str:
    hype_words = ", ".join(cfg.banned_hype_words) if cfg.banned_hype_words else "(none)"
    sensitive = (
        ", ".join(cfg.custom_sensitive_terms)
        if cfg.custom_sensitive_terms
        else "(none configured)"
    )
    return (
        f"## Language & Engineering Brand Voice\n"
        f"- **Output Language:** `{cfg.content_language}` (write all reader-facing prose in this language; keep code identifiers and technical terms accurate).\n"
        f"- **Brand Voice:** {cfg.brand_voice}\n"
        f"- **Strictly Banned Hype Words (NEVER use):** {hype_words}\n"
        f"- **Security & Privacy Guardrails:** NEVER include real API keys, `.env` credentials, private RFC1918 LAN IPs (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`), personal email addresses, or these custom sensitive terms: {sensitive}. For illustrative network examples, use RFC 5737 documentation IPs (`192.0.2.x`, `198.51.100.x`, `203.0.113.x`).\n"
    )


def make_runtime_model_callback(
    role: str,
) -> Callable[[CallbackContext, LlmRequest], LlmResponse | None]:
    """Return a `before_model_callback` applying hot-reloaded model & thinking_level."""

    def _apply_runtime_settings(
        callback_context: CallbackContext, llm_request: LlmRequest
    ) -> LlmResponse | None:
        del callback_context
        cfg = load_runtime_config()
        llm_request.model = cfg.get_model(role)
        if llm_request.config is None:
            llm_request.config = types.GenerateContentConfig()
        llm_request.config.thinking_config = types.ThinkingConfig(
            thinking_level=cfg.get_thinking_level(role)
        )
        return None

    return _apply_runtime_settings


def build_tech_writer_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for TechWriterAgent."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        repo_context = ctx.state.get("repo_context", "")
        project_name = ctx.state.get("project_name", "project")
        return (
            "You are the Principal Technical Author (`TechWriterAgent`).\n"
            "Synthesize a deep, accurate, hands-on technical master article strictly grounded in the repository context below.\n"
            "Do NOT invent files, benchmarks, metrics, or capabilities that are absent from the repository.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## Deliverables (MasterArticleSchema)\n"
            f"- `project_name`: `{project_name}`\n"
            "- `problem_statement` & `architecture_overview`: clear engineering trade-offs and control flow.\n"
            "- `tech_stack` & `key_code_highlights`: concrete libraries, patterns, and invariants.\n"
            "- `mermaid_architecture_diagram`: clean Mermaid `flowchart` or `sequenceDiagram` reflecting the real architecture (or null if trivial).\n"
            "- `full_markdown`: cohesive technical deep-dive with real code snippets from the repo.\n\n"
            "## Repository Context\n"
            f"{repo_context}"
        )

    return _instruction


def build_linkedin_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for LinkedInEditor."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `LinkedInEditor`, adapting a technical master article into an authoritative LinkedIn post.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## Platform Constraints (LinkedInPostSchema)\n"
            f"- `full_text` MUST stay strictly <= {cfg.char_limits.linkedin_post_max} characters.\n"
            "- Open with a sharp 1-2 line engineering hook (no clickbait, no emojis overload).\n"
            "- Provide concrete architectural reasoning and 3-5 crisp `key_takeaways`.\n"
            "- `full_text` must contain the complete ready-to-post LinkedIn text including hook, body, takeaways, and hashtags.\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_x_thread_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for XThreadEditor."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `XThreadEditor`, distilling a technical master article into a high-signal X (Twitter) thread and visual specs.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## Platform Constraints (XThreadSchema)\n"
            f"- EVERY entry in `tweets` MUST be <= {cfg.char_limits.x_tweet_max} characters (hard limit, strictly verified).\n"
            "- Structure as a numbered thread (e.g., `1/`, `2/`, ...) covering problem, architecture, code insight, and takeaway.\n"
            "- Include 1-2 self-contained `code_snippets` referencing valid 0-based `tweet_index` values so deterministic Pygments PNG cards can be rendered.\n"
            "- Optionally include a clean `mermaid_diagram` if it clarifies system flow.\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_ig_director_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for IGDirector."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `IGDirector`, creating a tight 30-45s vertical Instagram Reel technical script and Phase 2 background visual prompt.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## Platform Constraints (IGReelScriptSchema)\n"
            f"- `caption` MUST stay <= {cfg.char_limits.ig_caption_max} characters.\n"
            "- Break the Reel into sequential `scenes` (`scene_number` starting at 1, realistic `duration_sec`, `voiceover_line`, short `on_screen_subtitle`, and `visual_directive`).\n"
            "- `total_duration_sec` should equal the sum of scene durations.\n"
            "- `comfy_background_prompt`: detailed, text-free 9:16 visual scene description for Phase 2 ComfyUI rendering.\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_auditor_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for FinalIronerAuditor."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        report = _format_state_json(ctx.state.get("security_scan_report"))
        linkedin = _format_state_json(ctx.state.get("linkedin_draft"))
        x_draft = _format_state_json(ctx.state.get("x_draft"))
        ig_script = _format_state_json(ctx.state.get("ig_script"))
        master = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `FinalIronerAuditor`, the final quality, accuracy, and security gate.\n"
            "Inspect the deterministic `security_scan_report` and all three platform drafts.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## Audit Rules\n"
            "1. If `security_scan_report.passed` is `false`, you MUST NOT call `approve_and_exit_loop`. Call `record_qa_feedback` listing every finding clearly and specifically.\n"
            "2. Check all drafts for banned hype words, wrong language (`content_language`), technical inaccuracies against the master article, or weak formatting.\n"
            f"3. Double-check character limits: X tweet <= {cfg.char_limits.x_tweet_max}, LinkedIn <= {cfg.char_limits.linkedin_post_max}, IG caption <= {cfg.char_limits.ig_caption_max}.\n"
            "4. If everything is 100% clean, accurate, compliant, and `security_scan_report.passed == true`, call `approve_and_exit_loop` immediately.\n"
            "5. Otherwise call `record_qa_feedback` with surgical, actionable fix instructions naming the exact draft key(s) (`linkedin_draft`, `x_draft`, `ig_script`).\n\n"
            "## Deterministic Security Scan Report\n"
            f"{report}\n\n"
            "## Drafts Under Review\n"
            f"### linkedin_draft\n{linkedin}\n\n"
            f"### x_draft\n{x_draft}\n\n"
            f"### ig_script\n{ig_script}\n\n"
            f"### Reference Master Article\n{master}"
        )

    return _instruction


def build_revision_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for RevisionAgent."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        qa_feedback = ctx.state.get("qa_feedback", "")
        linkedin = _format_state_json(ctx.state.get("linkedin_draft"))
        x_draft = _format_state_json(ctx.state.get("x_draft"))
        ig_script = _format_state_json(ctx.state.get("ig_script"))
        return (
            "You are `RevisionAgent`, executing surgical fixes requested by `FinalIronerAuditor`.\n"
            "Only update the specific draft(s) flagged in `qa_feedback` using the corresponding tool:\n"
            "- `update_linkedin_draft(draft_json)`\n"
            "- `update_x_draft(draft_json)`\n"
            "- `update_ig_script(script_json)`\n\n"
            "Each tool requires valid JSON matching the exact Pydantic schema of that draft (preserve required fields!).\n"
            "If `qa_feedback` is empty, make no changes and respond briefly.\n\n"
            f"{_voice_and_guardrails_block(cfg)}\n"
            "## QA Feedback to Resolve\n"
            f"{qa_feedback or '(none)'}\n\n"
            "## Current Drafts\n"
            f"### linkedin_draft\n{linkedin}\n\n"
            f"### x_draft\n{x_draft}\n\n"
            f"### ig_script\n{ig_script}"
        )

    return _instruction


def build_publisher_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for PublishingHouse."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        project_name = ctx.state.get("project_name", "campaign")
        media_bundle = _format_state_json(ctx.state.get("media_bundle"))
        return (
            "You are `PublishingHouse`, responsible for executing campaign publication in strict sequential order: LinkedIn -> X -> Instagram.\n"
            f"Current runtime mode: `publisher_mode={cfg.publisher_mode}`, `auto_approval={cfg.auto_approval}`.\n"
            "Always invoke `publish_campaign` immediately.\n"
            "- If `publish_campaign` returns `status='pending_confirmation'`, clearly summarize the preview and ask the human user to approve or reject.\n"
            "- If `publish_campaign` returns `status='published'`, report the exact sequential results (`linkedin`, `x`, `instagram`) and output artifact paths.\n"
            "- If `publish_campaign` returns `status='cancelled'`, confirm that publishing was aborted safely.\n\n"
            f"## Project: `{project_name}`\n"
            f"## Media Bundle\n{media_bundle}"
        )

    return _instruction
