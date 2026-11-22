"""Strict Pydantic v2 data contracts passed through ADK session state."""

from __future__ import annotations

from pydantic import BaseModel, Field


class MasterArticleSchema(BaseModel):
    """Deep technical master article synthesized from repository context."""

    project_name: str = Field(description="Clean project slug/name derived from the repo.")
    title: str = Field(description="Sharp, concrete technical article title.")
    problem_statement: str = Field(
        description="Engineering problem this project solves and why it matters."
    )
    architecture_overview: str = Field(
        description="Detailed walkthrough of system architecture, control flow, and trade-offs."
    )
    tech_stack: list[str] = Field(
        default_factory=list,
        description="Core languages, frameworks, libraries, and protocols used.",
    )
    key_code_highlights: list[str] = Field(
        default_factory=list,
        description="Concrete code mechanisms, invariants, or file-level highlights.",
    )
    mermaid_architecture_diagram: str | None = Field(
        default=None,
        description="Optional clean Mermaid flowchart/sequence diagram illustrating architecture.",
    )
    full_markdown: str = Field(
        description="Complete long-form technical Markdown article with code examples."
    )
    selected_story_mode: str = Field(
        default="hero_story",
        description=(
            "Canonical story mode key chosen for this campaign (e.g., hero_story, "
            "builder_log, lessons_learned, contrarian_hook, deep_dive). When active "
            "story mode is 'auto', pick the single best mode matching the repo and "
            "Author's Brief; otherwise echo the active requested mode key."
        ),
    )
    story_mode_rationale: str | None = Field(
        default=None,
        description="One concise sentence explaining why selected_story_mode fits this repository and brief.",
    )


class LinkedInPostSchema(BaseModel):
    """Structured LinkedIn technical post."""

    hook: str = Field(description="Scroll-stopping first-person engineering opening lines.")
    body: str = Field(description="Concise architectural insight and lessons learned.")
    key_takeaways: list[str] = Field(
        default_factory=list,
        description="3-5 concrete technical takeaways.",
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="Relevant engineering hashtags.",
    )
    full_text: str = Field(
        description="Complete ready-to-publish LinkedIn post combining hook, body, takeaways, and hashtags."
    )


class CodeSnippetSpec(BaseModel):
    """Specification for rendering a syntax-highlighted X code card PNG."""

    tweet_index: int = Field(
        ge=0,
        description="Zero-based index in `XThreadSchema.tweets` that this card attaches to.",
    )
    language: str = Field(description="Programming language identifier (e.g., python, yaml, bash).")
    code: str = Field(description="Clean, self-contained code snippet to render.")
    caption: str = Field(description="Short header caption rendered on the code card frame.")


class XThreadSchema(BaseModel):
    """Structured X (Twitter) technical thread and visual asset specs."""

    tweets: list[str] = Field(
        min_length=1,
        description="Ordered list of tweets; each tweet MUST respect runtime char_limits.x_tweet_max.",
    )
    code_snippets: list[CodeSnippetSpec] = Field(
        default_factory=list,
        description="Code snippets to deterministically render as dark-mode PNG cards.",
    )
    mermaid_diagram: str | None = Field(
        default=None,
        description="Optional Mermaid diagram source to render as a visual asset for the thread.",
    )


class IGSceneSpec(BaseModel):
    """Single scene specification for an Instagram Reel technical explainer."""

    scene_number: int = Field(ge=1, description="Sequential 1-based scene index.")
    duration_sec: int = Field(ge=1, description="Scene duration in seconds.")
    voiceover_line: str = Field(description="Spoken narration line for this scene.")
    on_screen_subtitle: str = Field(description="Punchy on-screen caption text.")
    visual_directive: str = Field(description="Visual framing or motion instruction for the scene.")


class IGReelScriptSchema(BaseModel):
    """Structured Instagram Reels script plus Phase 2 ComfyUI background prompt."""

    caption: str = Field(description="Instagram post caption including call-to-discussion.")
    hashtags: list[str] = Field(
        default_factory=list,
        description="Relevant Instagram hashtags.",
    )
    total_duration_sec: int = Field(ge=1, description="Total Reel runtime in seconds.")
    scenes: list[IGSceneSpec] = Field(
        min_length=1,
        description="Ordered scene-by-scene Reel production script.",
    )
    comfy_background_prompt: str = Field(
        description="Detailed visual background generation prompt for Phase 2 ComfyUI workflow."
    )


class MediaBundleSchema(BaseModel):
    """Output manifest produced deterministically by MediaProductionAgent."""

    output_dir: str = Field(description="Directory containing generated campaign assets.")
    x_code_images: list[str] = Field(
        default_factory=list,
        description="Paths to generated Pygments/Pillow PNG code cards.",
    )
    x_diagram_image: str | None = Field(
        default=None,
        description="Path to rendered architecture PNG, or `.mmd` fallback path if offline.",
    )
    ig_comfy_payload_path: str = Field(
        description="Path to ready-to-send Phase 2 ComfyUI JSON payload."
    )
    artifact_names: list[str] = Field(
        default_factory=list,
        description="Artifact filenames saved to ADK ArtifactService for browser preview.",
    )


class SecurityScanReport(BaseModel):
    """Deterministic security and character-budget scan result."""

    passed: bool = Field(description="True only when zero findings were detected.")
    findings: list[str] = Field(
        default_factory=list,
        description="Human-readable findings scoped by platform/field.",
    )


class CampaignBundle(BaseModel):
    """Unified campaign payload consumed by PublisherInterface implementations."""

    project_name: str
    master_article: MasterArticleSchema | None = None
    linkedin_draft: LinkedInPostSchema
    x_draft: XThreadSchema
    ig_script: IGReelScriptSchema
    media_bundle: MediaBundleSchema
