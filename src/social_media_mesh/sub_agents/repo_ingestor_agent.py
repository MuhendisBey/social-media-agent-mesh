"""Deterministic ADK BaseAgent for cloning/walking and packing target repositories."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from google.adk.agents import BaseAgent, InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types
from typing_extensions import override

from social_media_mesh.settings import load_runtime_config
from social_media_mesh.tools.repo_packer import extract_repo_source, pack_repository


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
        source = ctx.session.state.get("repo_source") or extract_repo_source(user_text)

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
        try:
            packed = pack_repository(
                source,
                max_repo_chars=cfg.repo_ingestion.max_repo_chars,
                max_file_bytes=cfg.repo_ingestion.max_file_bytes,
                clone_timeout_sec=cfg.repo_ingestion.clone_timeout_sec,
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

        summary = (
            f"Ingested `{packed.project_name}` ({len(packed.included_files)} files included, "
            f"{packed.skipped_files} excluded, {len(packed.markdown)} chars"
            f"{', truncated to budget' if packed.truncated else ''})."
        )
        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part(text=summary)]),
            actions=EventActions(
                state_delta={
                    "repo_source": packed.source,
                    "project_name": packed.project_name,
                    "repo_context": packed.markdown,
                }
            ),
        )
