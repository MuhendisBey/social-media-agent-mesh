"""Pluggable Publisher Engine (DryRun & Postiz) and ADK HITL confirmation gate."""

from __future__ import annotations

import json
import re
import shutil
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from social_media_mesh.schemas import (
    CampaignBundle,
    IGReelScriptSchema,
    LinkedInPostSchema,
    MasterArticleSchema,
    MediaBundleSchema,
    XThreadSchema,
)
from social_media_mesh.settings import EnvSettings, RuntimeConfig, get_env_settings, load_runtime_config
from social_media_mesh.tools.storage_retention import cleanup_rejected_campaign_dir


def _sanitize_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip()).strip("-")
    return slug or "campaign"


_ZWSP = "\u200B"
_HTTP_URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]]+", re.IGNORECASE)
_BARE_DOTTED_TOKEN_RE = re.compile(r"(?<=[A-Za-z0-9_-])\.(?=[A-Za-z]{2})")


def sanitize_social_autolinks(text: str) -> str:
    """Break bare `word.tld` tokens with ZWSP so LinkedIn/X do not auto-link code/filenames.

    Preserves explicit `http://` and `https://` URLs, numeric/version tokens (`v1.1.0`, `0.85`),
    ellipses (`...`), single-letter abbreviations (`e.g.`), and inline Markdown backticks.
    """
    if not text or "." not in text:
        return text

    parts: list[str] = []
    last_end = 0
    for match in _HTTP_URL_RE.finditer(text):
        if match.start() > last_end:
            parts.append(
                _BARE_DOTTED_TOKEN_RE.sub(f".{_ZWSP}", text[last_end : match.start()])
            )
        parts.append(match.group(0))
        last_end = match.end()

    if last_end < len(text):
        parts.append(_BARE_DOTTED_TOKEN_RE.sub(f".{_ZWSP}", text[last_end:]))

    return "".join(parts)


