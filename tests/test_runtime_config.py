"""Unit tests for dynamic hot-reloading of config/runtime_config.yaml."""

from __future__ import annotations

from pathlib import Path

from social_media_mesh.settings import load_runtime_config


def test_runtime_config_hot_reloads_without_restart(tmp_path: Path) -> None:
    cfg_file = tmp_path / "runtime_config.yaml"
    cfg_file.write_text(
        "\n".join(
            [
                "auto_approval: false",
                "publisher_mode: dry_run",
                "content_language: en",
                "default_model: gemini-4-hydrogen",
                "thinking_levels:",
                "  tech_writer: high",
                "  linkedin_editor: low",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    first = load_runtime_config(cfg_file)
    assert first.auto_approval is False
    assert first.publisher_mode == "dry_run"
    assert first.content_language == "en"
    assert first.get_thinking_level("tech_writer") == "high"
    assert first.get_thinking_level("linkedin_editor") == "low"

    # Mutate file on disk in the same running Python process
    cfg_file.write_text(
        "\n".join(
            [
                "auto_approval: true",
                "publisher_mode: postiz",
                "content_language: tr",
                "default_model: gemini-4-hydrogen",
                "char_limits:",
                "  x_tweet_max: 240",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    second = load_runtime_config(cfg_file)
    assert second.auto_approval is True
    assert second.publisher_mode == "postiz"
    assert second.content_language == "tr"
    assert second.char_limits.x_tweet_max == 240


def test_content_strategy_hot_reload_and_story_mode_resolution(tmp_path: Path) -> None:
    cfg_file = tmp_path / "runtime_config.yaml"
    cfg_file.write_text(
        "\n".join(
            [
                "content_strategy:",
                "  default_story_mode: builder_log",
                "  perspective: third_person_analyst",
                "  ig_reel_max_sec: 22",
                "  story_modes:",
                "    hero_story: Custom hero arc",
                "    builder_log: Weekend build diary",
                "    weekend_hack: 48-hour prototype sprint",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    cfg = load_runtime_config(cfg_file)
    assert cfg.content_strategy.default_story_mode == "builder_log"
    assert cfg.content_strategy.perspective == "third_person_analyst"
    assert cfg.content_strategy.ig_reel_max_sec == 22

    # Default resolves to builder_log
    assert cfg.resolve_story_mode(None) == ("builder_log", "Weekend build diary")
    # Alias matching ('hero story' -> 'hero_story')
    assert cfg.resolve_story_mode("hero story") == ("hero_story", "Custom hero arc")
    # Exact custom key in YAML
    assert cfg.resolve_story_mode("weekend-hack") == (
        "weekend_hack",
        "48-hour prototype sprint",
    )
    # Arbitrary prompt-time custom mode falls back gracefully
    custom_key, custom_guidance = cfg.resolve_story_mode("war story debugging")
    assert custom_key == "war_story_debugging"
    assert "war story debugging" in custom_guidance


def test_default_runtime_config_uses_auto_story_mode_and_360k_repo_budget(
    tmp_path: Path,
) -> None:
    empty_cfg = tmp_path / "empty_runtime_config.yaml"
    empty_cfg.write_text("", encoding="utf-8")

    cfg = load_runtime_config(empty_cfg)
    assert cfg.content_strategy.default_story_mode == "auto"
    assert cfg.repo_ingestion.max_repo_chars == 360000

    for candidate in (None, "auto", "otomatik", "automatic"):
        mode_key, guidance = cfg.resolve_story_mode(candidate)
        assert mode_key == "auto"
        assert "story_modes" in guidance
