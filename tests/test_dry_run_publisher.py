"""Unit tests for DryRunPublisher, sequential order, and HITL confirmation gate."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from google.adk.sessions.state import State

from social_media_mesh.schemas import (
    CampaignBundle,
    CodeSnippetSpec,
    IGReelScriptSchema,
    IGSceneSpec,
    LinkedInPostSchema,
    MasterArticleSchema,
    MediaBundleSchema,
    XThreadSchema,
)
import httpx
from social_media_mesh.tools.media_engine import ComfyStubEngine
from social_media_mesh.tools.publisher_engine import (
    DryRunPublisher,
    PostizPublisher,
    publish_campaign,
    sanitize_social_autolinks,
)
from social_media_mesh.tools.x_asset_renderer import render_code_card_png


@dataclass
class _DummyConfirmation:
    confirmed: bool
    payload: Any = None


class _DummyToolContext:
    def __init__(self, state: Any, confirmation: _DummyConfirmation | None = None) -> None:
        self.state = state
        self.tool_confirmation = confirmation
        self.actions = SimpleNamespace(escalate=False)
        self.confirmation_calls: list[dict[str, Any]] = []
        self.saved_artifacts: list[tuple[str, str | None]] = []

    def request_confirmation(self, *, hint: str | None = None, payload: Any | None = None) -> None:
        self.confirmation_calls.append({"hint": hint, "payload": payload})

    async def save_artifact(
        self,
        filename: str,
        artifact: Any,
        custom_metadata: dict[str, Any] | None = None,
    ) -> int:
        del custom_metadata
        mime = getattr(getattr(artifact, "inline_data", None), "mime_type", None)
        self.saved_artifacts.append((filename, mime))
        return len(self.saved_artifacts) - 1


def _make_sample_campaign(asset_dir: Path) -> CampaignBundle:
    code_img = render_code_card_png(
        CodeSnippetSpec(
            tweet_index=0,
            language="python",
            code="def run_pipeline() -> str:\n    return 'ok'",
            caption="pipeline.py",
        ),
        asset_dir / "x_code_1_tweet_0.png",
    )
    ig_script = IGReelScriptSchema(
        caption="How we eliminated Chromium from our social pipeline.",
        hashtags=["#Python", "#Architecture"],
        total_duration_sec=25,
        scenes=[
            IGSceneSpec(
                scene_number=1,
                duration_sec=10,
                voiceover_line="Start with a deterministic BaseAgent.",
                on_screen_subtitle="Deterministic BaseAgent",
                visual_directive="Show architecture diagram slide",
            )
        ],
        comfy_background_prompt="Clean dark server rack blueprint, minimal depth of field",
    )
    comfy_path = ComfyStubEngine().generate_reel_assets(ig_script, asset_dir, "demo-repo")

    return CampaignBundle(
        project_name="demo-repo",
        master_article=MasterArticleSchema(
            project_name="demo-repo",
            title="Zero-Chromium Content Mesh",
            problem_statement="Headless browsers consume too much RAM.",
            architecture_overview="Sequential ADK pipeline with deterministic BaseAgents.",
            tech_stack=["Python 3.12", "google-adk", "Pillow"],
            key_code_highlights=["BaseAgent deterministic ingestion"],
            mermaid_architecture_diagram="flowchart LR\n  A-->B",
            full_markdown="# Zero-Chromium Content Mesh\n\nDeep architectural dive.",
        ),
        linkedin_draft=LinkedInPostSchema(
            hook="We kept our container under 150 MB.",
            body="Swapping browser screenshots for Pygments+Pillow saved 400 MB.",
            key_takeaways=["Use BaseAgent for deterministic work"],
            hashtags=["#Python", "#ADK"],
            full_text="We kept our container under 150 MB.\n\nSwapping browser screenshots saved 400 MB.",
        ),
        x_draft=XThreadSchema(
            tweets=["1/ Building a <150 MB multi-agent pipeline with Google ADK."],
            code_snippets=[
                CodeSnippetSpec(
                    tweet_index=0,
                    language="python",
                    code="def run_pipeline() -> str:\n    return 'ok'",
                    caption="pipeline.py",
                )
            ],
            mermaid_diagram="flowchart LR\n  A-->B",
        ),
        ig_script=ig_script,
        media_bundle=MediaBundleSchema(
            output_dir=str(asset_dir),
            x_code_images=[str(code_img)],
            x_diagram_image=None,
            ig_comfy_payload_path=str(comfy_path),
        ),
    )


def test_dry_run_publisher_writes_preview_and_manifest(tmp_path: Path) -> None:
    campaign_dir = tmp_path / "20261119_demo-repo"
    campaign = _make_sample_campaign(campaign_dir)
    publisher = DryRunPublisher(output_base_dir=tmp_path)

    result = publisher.publish_all(campaign)

    assert result["mode"] == "dry_run"
    assert result["sequence"] == ["linkedin", "x", "instagram"]
    assert result["results"]["linkedin"]["status"] == "dry_run_staged"
    assert result["results"]["x"]["status"] == "dry_run_staged"
    assert result["results"]["instagram"]["status"] == "dry_run_staged"

    preview_file = Path(result["preview_path"])
    manifest_file = Path(result["manifest_path"])
    assert preview_file.is_file()
    assert manifest_file.is_file()

    preview_text = preview_file.read_text(encoding="utf-8")
    assert "Zero-Chromium Content Mesh" in preview_text
    assert "We kept our container under 150 MB." in preview_text
    assert "x_code_1_tweet_0.png" in preview_text
    assert "ig_comfy_payload.json" in preview_text

    manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert manifest_data["sequence"] == ["linkedin", "x", "instagram"]

    # Test selective channel publishing
    res_selective = publisher.publish_all(campaign, enabled_channels=["linkedin"])
    assert res_selective["sequence"] == ["linkedin"]
    assert res_selective["results"]["linkedin"]["status"] == "dry_run_staged"
    assert res_selective["results"]["x"]["status"] == "skipped"
    assert res_selective["results"]["instagram"]["status"] == "skipped"


async def test_publish_campaign_hitl_gate_and_auto_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign_dir = tmp_path / "assets"
    campaign = _make_sample_campaign(campaign_dir)

    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text(
        f"auto_approval: false\npublisher_mode: dry_run\noutput_base_dir: {tmp_path}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("OUTPUT_BASE_DIR", str(tmp_path))

    base_state = {
        "project_name": campaign.project_name,
        "master_article": campaign.master_article.model_dump() if campaign.master_article else None,
        "linkedin_draft": campaign.linkedin_draft.model_dump(),
        "x_draft": campaign.x_draft.model_dump(),
        "ig_script": campaign.ig_script.model_dump(),
        "media_bundle": campaign.media_bundle.model_dump(),
    }

    # 1. auto_approval=False and no confirmation yet -> requests confirmation
    ctx_pending = _DummyToolContext(dict(base_state), confirmation=None)
    res_pending = await publish_campaign(ctx_pending)  # type: ignore[arg-type]
    assert res_pending["status"] == "pending_confirmation"
    assert len(ctx_pending.confirmation_calls) == 1

    # 2. User declines confirmation -> cancelled
    ctx_declined = _DummyToolContext(dict(base_state), confirmation=_DummyConfirmation(confirmed=False))
    res_declined = await publish_campaign(ctx_declined)  # type: ignore[arg-type]
    assert res_declined["status"] == "cancelled"
    assert res_declined["published"] is False

    # 3. User approves confirmation -> publishes sequentially and saves ADK UI artifacts
    ctx_approved = _DummyToolContext(dict(base_state), confirmation=_DummyConfirmation(confirmed=True))
    res_approved = await publish_campaign(ctx_approved)  # type: ignore[arg-type]
    assert res_approved["status"] == "published"
    assert res_approved["sequence"] == ["linkedin", "x", "instagram"]
    assert res_approved["artifacts"] == ["campaign_preview.md", "campaign_manifest.json"]
    assert ctx_approved.saved_artifacts == [
        ("campaign_preview.md", "text/markdown"),
        ("campaign_manifest.json", "application/json"),
    ]

    # 4. Hot-reload auto_approval=True -> publishes directly without confirmation
    cfg_path.write_text(
        f"auto_approval: true\npublisher_mode: dry_run\noutput_base_dir: {tmp_path}\n",
        encoding="utf-8",
    )
    ctx_auto = _DummyToolContext(dict(base_state), confirmation=None)
    res_auto = await publish_campaign(ctx_auto)  # type: ignore[arg-type]
    assert res_auto["status"] == "published"
    assert len(ctx_auto.confirmation_calls) == 0


async def test_publish_campaign_works_with_real_adk_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test: real ADK State lacks `.keys()` and must be read via `.to_dict()`."""
    campaign_dir = tmp_path / "assets"
    campaign = _make_sample_campaign(campaign_dir)

    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text(
        f"auto_approval: false\npublisher_mode: dry_run\noutput_base_dir: {tmp_path}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("OUTPUT_BASE_DIR", str(tmp_path))

    base_state = {
        "security_scan_report": {"passed": True, "findings": []},
        "project_name": campaign.project_name,
        "master_article": campaign.master_article.model_dump() if campaign.master_article else None,
        "linkedin_draft": campaign.linkedin_draft.model_dump(),
        "x_draft": campaign.x_draft.model_dump(),
        "ig_script": campaign.ig_script.model_dump(),
        "media_bundle": campaign.media_bundle.model_dump(),
    }

    adk_state_pending = State(value=dict(base_state), delta={})
    ctx_pending = _DummyToolContext(adk_state_pending, confirmation=None)
    res_pending = await publish_campaign(ctx_pending)  # type: ignore[arg-type]
    assert res_pending["status"] == "pending_confirmation"
    assert len(ctx_pending.confirmation_calls) == 1

    adk_state_approved = State(value=dict(base_state), delta={})
    ctx_approved = _DummyToolContext(
        adk_state_approved, confirmation=_DummyConfirmation(confirmed=True)
    )
    res_approved = await publish_campaign(ctx_approved)  # type: ignore[arg-type]
    assert res_approved["status"] == "published"
    assert Path(res_approved["preview_path"]).is_file()
    assert Path(res_approved["manifest_path"]).is_file()
    assert adk_state_approved["publish_result"]["status"] == "published"
    assert adk_state_approved["publish_result"]["artifacts"] == [
        "campaign_preview.md",
        "campaign_manifest.json",
    ]


def test_postiz_publisher_receipt_and_scheduled_date(tmp_path: Path) -> None:
    campaign = _make_sample_campaign(tmp_path)
    mock_requests: list[dict[str, Any]] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/upload"):
            return httpx.Response(200, json={"id": "media-1", "path": "https://cdn.test/media-1.png"})
        if url.endswith("/posts"):
            data = json.loads(request.content)
            mock_requests.append(data)
            return httpx.Response(201, json=[{"id": "post-xyz-123", "state": "DRAFT"}])
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    scheduled_ts = "2026-11-25T10:00:00.000Z"
    publisher = PostizPublisher(
        base_url="https://postiz.test/api/public/v1",
        api_key="mock_test_key",
        post_type="schedule",
        scheduled_date=scheduled_ts,
        integration_ids={"linkedin": "int-li-1", "x": "int-x-1"},
        client=client,
    )

    res = publisher.publish_all(campaign, enabled_channels=["linkedin"])
    assert res["status"] == "published"
    assert res["mode"] == "postiz"
    assert "timestamp_utc" in res
    assert res["sequence"] == ["linkedin"]

    li = res["results"]["linkedin"]
    assert li["status"] == "submitted"
    assert li["post_type"] == "schedule"
    assert li["publish_date"] == scheduled_ts
    assert li["post_id"] == "post-xyz-123"
    assert li["integration_id"] == "int-li-1"
    assert len(mock_requests) == 1
    assert mock_requests[0]["type"] == "schedule"
    assert mock_requests[0]["date"] == scheduled_ts


def test_postiz_publisher_skips_mmd_and_attaches_png_code_cards(tmp_path: Path) -> None:
    campaign = _make_sample_campaign(tmp_path)
    # Simulate a run where Mermaid failed and saved an .mmd fallback
    mmd_fallback = tmp_path / "x_architecture.mmd"
    mmd_fallback.write_text("flowchart LR\n  A-->B\n", encoding="utf-8")
    campaign.media_bundle.x_diagram_image = str(mmd_fallback)

    mock_requests: list[dict[str, Any]] = []
    uploaded_files: list[str] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/upload"):
            uploaded_files.append("upload_called")
            return httpx.Response(200, json={"id": "media-code-card", "path": "https://cdn.test/card.png"})
        if url.endswith("/posts"):
            data = json.loads(request.content)
            mock_requests.append(data)
            return httpx.Response(201, json=[{"id": "post-li-999", "state": "DRAFT"}])
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    publisher = PostizPublisher(
        base_url="https://postiz.test/api/public/v1",
        api_key="mock_test_key",
        post_type="draft",
        integration_ids={"linkedin": "int-li-1"},
        client=client,
    )

    res = publisher.publish_all(campaign, enabled_channels=["linkedin"])
    li = res["results"]["linkedin"]

    assert li["status"] == "submitted"
    assert li["attached_image"] == campaign.media_bundle.x_code_images[0]
    assert len(li["attached_images"]) == 1
    assert len(uploaded_files) == 1
    posted_images = mock_requests[0]["posts"][0]["value"][0]["image"]
    assert len(posted_images) == 1
    assert posted_images[0]["id"] == "media-code-card"


def test_sanitize_social_autolinks_protects_code_and_preserves_urls_and_backticks() -> None:
    zwsp = "\u200B"

    # Method name inside backticks gets ZWSP after dot while backticks are preserved
    method_sample = "The root cause: `AbstractGatewayFilterFactory.name()` derives filter identity"
    assert (
        sanitize_social_autolinks(method_sample)
        == f"The root cause: `AbstractGatewayFilterFactory.{zwsp}name()` derives filter identity"
    )

    # Filenames, registry hosts, and chained dotted identifiers
    assert (
        sanitize_social_autolinks(
            "Files: thermal_engine.py, README.md, deploy.sh, main.rs, ghcr.io/org/app:v1.1.0, a.io.py"
        )
        == (
            f"Files: thermal_engine.{zwsp}py, README.{zwsp}md, deploy.{zwsp}sh, "
            f"main.{zwsp}rs, ghcr.{zwsp}io/org/app:v1.1.0, a.{zwsp}io.{zwsp}py"
        )
    )

    # Explicit HTTP(S) URLs stay completely free of ZWSP
    url_sample = (
        "Repo: https://github.com/MuhendisBey/homelab-agent-mesh "
        "Code: https://github.com/MuhendisBey/repo/blob/main/src/app.py "
        "Legacy: http://example.com/a.py"
    )
    sanitized_urls = sanitize_social_autolinks(url_sample)
    assert zwsp not in sanitized_urls
    assert sanitized_urls == url_sample

    # Non-domain dots stay completely untouched
    untouched = "Numbers 0.85 and 3.12, version v1.1.0, IP 192.0.2.10, range start..end..., e.g., i.e., .env, .gitignore. It works. Next line."
    assert sanitize_social_autolinks(untouched) == untouched

    # Idempotency: running twice produces identical text
    combined = (
        f"{method_sample} in thermal_engine.py — v1.1.0 (0.85) e.g. "
        "https://github.com/MuhendisBey/homelab-agent-mesh"
    )
    once = sanitize_social_autolinks(combined)
    twice = sanitize_social_autolinks(once)
    assert twice == once


def test_postiz_publisher_sanitizes_linkedin_and_x_autolinks_without_stripping_backticks(
    tmp_path: Path,
) -> None:
    zwsp = "\u200B"
    campaign = _make_sample_campaign(tmp_path)
    li_url = "https://github.com/MuhendisBey/springcloudgateway-filtering-zuulproxy-example"
    x_url = "https://github.com/MuhendisBey/repo"

    campaign.linkedin_draft.full_text = (
        "The root cause: `AbstractGatewayFilterFactory.name()` in `thermal_engine.py`\n\n"
        f"💻 GitHub Repo: {li_url}"
    )
    campaign.x_draft.tweets = [
        f"1/ Watch out for `AbstractGatewayFilterFactory.name()` and `README.md` — Repo: {x_url}"
    ]

    mock_requests: list[dict[str, Any]] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/upload"):
            return httpx.Response(200, json={"id": "media-1", "path": "https://cdn.test/card.png"})
        if url.endswith("/posts"):
            data = json.loads(request.content)
            mock_requests.append(data)
            return httpx.Response(201, json=[{"id": f"post-{len(mock_requests)}", "state": "DRAFT"}])
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(mock_handler))
    publisher = PostizPublisher(
        base_url="https://postiz.test/api/public/v1",
        api_key="mock_test_key",
        post_type="draft",
        integration_ids={"linkedin": "int-li-1", "x": "int-x-1"},
        client=client,
    )

    publisher.publish_all(campaign, enabled_channels=["linkedin", "x"])
    assert len(mock_requests) == 2

    li_content = mock_requests[0]["posts"][0]["value"][0]["content"]
    assert f"`AbstractGatewayFilterFactory.{zwsp}name()`" in li_content
    assert f"`thermal_engine.{zwsp}py`" in li_content
    assert li_url in li_content
    assert zwsp not in li_content.split(li_url, maxsplit=1)[1]

    x_content = mock_requests[1]["posts"][0]["value"][0]["content"]
    assert f"`AbstractGatewayFilterFactory.{zwsp}name()`" in x_content
    assert f"`README.{zwsp}md`" in x_content
    assert x_url in x_content

    # DryRunPublisher leaves campaign_preview.md clean without ZWSP
    dry_result = DryRunPublisher(output_base_dir=tmp_path / "dry").publish_all(campaign)
    preview_text = Path(dry_result["preview_path"]).read_text(encoding="utf-8")
    assert zwsp not in preview_text
    assert "`AbstractGatewayFilterFactory.name()`" in preview_text



