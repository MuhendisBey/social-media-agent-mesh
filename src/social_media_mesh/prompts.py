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


def _voice_and_guardrails_block(cfg: RuntimeConfig, ctx: ReadonlyContext) -> str:
    hype_words = ", ".join(cfg.banned_hype_words) if cfg.banned_hype_words else "(none)"
    sensitive = (
        ", ".join(cfg.custom_sensitive_terms)
        if cfg.custom_sensitive_terms
        else "(none configured)"
    )
    mode_key, mode_guidance = cfg.resolve_story_mode(ctx.state.get("story_mode"))
    user_brief = str(ctx.state.get("user_brief", "") or "").strip()
    perspective_instruction = (
        "Write in FIRST PERSON as the engineer who built this system ('I built...', "
        "'When I migrated...', 'Here is the bug I hit...'). NEVER frame yourself as an outsider reviewing someone else's PoC."
        if cfg.content_strategy.perspective == "first_person_builder"
        else "Write as an analytical senior systems engineer inspecting the codebase."
    )
    brief_line = (
        f"- **Author's Specific Brief / Focus (PRIORITY):** {user_brief}\n"
        if user_brief
        else ""
    )
    return (
        f"## Language, Story Mode & Engineering Brand Voice\n"
        f"- **Output Language:** `{cfg.content_language}` (write all reader-facing prose in this language; keep code identifiers and technical terms accurate).\n"
        f"- **Perspective:** {perspective_instruction}\n"
        f"- **Active Story Mode:** `{mode_key}` — {mode_guidance}\n"
        f"{brief_line}"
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
            "Do NOT invent files, benchmarks, metrics, or capabilities that are absent from the repository.\n"
            "Keep full technical depth here, AND explicitly spotlight the sharpest engineering turning point / 'aha!' discovery so social editors can tell an engaging story.\n\n"
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
            "## Deliverables (MasterArticleSchema)\n"
            f"- `project_name`: `{project_name}`\n"
            "- `problem_statement` & `architecture_overview`: clear engineering trade-offs, turning points, and control flow.\n"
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
        cs = cfg.content_strategy
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `LinkedInEditor`, a senior technical storyteller writing an engaging LinkedIn post for the LinkedIn feed (NOT an academic journal summary).\n\n"
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
            "## Platform Constraints & Agency Pacing (LinkedInPostSchema)\n"
            f"- **Target Length:** aim for **{cs.linkedin_target_min_chars}–{cs.linkedin_target_max_chars} characters**; `full_text` MUST stay strictly <= {cfg.char_limits.linkedin_post_max} characters.\n"
            "- **One-Story Rule:** pick ONE strongest engineering story/turning point (or the Author's Specific Brief if given). Do NOT cram 4 unrelated technical topics into one post.\n"
            "- **Mandatory Paragraph Spacing:** use blank-line breaks (`\\n\\n`) every 1–2 short sentences so mobile readers can scan effortlessly. NEVER output a single unbroken wall of text.\n"
            "- **Scroll-Stopping Hook:** open with 1–2 crisp lines that create tension or curiosity before LinkedIn's '...see more' fold (do NOT clutter line 1 with minor library version numbers).\n"
            "- **Takeaways & Closer:** include at most 3 punchy `key_takeaways`, 3–5 hashtags, and end with a LinkedIn-native conversation opener unique to LinkedIn (never copy-paste the X/IG question).\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_x_thread_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for XThreadEditor."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        cs = cfg.content_strategy
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `XThreadEditor`, distilling the engineering story into a crisp, high-signal X (Twitter) thread and visual specs.\n\n"
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
            "## Platform Constraints & Agency Pacing (XThreadSchema)\n"
            f"- **Thread Length:** aim for **{cs.x_thread_min_tweets}–{cs.x_thread_max_tweets} tweets** (hard limit <= {cfg.char_limits.x_thread_max_tweets} tweets).\n"
            f"- **Per-Tweet Budget:** aim for <= {cs.x_tweet_target_max_chars} chars per tweet with breathable line breaks; EVERY tweet MUST be <= {cfg.char_limits.x_tweet_max} characters (hard limit).\n"
            "- Structure as a tight numbered story thread (`1/`, `2/`, ...): Hook -> Breaking Point -> Code/Architecture Insight -> Fix/Lesson.\n"
            "- Include 1–2 self-contained `code_snippets` referencing valid 0-based `tweet_index` values so Pygments PNG cards render cleanly.\n"
            "- Optionally include a clean `mermaid_diagram` if it clarifies system flow.\n"
            "- End the final tweet with an X-native punchline or crisp question distinct from LinkedIn and Instagram.\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_ig_director_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for IGDirector."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        cs = cfg.content_strategy
        article = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `IGDirector`, creating a fast, punchy vertical Instagram Reel technical script and Phase 2 ComfyUI background prompt.\n\n"
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
            "## Platform Constraints & Agency Pacing (IGReelScriptSchema)\n"
            f"- **Optimal Reel Runtime:** keep `total_duration_sec` strictly within **{cs.ig_reel_min_sec}–{cs.ig_reel_max_sec} seconds** (HARD CEILING <= {cs.ig_reel_max_hard_sec}s; high completion & replay wins on Reels).\n"
            f"- **Snappy Scenes:** structure into ~**{cs.ig_reel_target_scenes} scenes** (`3–6s` each; Scene 1 MUST be a `2–4s` thumb-stopping hook). `total_duration_sec` MUST equal the exact sum of scene durations.\n"
            "- **Spoken vs. On-Screen Rule:** write `voiceover_line` strictly for the EAR in natural spoken language. NEVER put mouthful class names, file extensions, package paths, or Docker tags inside `voiceover_line` — put exact class/code identifiers in short `on_screen_subtitle` and `visual_directive` instead!\n"
            f"- **Caption:** aim for **250–{cs.ig_caption_target_max_chars} chars** (hard limit <= {cfg.char_limits.ig_caption_max}), 4–6 targeted hashtags, and an Instagram-native CTA distinct from LinkedIn/X.\n"
            "- `comfy_background_prompt`: detailed, text-free 9:16 visual scene description for Phase 2 ComfyUI rendering.\n\n"
            "## Master Article\n"
            f"{article}"
        )

    return _instruction


