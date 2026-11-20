"""Parallel content adaptation editors for LinkedIn, X, and Instagram Reels."""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent
from google.genai import types

from social_media_mesh.prompts import (
    build_ig_director_instruction,
    build_linkedin_instruction,
    build_x_thread_instruction,
    make_runtime_model_callback,
)
from social_media_mesh.schemas import (
    IGReelScriptSchema,
    LinkedInPostSchema,
    XThreadSchema,
)
from social_media_mesh.settings import load_runtime_config


def create_linkedin_editor() -> LlmAgent:
    """Create LinkedInEditor (`output_schema=LinkedInPostSchema`, NO tools)."""
    cfg = load_runtime_config()
    role = "linkedin_editor"
    return LlmAgent(
        name="LinkedInEditor",
        description="Adapts the master article into a high-signal LinkedIn post.",
        model=cfg.get_model(role),
        instruction=build_linkedin_instruction(),
        output_schema=LinkedInPostSchema,
        output_key="linkedin_draft",
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )


def create_x_thread_editor() -> LlmAgent:
    """Create XThreadEditor (`output_schema=XThreadSchema`, NO tools)."""
    cfg = load_runtime_config()
    role = "x_thread_editor"
    return LlmAgent(
        name="XThreadEditor",
        description="Adapts the master article into an X thread with code card & Mermaid specs.",
        model=cfg.get_model(role),
        instruction=build_x_thread_instruction(),
        output_schema=XThreadSchema,
        output_key="x_draft",
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )


def create_ig_director() -> LlmAgent:
    """Create IGDirector (`output_schema=IGReelScriptSchema`, NO tools)."""
    cfg = load_runtime_config()
    role = "ig_director"
    return LlmAgent(
        name="IGDirector",
        description="Adapts the master article into a vertical Instagram Reel script and Comfy prompt.",
        model=cfg.get_model(role),
        instruction=build_ig_director_instruction(),
        output_schema=IGReelScriptSchema,
        output_key="ig_script",
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=cfg.get_thinking_level(role)
            )
        ),
        before_model_callback=make_runtime_model_callback(role),
    )


def create_content_adaptation_stage() -> ParallelAgent:
    """Create ParallelAgent executing LinkedInEditor, XThreadEditor, and IGDirector concurrently."""
    return ParallelAgent(
        name="ContentAdaptationStage",
        description="Generates LinkedIn, X, and Instagram Reel drafts in parallel.",
        sub_agents=[
            create_linkedin_editor(),
            create_x_thread_editor(),
            create_ig_director(),
        ],
    )
