"""Deterministic ADK BaseAgent rendering X code cards, Mermaid diagrams, and ComfyUI JSON."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from pathlib import Path

from google.adk.agents import BaseAgent, InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types
from typing_extensions import override

from social_media_mesh.schemas import (
    IGReelScriptSchema,
    MediaBundleSchema,
    XThreadSchema,
)
from social_media_mesh.settings import load_runtime_config
from social_media_mesh.tools.media_engine import create_media_engine
from social_media_mesh.tools.storage_retention import (
    prune_adk_sessions_and_artifacts,
    prune_output_campaigns,
)
from social_media_mesh.tools.x_asset_renderer import render_code_cards, render_mermaid_diagram


def _sanitize_project_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip()).strip("-")
    return slug or "campaign"


async def _save_file_artifact(
    ctx: InvocationContext, path: Path, mime_type: str
) -> tuple[str, int] | None:
    """Persist a generated local asset as an ADK session artifact for browser preview."""
    if ctx.artifact_service is None or not path.is_file():
        return None
    version = await ctx.artifact_service.save_artifact(
        app_name=ctx.app_name,
        user_id=ctx.user_id,
        session_id=ctx.session.id,
        filename=path.name,
        artifact=types.Part.from_bytes(data=path.read_bytes(), mime_type=mime_type),
    )
    return path.name, version


class MediaProductionAgent(BaseAgent):
    """Deterministic BaseAgent generating lightweight X PNGs and Phase 2 ComfyUI JSON."""

    def __init__(self, name: str = "MediaProductionAgent") -> None:
        super().__init__(
            name=name,
            description=(
                "Deterministically renders Pygments+Pillow code cards, Mermaid architecture PNGs "
                "(with .mmd fallback), and Phase 2 ComfyUI JSON payloads."
            ),
        )

    @override
    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        cfg = load_runtime_config()
        state = ctx.session.state

        master_raw = state.get("master_article")
        project_name = str(
            state.get("project_name")
            or (master_raw.get("project_name") if isinstance(master_raw, dict) else None)
            or "campaign"
        )
        slug = _sanitize_project_slug(project_name)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        campaign_dir = Path(cfg.output_base_dir) / f"{stamp}_{slug}"
        campaign_dir.mkdir(parents=True, exist_ok=True)

        x_draft = XThreadSchema.model_validate(state["x_draft"])
        ig_script = IGReelScriptSchema.model_validate(state["ig_script"])

        code_paths = render_code_cards(x_draft.code_snippets, campaign_dir)

        mermaid_source = x_draft.mermaid_diagram
        if not mermaid_source and isinstance(master_raw, dict):
            mermaid_source = master_raw.get("mermaid_architecture_diagram")

        diagram_asset: str | None = None
        if mermaid_source and str(mermaid_source).strip():
            png_path, mmd_path = render_mermaid_diagram(
                str(mermaid_source), campaign_dir, cfg.mermaid_renderer
            )
            chosen = png_path or mmd_path
            diagram_asset = str(chosen) if chosen is not None else None

        media_engine = create_media_engine(cfg)
        comfy_payload_path = media_engine.generate_reel_assets(
            script=ig_script,
            output_dir=campaign_dir,
            project_name=slug,
        )

        artifact_delta: dict[str, int] = {}
        for path in code_paths:
            saved = await _save_file_artifact(ctx, path, "image/png")
            if saved:
                artifact_delta[saved[0]] = saved[1]

        if diagram_asset:
            diag_path = Path(diagram_asset)
            diag_mime = "image/png" if diag_path.suffix.lower() == ".png" else "text/plain"
            saved = await _save_file_artifact(ctx, diag_path, diag_mime)
            if saved:
                artifact_delta[saved[0]] = saved[1]

        saved_comfy = await _save_file_artifact(ctx, comfy_payload_path, "application/json")
        if saved_comfy:
            artifact_delta[saved_comfy[0]] = saved_comfy[1]

        bundle = MediaBundleSchema(
            output_dir=str(campaign_dir),
            x_code_images=[str(p) for p in code_paths],
            x_diagram_image=diagram_asset,
            ig_comfy_payload_path=str(comfy_payload_path),
            artifact_names=list(artifact_delta.keys()),
        )

        artifacts_note = (
            f" ADK UI Artifacts saved: {', '.join(bundle.artifact_names)}."
            if bundle.artifact_names
            else ""
        )

        out_prune = prune_output_campaigns(
            cfg.output_base_dir,
            cfg.storage,
            protect_dirs={campaign_dir},
        )
        adk_prune = await prune_adk_sessions_and_artifacts(ctx, cfg.storage)
        prune_note = (
            f" Pruned {len(out_prune.removed_campaigns)} old campaign(s), "
            f"{len(adk_prune.removed_sessions)} old session(s)."
            if (out_prune.removed_campaigns or adk_prune.removed_sessions)
            else ""
        )

        summary = (
            f"Rendered media assets in `{bundle.output_dir}`: "
            f"{len(bundle.x_code_images)} code card PNG(s), "
            f"diagram={bundle.x_diagram_image or 'none'}, "
            f"ComfyUI payload={bundle.ig_comfy_payload_path}.{artifacts_note}{prune_note}"
        )
        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part(text=summary)]),
            actions=EventActions(
                state_delta={"media_bundle": bundle.model_dump()},
                artifact_delta=artifact_delta,
            ),
        )
