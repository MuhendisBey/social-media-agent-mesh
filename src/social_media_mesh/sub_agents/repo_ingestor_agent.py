"""Deterministic ADK BaseAgent for cloning/walking and packing target repositories."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import BaseAgent, InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types
from typing_extensions import override

from social_media_mesh.settings import load_runtime_config
from social_media_mesh.tools.repo_packer import pack_repository, parse_user_request


def _extract_user_text(ctx: InvocationContext) -> str:
    if not ctx.user_content or not ctx.user_content.parts:
        return ""
    parts = [part.text for part in ctx.user_content.parts if getattr(part, "text", None)]
    return "\n".join(parts).strip()


class RepoIngestorAgent(BaseAgent):
    """Deterministic BaseAgent that packs a local directory or remote Git URL without LLM tokens."""

    def __init__(self, name: str = "RepoIngestorAgent") -> None:
        super().__init__(
            name=name,
            description=(
                "Deterministically clones/walks a target repository while excluding secrets, "
                "lockfiles, and binaries, writing packed Markdown into session state."
            ),
        )

    @override
    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        user_text = _extract_user_text(ctx)
        parsed = parse_user_request(user_text)
        source = parsed.repo_source or ctx.session.state.get("repo_source")

        if not source:
            ctx.end_invocation = True
            yield Event(
                author=self.name,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            text=(
                                "Please provide a valid GitHub/Git repository URL or local project "
                                "directory path so I can ingest it and run the pipeline."
                            )
                        )
                    ],
                ),
            )
            return

        cfg = load_runtime_config()
        if parsed.repo_source:
            requested_mode = parsed.story_mode
            user_brief = parsed.user_brief
            target_channels = parsed.target_channels
        else:
            requested_mode = parsed.story_mode or ctx.session.state.get("story_mode")
            user_brief = parsed.user_brief or str(ctx.session.state.get("user_brief", "") or "")
            target_channels = parsed.target_channels or ctx.session.state.get("target_channels")

        mode_key, _ = cfg.resolve_story_mode(requested_mode)

        try:
            packed = pack_repository(
                source,
                max_repo_chars=cfg.repo_ingestion.max_repo_chars,
                max_file_bytes=cfg.repo_ingestion.max_file_bytes,
                clone_timeout_sec=cfg.repo_ingestion.clone_timeout_sec,
                user_brief=user_brief,
            )
        except Exception as exc:
            ctx.end_invocation = True
            yield Event(
                author=self.name,
                content=types.Content(
                    role="model",
                    parts=[types.Part(text=f"Repository ingestion failed for '{source}': {exc}")],
                ),
            )
            return

        channels_str = ", ".join(target_channels) if target_channels else "all"

        brief_note = f", brief='{user_brief[:80]}'" if user_brief else ""
        channels_note = f", channels=[{channels_str}]"
        summary = (
            f"Ingested `{packed.project_name}` ({len(packed.included_files)} files included, "
            f"{packed.skipped_files} excluded, {len(packed.markdown)} chars"
            f"{', truncated to budget' if packed.truncated else ''}; "
            f"story_mode=`{mode_key}`{channels_note}{brief_note})."
        )
        delta: dict[str, Any] = {
            "repo_source": packed.source,
            "project_name": packed.project_name,
            "repo_context": packed.markdown,
            "story_mode": mode_key,
            "user_brief": user_brief,
        }
        if parsed.repo_source or target_channels is not None:
            delta["target_channels"] = target_channels

        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part(text=summary)]),
            actions=EventActions(state_delta=delta),
        )
