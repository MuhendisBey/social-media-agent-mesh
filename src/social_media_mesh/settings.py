"""Configuration management: environment secrets (.env) and hot-reloaded YAML runtime config."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_RUNTIME_CONFIG_PATH = PROJECT_ROOT / "config" / "runtime_config.yaml"
EXAMPLE_RUNTIME_CONFIG_PATH = PROJECT_ROOT / "config" / "runtime_config.example.yaml"

ThinkingLevelStr = Literal["minimal", "low", "medium", "high"]
PublisherModeStr = Literal["dry_run", "postiz"]
MediaEngineModeStr = Literal["comfy_stub", "comfy_remote"]
MermaidProviderStr = Literal["auto", "mermaid_ink", "kroki"]
PostizPostTypeStr = Literal["draft", "now", "schedule"]
PerspectiveStr = Literal["first_person_builder", "third_person_analyst"]

DEFAULT_STORY_MODES: dict[str, str] = {
    "hero_story": (
        "Hero's journey narrative arc: expectation/goal -> hitting a real code wall -> "
        "'aha!' root-cause discovery -> concrete fix & single transferable engineering lesson. "
        "Focus on ONE vivid story."
    ),
    "builder_log": (
        "Build-in-public candid first-person engineering diary of what you built, "
        "one real surprise/trade-off hit, and what worked."
    ),
    "lessons_learned": (
        "High-bookmark listicle of 3 concrete surprises encountered while building/migrating, "
        "crisp and scannable."
    ),
    "contrarian_hook": (
        "Myth-busting opening challenging a common engineering assumption, "
        "backed by one real code example from the repo."
    ),
    "deep_dive": (
        "High-density senior systems architecture breakdown "
        "(mechanics, control flow, trade-offs, invariants)."
    ),
}


class EnvSettings(BaseSettings):
    """Secrets and deployment overrides loaded from environment / `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    publisher_api_key: str | None = Field(default=None, alias="PUBLISHER_API_KEY")
    publisher_base_url: str | None = Field(default=None, alias="PUBLISHER_BASE_URL")
    runtime_config_path: str = Field(
        default="config/runtime_config.yaml",
        alias="RUNTIME_CONFIG_PATH",
    )
    output_base_dir: str | None = Field(default=None, alias="OUTPUT_BASE_DIR")


class CharLimitsConfig(BaseModel):
    """Platform character budgets enforced during editing and QA."""

    x_tweet_max: int = Field(default=280, ge=1)
    x_thread_max_tweets: int = Field(default=6, ge=1)
    linkedin_post_max: int = Field(default=1600, ge=1)
    ig_caption_max: int = Field(default=600, ge=1)


class ContentStrategyConfig(BaseModel):
    """Social-media-agency narrative defaults, pacing targets, and story modes."""

    default_story_mode: str = Field(default="auto")
    perspective: PerspectiveStr = Field(default="first_person_builder")
    linkedin_target_min_chars: int = Field(default=900, ge=100)
    linkedin_target_max_chars: int = Field(default=1400, ge=200)
    x_thread_min_tweets: int = Field(default=4, ge=1)
    x_thread_max_tweets: int = Field(default=5, ge=1)
    x_tweet_target_max_chars: int = Field(default=230, ge=80)
    ig_reel_min_sec: int = Field(default=18, ge=5)
    ig_reel_max_sec: int = Field(default=24, ge=10)
    ig_reel_max_hard_sec: int = Field(default=30, ge=10)
    ig_reel_target_scenes: int = Field(default=4, ge=1)
    ig_caption_target_max_chars: int = Field(default=450, ge=80)
    include_repo_link: bool = Field(default=True)
    story_modes: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_STORY_MODES))


class RepoIngestionConfig(BaseModel):
    """Bounds for deterministic repository cloning and packing."""

    max_repo_chars: int = Field(default=360000, ge=500)
    max_file_bytes: int = Field(default=262144, ge=1024)
    clone_timeout_sec: int = Field(default=60, ge=5)


class MermaidRendererConfig(BaseModel):
    """Remote Mermaid rendering settings with offline `.mmd` fallback."""

    url: str = Field(default="https://mermaid.ink/img")
    provider: MermaidProviderStr = Field(default="auto")
    timeout_sec: int = Field(default=15, ge=1)
    theme: str = Field(default="dark")
    bg_color: str = Field(default="0f172a")


class PostizConfig(BaseModel):
    """Postiz REST API publishing options."""

    post_type: PostizPostTypeStr = Field(default="draft")
    scheduled_date: str | None = Field(default=None)
    timeout_sec: int = Field(default=30, ge=1)
    integration_ids: dict[str, str] = Field(
        default_factory=lambda: {"linkedin": "", "x": "", "instagram": ""}
    )


class StorageRetentionConfig(BaseModel):
    """Automatic retention limits preventing unbounded growth of outputs and ADK artifacts."""

    max_campaigns: int = Field(default=20, ge=0)
    max_age_days: int = Field(default=14, ge=0)
    max_total_mb: int = Field(default=500, ge=0)
    max_adk_sessions: int = Field(default=20, ge=0)
    adk_session_max_age_days: int = Field(default=14, ge=0)
    cleanup_on_reject: bool = Field(default=True)


class RuntimeConfig(BaseModel):
    """Hot-reloaded runtime flags and model/voice configuration."""

    auto_approval: bool = Field(default=False)
    publisher_mode: PublisherModeStr = Field(default="dry_run")
    media_engine_mode: MediaEngineModeStr = Field(default="comfy_stub")
    content_language: str = Field(default="en", min_length=2)
    brand_voice: str = Field(
        default=(
            "Write as a hands-on principal systems engineer speaking in first person. "
            "Lead with concrete architecture, real failure modes, trade-offs, benchmarks, "
            "and actual code mechanics observed in the repository. Keep prose sharp, "
            "direct, and authentic. Avoid marketing fluff or generic AI hype words."
        )
    )
    banned_hype_words: list[str] = Field(
        default_factory=lambda: [
            "game-changer",
            "delve",
            "unlock",
            "revolutionize",
            "tapestry",
            "synergy",
            "supercharge",
            "seamless",
            "leverage",
        ]
    )
    default_model: str = Field(default="gemini-4-hydrogen")
    models: dict[str, str] = Field(
        default_factory=lambda: {
            "tech_writer": "gemini-4-hydrogen",
            "linkedin_editor": "gemini-4-hydrogen",
            "x_thread_editor": "gemini-4-hydrogen",
            "ig_director": "gemini-4-hydrogen",
            "final_ironer_auditor": "gemini-4-hydrogen",
            "revision_agent": "gemini-4-hydrogen",
            "publishing_house": "gemini-4-hydrogen",
        }
    )
    thinking_levels: dict[str, ThinkingLevelStr] = Field(
        default_factory=lambda: {
            "tech_writer": "high",
            "linkedin_editor": "low",
            "x_thread_editor": "low",
            "ig_director": "low",
            "final_ironer_auditor": "low",
            "revision_agent": "low",
            "publishing_house": "low",
        }
    )
    char_limits: CharLimitsConfig = Field(default_factory=CharLimitsConfig)
    content_strategy: ContentStrategyConfig = Field(default_factory=ContentStrategyConfig)
    repo_ingestion: RepoIngestionConfig = Field(default_factory=RepoIngestionConfig)
    mermaid_renderer: MermaidRendererConfig = Field(default_factory=MermaidRendererConfig)
    custom_sensitive_terms: list[str] = Field(default_factory=list)
    postiz: PostizConfig = Field(default_factory=PostizConfig)
    enabled_channels: list[str] = Field(
        default_factory=lambda: ["linkedin", "x", "instagram"]
    )
    storage: StorageRetentionConfig = Field(default_factory=StorageRetentionConfig)
    output_base_dir: str = Field(default="outputs")

    @field_validator("thinking_levels", mode="before")
    @classmethod
    def _normalize_thinking_levels(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                str(k): str(v).strip().lower()
                for k, v in value.items()
                if v is not None
            }
        return value

    def get_model(self, role: str) -> str:
        """Return configured model ID for an agent role, falling back to default_model."""
        configured = self.models.get(role)
        return configured.strip() if configured and configured.strip() else self.default_model

    def get_thinking_level(self, role: str) -> ThinkingLevelStr:
        """Return configured Gemini thinking_level for an agent role."""
        return self.thinking_levels.get(role, "low")

    def resolve_story_mode(self, requested_mode: str | None = None) -> tuple[str, str]:
        """Resolve a requested or default story mode into `(mode_key, guidance)`."""
        raw = (requested_mode or "").strip() or self.content_strategy.default_story_mode
        normalized = re.sub(r"[\s-]+", "_", raw.lower()).strip("_")

        if normalized in {"auto", "otomatik", "automatic"}:
            return (
                "auto",
                "Autonomously choose the single best narrative mode from the configured "
                "story_modes catalog based on the repository and Author's Brief.",
            )

        modes = self.content_strategy.story_modes
        if normalized in modes:
            return normalized, modes[normalized]

        alias_map = {
            "hero": "hero_story",
            "builder": "builder_log",
            "lesson": "lessons_learned",
            "contrarian": "contrarian_hook",
            "deep": "deep_dive",
        }
        for prefix, canonical in alias_map.items():
            if prefix in normalized and canonical in modes:
                return canonical, modes[canonical]

        return (
            normalized or self.content_strategy.default_story_mode,
            f"Follow this custom narrative mode requested by the author: {raw}",
        )


def get_env_settings() -> EnvSettings:
    """Load environment secrets freshly from process env / `.env`."""
    return EnvSettings()


def sync_genai_api_key(env: EnvSettings | None = None) -> None:
    """Propagate GEMINI_API_KEY loaded from `.env` into `os.environ` when valid."""
    resolved = env or get_env_settings()
    api_key = (resolved.gemini_api_key or "").strip()
    if (
        api_key
        and not api_key.startswith("YOUR_")
        and not os.environ.get("GEMINI_API_KEY")
    ):
        os.environ["GEMINI_API_KEY"] = api_key


def _resolve_config_path(config_path: str | Path | None) -> Path | None:
    if config_path is not None:
        candidate = Path(config_path)
        return candidate if candidate.is_absolute() else (Path.cwd() / candidate)

    env = get_env_settings()
    env_candidate = Path(env.runtime_config_path)
    candidates = [
        env_candidate if env_candidate.is_absolute() else (Path.cwd() / env_candidate),
        env_candidate if env_candidate.is_absolute() else (PROJECT_ROOT / env_candidate),
        DEFAULT_RUNTIME_CONFIG_PATH,
        EXAMPLE_RUNTIME_CONFIG_PATH,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def load_runtime_config(config_path: str | Path | None = None) -> RuntimeConfig:
    """Read and validate runtime YAML configuration fresh from disk on every call.

    Intentionally performs zero in-memory caching so editing `config/runtime_config.yaml`
    takes effect immediately on the next pipeline run or agent turn without restart.
    """
    resolved_path = _resolve_config_path(config_path)
    raw_data: dict[str, Any] = {}

    if resolved_path is not None and resolved_path.is_file():
        text = resolved_path.read_text(encoding="utf-8")
        loaded = yaml.safe_load(text)
        if loaded is not None:
            if not isinstance(loaded, dict):
                raise ValueError(
                    f"Runtime config at {resolved_path} must deserialize to a mapping."
                )
            raw_data = loaded
    elif config_path is not None:
        raise FileNotFoundError(f"Runtime config file not found: {config_path}")

    config = RuntimeConfig.model_validate(raw_data)

    env = get_env_settings()
    if env.output_base_dir and env.output_base_dir.strip():
        config.output_base_dir = env.output_base_dir.strip()

    return config
