"""Deterministic self-pruning retention for outputs and persistent ADK storage."""

from __future__ import annotations

import logging
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from social_media_mesh.settings import StorageRetentionConfig

logger = logging.getLogger(__name__)

CAMPAIGN_DIR_RE = re.compile(r"^\d{8}_\d{6}_.+")


class PruneReport(BaseModel):
    """Summary of removed campaign directories, expired ADK sessions, and artifacts."""

    removed_campaigns: list[str] = Field(default_factory=list)
    removed_sessions: list[str] = Field(default_factory=list)
    removed_artifacts: int = 0
    freed_bytes: int = 0


@dataclass
class _CampaignEntry:
    path: Path
    mtime: float
    size_bytes: int


def _dir_size_bytes(directory: Path) -> int:
    total = 0
    for item in directory.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def prune_output_campaigns(
    output_base_dir: str | Path,
    config: StorageRetentionConfig,
    *,
    protect_dirs: set[Path] | None = None,
    now: float | None = None,
) -> PruneReport:
    """Prune expired/excess timestamped campaign directories under `output_base_dir`."""
    report = PruneReport()
    base = Path(output_base_dir)
    if not base.is_dir():
        return report

    protected = {p.resolve() for p in (protect_dirs or set())}
    current_time = now if now is not None else time.time()

    entries: list[_CampaignEntry] = []
    for child in base.iterdir():
        if not child.is_dir() or child.is_symlink() or not CAMPAIGN_DIR_RE.match(child.name):
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            continue
        entries.append(
            _CampaignEntry(
                path=child.resolve(),
                mtime=mtime,
                size_bytes=_dir_size_bytes(child),
            )
        )

    entries.sort(key=lambda e: (e.mtime, e.path.name))
    remaining: list[_CampaignEntry] = []

    def _delete_entry(entry: _CampaignEntry) -> None:
        shutil.rmtree(entry.path, ignore_errors=True)
        report.removed_campaigns.append(entry.path.name)
        report.freed_bytes += entry.size_bytes

    # 1. Age limit
    max_age_sec = config.max_age_days * 86400 if config.max_age_days > 0 else 0
    for entry in entries:
        if (
            max_age_sec > 0
            and entry.path not in protected
            and (current_time - entry.mtime) > max_age_sec
        ):
            _delete_entry(entry)
        else:
            remaining.append(entry)

    # 2. Count limit
    if config.max_campaigns > 0 and len(remaining) > config.max_campaigns:
        kept: list[_CampaignEntry] = []
        excess = len(remaining) - config.max_campaigns
        for entry in remaining:
            if excess > 0 and entry.path not in protected:
                _delete_entry(entry)
                excess -= 1
            else:
                kept.append(entry)
        remaining = kept

    # 3. Total size limit (MB)
    max_total_bytes = config.max_total_mb * 1024 * 1024 if config.max_total_mb > 0 else 0
    if max_total_bytes > 0:
        total_bytes = sum(e.size_bytes for e in remaining)
        kept_after_size: list[_CampaignEntry] = []
        for entry in remaining:
            if total_bytes > max_total_bytes and entry.path not in protected:
                _delete_entry(entry)
                total_bytes -= entry.size_bytes
            else:
                kept_after_size.append(entry)

    return report


def cleanup_rejected_campaign_dir(
    campaign_dir: str | Path | None,
    output_base_dir: str | Path,
) -> bool:
    """Safely delete a timestamped campaign directory after HITL rejection."""
    if not campaign_dir:
        return False
    try:
        resolved_base = Path(output_base_dir).resolve()
        resolved_dir = Path(campaign_dir).resolve()
    except OSError:
        return False

    if (
        not resolved_dir.is_dir()
        or resolved_dir.parent != resolved_base
        or not CAMPAIGN_DIR_RE.match(resolved_dir.name)
    ):
        return False

    shutil.rmtree(resolved_dir, ignore_errors=True)
    return not resolved_dir.exists()


async def prune_adk_sessions_and_artifacts(
    ctx: Any,
    config: StorageRetentionConfig,
    *,
    now: float | None = None,
) -> PruneReport:
    """Prune expired/excess ADK sessions and their FileArtifactService files."""
    report = PruneReport()
    session_service = getattr(ctx, "session_service", None)
    session = getattr(ctx, "session", None)
    if session_service is None or session is None:
        return report

    app_name = getattr(ctx, "app_name", None)
    user_id = getattr(ctx, "user_id", None)
    current_session_id = getattr(session, "id", None)
    if not app_name or not user_id:
        return report

    current_time = now if now is not None else time.time()

    try:
        listed = await session_service.list_sessions(app_name=app_name, user_id=user_id)
    except Exception as exc:
        logger.warning("Skipping ADK session retention check (list failed): %s", exc)
        return report

    other_sessions = [
        s for s in getattr(listed, "sessions", []) if getattr(s, "id", None) != current_session_id
    ]
    other_sessions.sort(key=lambda s: float(getattr(s, "last_update_time", 0.0) or 0.0))

    max_age_sec = (
        config.adk_session_max_age_days * 86400 if config.adk_session_max_age_days > 0 else 0
    )
    to_prune: list[Any] = []
    remaining_other: list[Any] = []

    for sess in other_sessions:
        updated_at = float(getattr(sess, "last_update_time", 0.0) or 0.0)
        if max_age_sec > 0 and (current_time - updated_at) > max_age_sec:
            to_prune.append(sess)
        else:
            remaining_other.append(sess)

    if config.max_adk_sessions > 0:
        max_other = max(0, config.max_adk_sessions - 1)
        if len(remaining_other) > max_other:
            excess = len(remaining_other) - max_other
            to_prune.extend(remaining_other[:excess])

    artifact_service = getattr(ctx, "artifact_service", None)
    artifact_root = getattr(artifact_service, "root_dir", None) if artifact_service is not None else None

    for sess in to_prune:
        sess_id = getattr(sess, "id", None)
        if not sess_id:
            continue

        if artifact_service is not None:
            try:
                keys = await artifact_service.list_artifact_keys(
                    app_name=app_name, user_id=user_id, session_id=sess_id
                )
                for key in keys:
                    await artifact_service.delete_artifact(
                        app_name=app_name,
                        user_id=user_id,
                        session_id=sess_id,
                        filename=key,
                    )
                    report.removed_artifacts += 1
            except Exception as exc:
                logger.warning("Failed deleting artifacts for session '%s': %s", sess_id, exc)

            if artifact_root:
                sess_artifact_dir = (
                    Path(artifact_root)
                    / "apps"
                    / str(app_name)
                    / "users"
                    / str(user_id)
                    / "sessions"
                    / str(sess_id)
                )
                if sess_artifact_dir.is_dir():
                    shutil.rmtree(sess_artifact_dir, ignore_errors=True)

        try:
            await session_service.delete_session(
                app_name=app_name, user_id=user_id, session_id=sess_id
            )
            report.removed_sessions.append(str(sess_id))
        except Exception as exc:
            logger.warning("Failed deleting expired ADK session '%s': %s", sess_id, exc)

    return report
