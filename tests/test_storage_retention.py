"""Unit and integration tests for output/session retention and rejection cleanup."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from google.adk.artifacts.file_artifact_service import FileArtifactService
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from social_media_mesh.schemas import (
    IGReelScriptSchema,
    IGSceneSpec,
    LinkedInPostSchema,
    MediaBundleSchema,
    XThreadSchema,
)
from social_media_mesh.settings import StorageRetentionConfig
from social_media_mesh.tools.publisher_engine import publish_campaign
from social_media_mesh.tools.storage_retention import (
    cleanup_rejected_campaign_dir,
    prune_adk_sessions_and_artifacts,
    prune_output_campaigns,
)


def _make_campaign_dir(base: Path, name: str, *, payload_bytes: int = 32, mtime: float) -> Path:
    target = base / name
    target.mkdir(parents=True, exist_ok=True)
    (target / "artifact.bin").write_bytes(b"x" * payload_bytes)
    os.utime(target, (mtime, mtime))
    return target


def test_prune_output_campaigns_enforces_count_protects_active_and_ignores_other_dirs(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "outputs"
    out_dir.mkdir()

    c1 = _make_campaign_dir(out_dir, "20261101_100000_alpha", mtime=1000.0)
    c2 = _make_campaign_dir(out_dir, "20261102_100000_beta", mtime=2000.0)
    c3 = _make_campaign_dir(out_dir, "20261103_100000_gamma", mtime=3000.0)
    notes_dir = _make_campaign_dir(out_dir, "notes", mtime=500.0)

    # Protect c1 (oldest) while keeping at most 2 campaigns -> c2 should be pruned instead
    cfg = StorageRetentionConfig(max_campaigns=2, max_age_days=0, max_total_mb=0)
    report = prune_output_campaigns(out_dir, cfg, protect_dirs={c1}, now=4000.0)

    assert report.removed_campaigns == ["20261102_100000_beta"]
    assert c1.exists()
    assert not c2.exists()
    assert c3.exists()
    assert notes_dir.exists()


def test_prune_output_campaigns_enforces_age_and_total_mb(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    out_dir.mkdir()

    now = 2_000_000_000.0
    old_dir = _make_campaign_dir(
        out_dir,
        "20261101_000000_expired",
        payload_bytes=128,
        mtime=now - (5 * 86400),
    )
    heavy_old = _make_campaign_dir(
        out_dir,
        "20261119_000000_heavy",
        payload_bytes=700 * 1024,
        mtime=now - 200,
    )
    heavy_new = _make_campaign_dir(
        out_dir,
        "20261120_000000_recent",
        payload_bytes=700 * 1024,
        mtime=now - 50,
    )

    cfg = StorageRetentionConfig(max_campaigns=10, max_age_days=2, max_total_mb=1)
    report = prune_output_campaigns(out_dir, cfg, protect_dirs={heavy_new}, now=now)

    assert not old_dir.exists()
    assert not heavy_old.exists()
    assert heavy_new.exists()
    assert set(report.removed_campaigns) == {
        "20261101_000000_expired",
        "20261119_000000_heavy",
    }
    assert report.freed_bytes >= 700 * 1024


def test_cleanup_rejected_campaign_dir_safety_guards(tmp_path: Path) -> None:
    out_dir = tmp_path / "outputs"
    out_dir.mkdir()
    outside = _make_campaign_dir(tmp_path, "20261120_100000_outside", mtime=100.0)
    non_campaign = _make_campaign_dir(out_dir, "manual_keep", mtime=100.0)
    valid_campaign = _make_campaign_dir(out_dir, "20261120_100000_demo", mtime=100.0)

    assert cleanup_rejected_campaign_dir(outside, out_dir) is False
    assert outside.exists()
    assert cleanup_rejected_campaign_dir(non_campaign, out_dir) is False
    assert non_campaign.exists()

    assert cleanup_rejected_campaign_dir(valid_campaign, out_dir) is True
    assert not valid_campaign.exists()


async def test_prune_adk_sessions_and_artifacts_preserves_active_session(tmp_path: Path) -> None:
    session_service = SqliteSessionService(db_path=str(tmp_path / "sessions.db"))
    artifact_root = tmp_path / "artifacts"
    artifact_service = FileArtifactService(root_dir=str(artifact_root))

    try:
        s1 = await session_service.create_session(app_name="smm", user_id="u1")
        s2 = await session_service.create_session(app_name="smm", user_id="u1")
        s_active = await session_service.create_session(app_name="smm", user_id="u1")

        for sess in (s1, s2, s_active):
            await artifact_service.save_artifact(
                app_name="smm",
                user_id="u1",
                session_id=sess.id,
                filename="preview.png",
                artifact=types.Part.from_bytes(data=b"pngbytes", mime_type="image/png"),
            )

        ctx = SimpleNamespace(
            session_service=session_service,
            artifact_service=artifact_service,
            app_name="smm",
            user_id="u1",
            session=s_active,
        )
        cfg = StorageRetentionConfig(max_adk_sessions=2, adk_session_max_age_days=14)
        report = await prune_adk_sessions_and_artifacts(ctx, cfg)

        assert len(report.removed_sessions) == 1
        assert report.removed_artifacts == 1

        remaining_ids = {
            s.id for s in (await session_service.list_sessions(app_name="smm", user_id="u1")).sessions
        }
        assert len(remaining_ids) == 2
        assert s_active.id in remaining_ids

        removed_id = report.removed_sessions[0]
        removed_dir = artifact_root / "apps" / "smm" / "users" / "u1" / "sessions" / removed_id
        assert not removed_dir.exists()
        assert await artifact_service.list_artifact_keys(
            app_name="smm", user_id="u1", session_id=s_active.id
        ) == ["preview.png"]
    finally:
        await session_service.close()


@dataclass
class _Confirm:
    confirmed: bool


class _ToolCtx:
    def __init__(self, state: dict[str, Any], confirmation: _Confirm) -> None:
        self.state = state
        self.tool_confirmation = confirmation


async def test_publish_campaign_cleanup_on_reject_removes_timestamped_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_dir = tmp_path / "outputs"
    campaign_dir = out_dir / "20261120_120000_demo-repo"
    campaign_dir.mkdir(parents=True)
    comfy_file = campaign_dir / "ig_comfy_payload.json"
    comfy_file.write_text('{"mock": true}', encoding="utf-8")

    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "auto_approval: false",
                "publisher_mode: dry_run",
                f"output_base_dir: {out_dir}",
                "storage:",
                "  cleanup_on_reject: true",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("OUTPUT_BASE_DIR", str(out_dir))

    linkedin = LinkedInPostSchema(
        hook="Hook.",
        body="Body.",
        key_takeaways=["One"],
        hashtags=["#Python"],
        full_text="Hook.\n\nBody.",
    )
    x_draft = XThreadSchema(tweets=["1/ Tweet."])
    ig_script = IGReelScriptSchema(
        caption="Short caption.",
        hashtags=["#Python"],
        total_duration_sec=18,
        scenes=[
            IGSceneSpec(
                scene_number=1,
                duration_sec=18,
                voiceover_line="Quick overview.",
                on_screen_subtitle="Quick overview",
                visual_directive="Terminal view",
            )
        ],
        comfy_background_prompt="Clean dark grid background",
    )
    media_bundle = MediaBundleSchema(
        output_dir=str(campaign_dir),
        x_code_images=[],
        x_diagram_image=None,
        ig_comfy_payload_path=str(comfy_file),
    )

    ctx = _ToolCtx(
        state={
            "project_name": "demo-repo",
            "linkedin_draft": linkedin.model_dump(),
            "x_draft": x_draft.model_dump(),
            "ig_script": ig_script.model_dump(),
            "media_bundle": media_bundle.model_dump(),
        },
        confirmation=_Confirm(confirmed=False),
    )

    result = await publish_campaign(ctx)  # type: ignore[arg-type]
    assert result["status"] == "cancelled"
    assert result["cleaned_output_dir"] is True
    assert not campaign_dir.exists()
