"""TechWriterAgent: deep architectural synthesis using high thinking level."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.genai import types

from social_media_mesh.prompts import (
    build_tech_writer_instruction,
    make_runtime_model_callback,
)
from social_media_mesh.schemas import MasterArticleSchema
from social_media_mesh.settings import load_runtime_config


def create_tech_writer_agent() -> LlmAgent:
    """Create TechWriterAgent (`output_schema=MasterArticleSchema`, NO tools)."""
    cfg = load_runtime_config()
    role = "tech_writer"
    return LlmAgent(
        name="TechWriterAgent",
        description="Synthesizes repository context into a deep technical master article.",
        model=cfg.get_model(role),
        instruction=build_tech_writer_instruction(),
        output_schema=MasterArticleSchema,
        output_key="master_article",
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )
