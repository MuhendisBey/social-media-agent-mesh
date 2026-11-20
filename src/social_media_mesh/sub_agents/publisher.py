"""PublishingHouse agent wrapping the runtime-toggleable HITL gate and PublisherInterface."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.genai import types

from social_media_mesh.prompts import (
    build_publisher_instruction,
    make_runtime_model_callback,
)
from social_media_mesh.settings import load_runtime_config
from social_media_mesh.tools.publisher_engine import publish_campaign


def create_publishing_house_agent() -> LlmAgent:
    """Create PublishingHouse agent (tool ONLY, NO output_schema)."""
    cfg = load_runtime_config()
    role = "publishing_house"
    return LlmAgent(
        name="PublishingHouse",
        description=(
            "Runs Human-in-the-Loop confirmation (when auto_approval=false) and publishes "
            "sequentially (LinkedIn -> X -> Instagram) via the configured PublisherInterface."
        ),
        model=cfg.get_model(role),
        instruction=build_publisher_instruction(),
        tools=[publish_campaign],
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )
