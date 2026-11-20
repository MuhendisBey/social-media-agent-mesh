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
