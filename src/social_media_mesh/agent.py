"""Root ADK entrypoint exposing `root_agent` for `adk web` and `adk run`."""

from __future__ import annotations

from google.adk.agents import SequentialAgent

from social_media_mesh.settings import get_env_settings, sync_genai_api_key
from social_media_mesh.sub_agents.editors import create_content_adaptation_stage
from social_media_mesh.sub_agents.media_agent import MediaProductionAgent
from social_media_mesh.sub_agents.publisher import create_publishing_house_agent
from social_media_mesh.sub_agents.qa_loop import create_qa_refinement_loop
from social_media_mesh.sub_agents.repo_ingestor_agent import RepoIngestorAgent
from social_media_mesh.sub_agents.writer import create_tech_writer_agent

# Populate GEMINI_API_KEY from `.env` if not already exported in the environment.
sync_genai_api_key(get_env_settings())


def create_root_agent() -> SequentialAgent:
    """Build the 6-stage SocialMediaPipeline SequentialAgent."""
    return SequentialAgent(
        name="SocialMediaPipeline",
        description=(
            "Autonomous repository-to-campaign pipeline: deterministic repo ingestion, "
            "deep technical synthesis, parallel platform adaptation, lightweight visual asset "
            "rendering, security/QA refinement loop, and HITL-gated sequential publishing."
        ),
        sub_agents=[
            RepoIngestorAgent(),
            create_tech_writer_agent(),
            create_content_adaptation_stage(),
            MediaProductionAgent(),
            create_qa_refinement_loop(max_iterations=3),
            create_publishing_house_agent(),
        ],
    )


root_agent = create_root_agent()