class PublisherInterface(ABC):
    """Strategy interface enforcing strict sequential LinkedIn -> X -> Instagram publishing."""

    mode_name: str = "abstract"

    @abstractmethod
    def publish_linkedin(self, campaign: CampaignBundle) -> dict[str, Any]:
        """Publish the LinkedIn post."""

    @abstractmethod
    def publish_x(self, campaign: CampaignBundle) -> dict[str, Any]:
        """Publish the X thread and rendered visual assets."""

    @abstractmethod
    def publish_instagram(self, campaign: CampaignBundle) -> dict[str, Any]:
        """Publish or stage the Instagram Reel campaign."""

    def publish_all(
        self,
        campaign: CampaignBundle,
        enabled_channels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Publish sequentially in strict order for selected channels."""
        all_channels = ["linkedin", "x", "instagram"]
        targets = set(
            c.lower().strip() for c in (enabled_channels or all_channels) if c
        )
        sequence = [c for c in all_channels if c in targets]
        if not sequence:
            sequence = list(all_channels)

        results: dict[str, Any] = {}
        if "linkedin" in sequence:
            results["linkedin"] = self.publish_linkedin(campaign)
        else:
            results["linkedin"] = {"channel": "linkedin", "status": "skipped"}

        if "x" in sequence:
            results["x"] = self.publish_x(campaign)
        else:
            results["x"] = {"channel": "x", "status": "skipped"}

        if "instagram" in sequence:
            results["instagram"] = self.publish_instagram(campaign)
        else:
            results["instagram"] = {"channel": "instagram", "status": "skipped"}

        return {
            "status": "published",
            "mode": self.mode_name,
            "sequence": sequence,
            "results": results,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }


class DryRunPublisher(PublisherInterface):
    """Safe default publisher exporting `campaign_preview.md` and artifacts locally."""

    mode_name = "dry_run"

    def __init__(self, output_base_dir: str | Path = "outputs") -> None:
        self.output_base_dir = Path(output_base_dir)
        self._resolved_campaign_dir: Path | None = None

    def _resolve_campaign_dir(self, campaign: CampaignBundle) -> Path:
        if self._resolved_campaign_dir is not None:
            return self._resolved_campaign_dir

        media_dir_str = (campaign.media_bundle.output_dir or "").strip()
        if media_dir_str:
            candidate = Path(media_dir_str)
            if candidate.is_dir():
                self._resolved_campaign_dir = candidate
                return candidate

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        slug = _sanitize_slug(campaign.project_name)
        target = self.output_base_dir / f"{stamp}_{slug}"
        target.mkdir(parents=True, exist_ok=True)
        self._resolved_campaign_dir = target
        return target

    def _stage_asset(self, asset_path_str: str | None, target_dir: Path) -> str | None:
        if not asset_path_str:
            return None
        src = Path(asset_path_str)
        if not src.is_file():
            return asset_path_str
        dest = target_dir / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        return dest.name

    def _write_campaign_preview(
        self,
        campaign: CampaignBundle,
        target_dir: Path,
    ) -> Path:
        staged_code_imgs = [
            self._stage_asset(path, target_dir) or path
            for path in campaign.media_bundle.x_code_images
        ]
        staged_diagram = self._stage_asset(campaign.media_bundle.x_diagram_image, target_dir)
        staged_comfy = self._stage_asset(campaign.media_bundle.ig_comfy_payload_path, target_dir)

        lines: list[str] = [
            f"# Campaign Preview: {campaign.project_name}",
            "",
            f"- **Generated (UTC):** {datetime.now(timezone.utc).isoformat()}",
            "- **Publish Sequence:** `LinkedIn -> X -> Instagram`",
            "- **Mode:** `dry_run`",
            "",
            "---",
            "",
            "## 1. LinkedIn Post",
            "",
            campaign.linkedin_draft.full_text.strip(),
            "",
            "**Key Takeaways:**",
            *[f"- {item}" for item in campaign.linkedin_draft.key_takeaways],
            "",
            "---",
            "",
            "## 2. X (Twitter) Thread",
            "",
        ]

        for idx, tweet in enumerate(campaign.x_draft.tweets):
            lines.append(f"### Tweet {idx + 1} ({len(tweet)} chars)")
            lines.append(tweet)
            lines.append("")

        if staged_code_imgs:
            lines.append("### Rendered X Code Cards")
            for img in staged_code_imgs:
                lines.append(f"- `{img}`")
            lines.append("")

        if staged_diagram:
            lines.append("### Rendered X Architecture Diagram")
            lines.append(f"- `{staged_diagram}`")
            lines.append("")

        lines.extend(
            [
                "---",
                "",
                "## 3. Instagram Reel Script & Phase 2 ComfyUI Payload",
                "",
                f"**Total Duration:** {campaign.ig_script.total_duration_sec}s",
                "",
                f"**Caption:**\n\n{campaign.ig_script.caption}",
                "",
                f"**Hashtags:** {' '.join(campaign.ig_script.hashtags)}",
                "",
                f"**ComfyUI JSON Payload:** `{staged_comfy}`",
                "",
                "| Scene | Duration (s) | Voiceover | On-Screen Subtitle | Visual Directive |",
                "| --- | --- | --- | --- | --- |",
            ]
        )

        for scene in campaign.ig_script.scenes:
            vo = scene.voiceover_line.replace("|", "\\|")
            sub = scene.on_screen_subtitle.replace("|", "\\|")
            vis = scene.visual_directive.replace("|", "\\|")
            lines.append(
                f"| {scene.scene_number} | {scene.duration_sec} | {vo} | {sub} | {vis} |"
            )

        if campaign.master_article is not None:
            lines.extend(
                [
                    "",
                    "---",
                    "",
                    f"## 4. Master Technical Article: {campaign.master_article.title}",
                    "",
                    campaign.master_article.full_markdown.strip(),
                ]
            )

        preview_path = target_dir / "campaign_preview.md"
        preview_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return preview_path

    def publish_linkedin(self, campaign: CampaignBundle) -> dict[str, Any]:
        target_dir = self._resolve_campaign_dir(campaign)
        return {
            "channel": "linkedin",
            "status": "dry_run_staged",
            "char_count": len(campaign.linkedin_draft.full_text),
            "output_dir": str(target_dir),
        }

    def publish_x(self, campaign: CampaignBundle) -> dict[str, Any]:
        target_dir = self._resolve_campaign_dir(campaign)
        return {
            "channel": "x",
            "status": "dry_run_staged",
            "tweet_count": len(campaign.x_draft.tweets),
            "media_count": len(campaign.media_bundle.x_code_images)
            + (1 if campaign.media_bundle.x_diagram_image else 0),
            "output_dir": str(target_dir),
        }

    def publish_instagram(self, campaign: CampaignBundle) -> dict[str, Any]:
        target_dir = self._resolve_campaign_dir(campaign)
        return {
            "channel": "instagram",
            "status": "dry_run_staged",
            "comfy_payload_path": campaign.media_bundle.ig_comfy_payload_path,
            "output_dir": str(target_dir),
        }

    def publish_all(
        self,
        campaign: CampaignBundle,
        enabled_channels: list[str] | None = None,
    ) -> dict[str, Any]:
        self._resolved_campaign_dir = None
        output = super().publish_all(campaign, enabled_channels=enabled_channels)
        target_dir = self._resolve_campaign_dir(campaign)
        preview_path = self._write_campaign_preview(campaign, target_dir)

        manifest_path = target_dir / "campaign_manifest.json"
        output["preview_path"] = str(preview_path)
        output["manifest_path"] = str(manifest_path)
        manifest_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
        return output


class PostizPublisher(PublisherInterface):
    """REST client publishing sequentially to a self-hosted or cloud Postiz instance."""

    mode_name = "postiz"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        post_type: str = "draft",
        scheduled_date: str | None = None,
        integration_ids: dict[str, str] | None = None,
        timeout_sec: int = 30,
        client: httpx.Client | None = None,
    ) -> None:
        if not base_url or not base_url.strip():
            raise ValueError("PUBLISHER_BASE_URL must be configured for PostizPublisher.")
        if not api_key or not api_key.strip() or api_key.startswith("YOUR_"):
            raise ValueError("Valid PUBLISHER_API_KEY must be configured for PostizPublisher.")

        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.post_type = post_type
        self.scheduled_date = scheduled_date
        self.integration_ids = dict(integration_ids or {})
        self.timeout_sec = timeout_sec
        self._client = client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": self.api_key}

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=self.timeout_sec), True

    def _resolve_integration_id(self, channel: str) -> str:
        configured = (self.integration_ids.get(channel) or "").strip()
        if configured:
            return configured

        client, owns = self._get_client()
        try:
            resp = client.get(f"{self.base_url}/integrations", headers=self._headers())
            resp.raise_for_status()
            items = resp.json()
        finally:
            if owns:
                client.close()

        aliases = {"x": ("x", "twitter"), "linkedin": ("linkedin",), "instagram": ("instagram",)}
        targets = aliases.get(channel, (channel,))
        if isinstance(items, list):
            for item in items:
                ident = str(item.get("identifier", "")).lower()
                name = str(item.get("name", "")).lower()
                if any(alias in ident or alias in name for alias in targets):
                    return str(item["id"])
        raise RuntimeError(f"No Postiz integration found for channel '{channel}'.")

    def _upload_media(self, file_path: str) -> dict[str, str] | None:
        path = Path(file_path)
        if not path.is_file() or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".mp4"}:
            return None

        mime = "video/mp4" if path.suffix.lower() == ".mp4" else "image/png"
        client, owns = self._get_client()
        try:
            with path.open("rb") as fh:
                resp = client.post(
                    f"{self.base_url}/upload",
                    headers=self._headers(),
                    files={"file": (path.name, fh, mime)},
                )
            resp.raise_for_status()
            data = resp.json()
            return {"id": str(data["id"]), "path": str(data["path"])}
        finally:
            if owns:
                client.close()

    def _create_post(
        self,
        integration_id: str,
        values: list[dict[str, Any]],
        provider_type: str,
        publish_date: str | None = None,
    ) -> tuple[dict[str, Any] | list[Any], str]:
        target_date = (
            publish_date
            or self.scheduled_date
            or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        )
        payload = {
            "type": self.post_type,
            "date": target_date,
            "shortLink": False,
            "tags": [],
            "posts": [
                {
                    "integration": {"id": integration_id},
                    "value": values,
                    "settings": {"__type": provider_type},
                }
            ],
        }
        client, owns = self._get_client()
        try:
            resp = client.post(
                f"{self.base_url}/posts",
                headers={**self._headers(), "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            return resp.json(), target_date
        finally:
            if owns:
                client.close()

    def publish_linkedin(self, campaign: CampaignBundle) -> dict[str, Any]:
        integration_id = self._resolve_integration_id("linkedin")
        images: list[dict[str, str]] = []
        attached_assets: list[str] = []

        # Collect valid raster image assets (.png, .jpg, etc.), strictly excluding .mmd fallbacks
        valid_img_extensions = {".png", ".jpg", ".jpeg", ".webp"}
        image_candidates: list[str] = []
        if (
            campaign.media_bundle.x_diagram_image
            and Path(campaign.media_bundle.x_diagram_image).suffix.lower() in valid_img_extensions
        ):
            image_candidates.append(campaign.media_bundle.x_diagram_image)
        for code_img in campaign.media_bundle.x_code_images:
            if Path(code_img).suffix.lower() in valid_img_extensions:
                image_candidates.append(code_img)

        # Upload candidate images (prefer diagram, plus rendered code cards)
        for candidate in image_candidates:
            uploaded = self._upload_media(candidate)
            if uploaded:
                images.append(uploaded)
                attached_assets.append(candidate)

        values: list[dict[str, Any]] = [
            {
                "content": sanitize_social_autolinks(campaign.linkedin_draft.full_text),
                "image": images,
            }
        ]
        response, target_date = self._create_post(
            integration_id, values, provider_type="linkedin"
        )
        post_id = None
        if isinstance(response, list) and response and isinstance(response[0], dict):
            post_id = response[0].get("id")
        elif isinstance(response, dict):
            post_id = response.get("id")

        return {
            "channel": "linkedin",
            "status": "submitted",
            "post_type": self.post_type,
            "publish_date": target_date,
            "post_id": post_id,
            "integration_id": integration_id,
            "attached_image": attached_assets[0] if attached_assets else None,
            "attached_images": attached_assets,
            "response": response,
        }

    def publish_x(self, campaign: CampaignBundle) -> dict[str, Any]:
        integration_id = self._resolve_integration_id("x")
        tweet_images: dict[int, list[dict[str, str]]] = {}

        for snippet, img_path in zip(
            campaign.x_draft.code_snippets,
            campaign.media_bundle.x_code_images,
        ):
            if Path(img_path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                uploaded = self._upload_media(img_path)
                if uploaded:
                    tweet_images.setdefault(snippet.tweet_index, []).append(uploaded)

        if (
            campaign.media_bundle.x_diagram_image
            and Path(campaign.media_bundle.x_diagram_image).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ):
            diag_uploaded = self._upload_media(campaign.media_bundle.x_diagram_image)
            if diag_uploaded:
                last_idx = max(0, len(campaign.x_draft.tweets) - 1)
                tweet_images.setdefault(last_idx, []).append(diag_uploaded)

        values = [
            {
                "content": sanitize_social_autolinks(tweet),
                "image": tweet_images.get(idx, []),
            }
            for idx, tweet in enumerate(campaign.x_draft.tweets)
        ]
        response, target_date = self._create_post(
            integration_id, values, provider_type="x"
        )
        post_id = None
        if isinstance(response, list) and response and isinstance(response[0], dict):
            post_id = response[0].get("id")
        elif isinstance(response, dict):
            post_id = response.get("id")

        return {
            "channel": "x",
            "status": "submitted",
            "post_type": self.post_type,
            "publish_date": target_date,
            "post_id": post_id,
            "integration_id": integration_id,
            "response": response,
        }

    def publish_instagram(self, campaign: CampaignBundle) -> dict[str, Any]:
        # v1.0 produces a Phase 2 ComfyUI JSON stub rather than an MP4 video asset.
        return {
            "channel": "instagram",
            "status": "pending_phase2_video",
            "comfy_payload_path": campaign.media_bundle.ig_comfy_payload_path,
            "caption_preview": campaign.ig_script.caption,
        }


def create_publisher(config: RuntimeConfig, env: EnvSettings) -> PublisherInterface:
    """Instantiate the configured PublisherInterface strategy."""
    if config.publisher_mode == "dry_run":
        return DryRunPublisher(output_base_dir=config.output_base_dir)
    if config.publisher_mode == "postiz":
        return PostizPublisher(
            base_url=env.publisher_base_url or "",
            api_key=env.publisher_api_key or "",
            post_type=config.postiz.post_type,
            scheduled_date=config.postiz.scheduled_date,
            integration_ids=config.postiz.integration_ids,
            timeout_sec=config.postiz.timeout_sec,
        )
    raise ValueError(f"Unsupported publisher_mode: {config.publisher_mode}")


def _build_campaign_from_state(state: dict[str, Any]) -> CampaignBundle:
    master_raw = state.get("master_article")
    master_article = MasterArticleSchema.model_validate(master_raw) if isinstance(master_raw, dict) else None
    linkedin = LinkedInPostSchema.model_validate(state["linkedin_draft"])
    x_draft = XThreadSchema.model_validate(state["x_draft"])
    ig_script = IGReelScriptSchema.model_validate(state["ig_script"])
    media_bundle = MediaBundleSchema.model_validate(state["media_bundle"])
    project_name = (
        state.get("project_name")
        or (master_article.project_name if master_article else None)
        or "campaign"
    )
    return CampaignBundle(
        project_name=str(project_name),
        master_article=master_article,
        linkedin_draft=linkedin,
        x_draft=x_draft,
        ig_script=ig_script,
        media_bundle=media_bundle,
    )


def _resolve_target_channels(
    state_channels: Any,
    config: RuntimeConfig,
) -> list[str]:
    """Determine effective channels from session state or runtime configuration."""
    if isinstance(state_channels, list) and state_channels:
        return [str(c).lower().strip() for c in state_channels if c]
    if config.enabled_channels:
        return [str(c).lower().strip() for c in config.enabled_channels if c]
    return ["linkedin", "x", "instagram"]


def _format_confirmation_preview(
    campaign: CampaignBundle,
    config: RuntimeConfig,
    target_channels: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    effective_channels = target_channels or ["linkedin", "x", "instagram"]
    payload = {
        "project_name": campaign.project_name,
        "publisher_mode": config.publisher_mode,
        "publish_sequence": effective_channels,
        "linkedin_preview": campaign.linkedin_draft.full_text,
        "x_tweets": campaign.x_draft.tweets,
        "instagram_caption": campaign.ig_script.caption,
        "media_bundle": campaign.media_bundle.model_dump(),
    }
    artifacts_line = (
        ", ".join(campaign.media_bundle.artifact_names)
        if campaign.media_bundle.artifact_names
        else "none"
    )
    channels_display = " -> ".join(
        [c.capitalize() for c in effective_channels]
    )
    hint = (
        f"Approve publishing '{campaign.project_name}' in mode '{config.publisher_mode}' "
        f"({channels_display})?\n\n"
        f"- Target channels: {', '.join(effective_channels)}\n"
        f"- LinkedIn chars: {len(campaign.linkedin_draft.full_text)}\n"
        f"- X tweets: {len(campaign.x_draft.tweets)} | code cards: {len(campaign.media_bundle.x_code_images)}\n"
        f"- Diagram asset: {campaign.media_bundle.x_diagram_image or 'none'}\n"
        f"- IG ComfyUI payload: {campaign.media_bundle.ig_comfy_payload_path}\n"
        f"- ADK UI Artifacts ready for preview: {artifacts_line}"
    )
    return hint, payload


async def _save_output_artifacts(
    tool_context: ToolContext, result: dict[str, Any]
) -> list[str]:
    """Persist published markdown/JSON summaries as ADK UI artifacts when available."""
    saved_names: list[str] = []
    targets = (
        ("preview_path", "text/markdown"),
        ("manifest_path", "application/json"),
    )
    for result_key, mime_type in targets:
        raw_path = result.get(result_key)
        if not raw_path:
            continue
        path = Path(str(raw_path))
        if not path.is_file():
            continue
        try:
            await tool_context.save_artifact(
                filename=path.name,
                artifact=types.Part.from_bytes(
                    data=path.read_bytes(), mime_type=mime_type
                ),
            )
            saved_names.append(path.name)
        except (AttributeError, ValueError):
            # Unit tests with mock ToolContext or sessions without ArtifactService
            continue
    return saved_names


async def publish_campaign(tool_context: ToolContext) -> dict[str, Any]:
    """ADK tool executing the runtime-toggleable HITL gate and sequential publisher."""
    config = load_runtime_config()
    env = get_env_settings()
    raw_state = tool_context.state
    state_dict = raw_state.to_dict() if hasattr(raw_state, "to_dict") else dict(raw_state)
    campaign = _build_campaign_from_state(state_dict)
    target_channels = _resolve_target_channels(state_dict.get("target_channels"), config)

    if not config.auto_approval:
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            hint, preview_payload = _format_confirmation_preview(
                campaign, config, target_channels=target_channels
            )
            tool_context.request_confirmation(hint=hint, payload=preview_payload)
            return {
                "status": "pending_confirmation",
                "published": False,
                "preview": preview_payload,
            }
        if not confirmation.confirmed:
            cleaned = False
            if config.storage.cleanup_on_reject:
                cleaned = cleanup_rejected_campaign_dir(
                    campaign.media_bundle.output_dir,
                    config.output_base_dir,
                )
            return {
                "status": "cancelled",
                "published": False,
                "reason": "Publishing declined by reviewer.",
                "cleaned_output_dir": cleaned,
            }

    publisher = create_publisher(config, env)
    result = publisher.publish_all(campaign, enabled_channels=target_channels)
    saved_artifacts = await _save_output_artifacts(tool_context, result)
    if saved_artifacts:
        result["artifacts"] = saved_artifacts
    tool_context.state["publish_result"] = result
    return result