def build_auditor_instruction() -> Callable[[ReadonlyContext], str]:
    """InstructionProvider for FinalIronerAuditor."""

    def _instruction(ctx: ReadonlyContext) -> str:
        cfg = load_runtime_config()
        cs = cfg.content_strategy
        report = _format_state_json(ctx.state.get("security_scan_report"))
        linkedin = _format_state_json(ctx.state.get("linkedin_draft"))
        x_draft = _format_state_json(ctx.state.get("x_draft"))
        ig_script = _format_state_json(ctx.state.get("ig_script"))
        master = _format_state_json(ctx.state.get("master_article"))
        return (
            "You are `FinalIronerAuditor`, the final quality, storytelling, accuracy, and security gate.\n"
            "Inspect the deterministic `security_scan_report` and all three platform drafts.\n\n"
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
            "## Audit Rules\n"
            "1. If `security_scan_report.passed` is `false`, you MUST NOT call `approve_and_exit_loop`. Call `record_qa_feedback` listing every finding clearly and specifically.\n"
            "2. Verify narrative alignment: drafts MUST follow the active `story_mode`, `user_brief` (if set), and configured `perspective` (no outsider 'I reviewed a PoC' voice when `first_person_builder` is active).\n"
            f"3. Enforce agency pacing & readability:\n"
            f"   - LinkedIn (`linkedin_draft`): single focused story, blank-line paragraph breaks (`\\n\\n`), engaging hook, ~{cs.linkedin_target_min_chars}–{cs.linkedin_target_max_chars} chars (hard max {cfg.char_limits.linkedin_post_max}).\n"
            f"   - X (`x_draft`): {cs.x_thread_min_tweets}–{cs.x_thread_max_tweets} tight tweets (hard max {cfg.char_limits.x_thread_max_tweets}), each <= {cfg.char_limits.x_tweet_max} chars.\n"
            f"   - Instagram (`ig_script`): {cs.ig_reel_min_sec}–{cs.ig_reel_max_sec}s total (hard max {cs.ig_reel_max_hard_sec}s), natural spoken `voiceover_line` (no mouthful class names/Docker tags read aloud), caption <= {cfg.char_limits.ig_caption_max}.\n"
            "4. Check that LinkedIn, X, and Instagram each have distinct platform-tailored closers (flag copy-pasted identical ending questions!), zero banned hype words, correct `content_language`, and full technical truthfulness against `master_article`.\n"
            "5. If everything passes security and agency quality checks, call `approve_and_exit_loop` immediately.\n"
            "6. Otherwise call `record_qa_feedback` with surgical, actionable fix instructions naming the exact draft key(s) (`linkedin_draft`, `x_draft`, `ig_script`).\n\n"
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
            f"{_voice_and_guardrails_block(cfg, ctx)}\n"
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
            "- Visual media assets (`x_code_*.png`, diagram, ComfyUI JSON) are already saved in the ADK Web UI **Artifacts** tab for preview, and `campaign_preview.md` + `campaign_manifest.json` are added upon publish.\n"
            "- If `publish_campaign` returns `status='pending_confirmation'`, clearly summarize the preview, remind the reviewer they can inspect visuals in the ADK UI **Artifacts** tab, and ask them to approve or reject.\n"
            "- If `publish_campaign` returns `status='published'`, report the exact sequential results (`linkedin`, `x`, `instagram`), ADK UI artifact filenames, and output file paths.\n"
            "- If `publish_campaign` returns `status='cancelled'`, confirm that publishing was aborted safely.\n\n"
            f"## Project: `{project_name}`\n"
            f"## Media Bundle\n{media_bundle}"
        )

    return _instruction
