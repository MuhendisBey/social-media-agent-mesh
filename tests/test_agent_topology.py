"""Topology, ADK invariant, and deterministic BaseAgent runner tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from google.adk.agents import BaseAgent, LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.models import LlmRequest
from google.adk.runners import InMemoryRunner
from google.genai import types

from social_media_mesh.agent import root_agent
from social_media_mesh.prompts import (
    build_auditor_instruction,
    build_ig_director_instruction,
    build_linkedin_instruction,
    build_publisher_instruction,
    build_revision_instruction,
    build_tech_writer_instruction,
    build_x_thread_instruction,
    make_runtime_model_callback,
)
from social_media_mesh.sub_agents.media_agent import MediaProductionAgent
from social_media_mesh.sub_agents.qa_loop import DeterministicSecurityAgent
from social_media_mesh.sub_agents.repo_ingestor_agent import RepoIngestorAgent


def _walk_agents(agent: BaseAgent) -> list[BaseAgent]:
    found = [agent]
    for sub in getattr(agent, "sub_agents", []) or []:
        found.extend(_walk_agents(sub))
    return found


def test_root_agent_topology_order_and_types() -> None:
    assert isinstance(root_agent, SequentialAgent)
    assert root_agent.name == "SocialMediaPipeline"

    stage_names = [a.name for a in root_agent.sub_agents]
    assert stage_names == [
        "RepoIngestorAgent",
        "TechWriterAgent",
        "ContentAdaptationStage",
        "MediaProductionAgent",
        "QARefinementLoop",
        "PublishingHouse",
    ]

    assert isinstance(root_agent.sub_agents[0], RepoIngestorAgent)
    assert isinstance(root_agent.sub_agents[1], LlmAgent)
    assert isinstance(root_agent.sub_agents[2], ParallelAgent)
    assert isinstance(root_agent.sub_agents[3], MediaProductionAgent)
    assert isinstance(root_agent.sub_agents[4], LoopAgent)
    assert root_agent.sub_agents[4].max_iterations == 3
    assert isinstance(root_agent.sub_agents[5], LlmAgent)

    qa_sub_names = [a.name for a in root_agent.sub_agents[4].sub_agents]
    assert qa_sub_names == [
        "DeterministicSecurityAgent",
        "FinalIronerAuditor",
        "RevisionAgent",
    ]
    assert isinstance(root_agent.sub_agents[4].sub_agents[0], DeterministicSecurityAgent)


def test_no_llm_agent_combines_output_schema_and_tools() -> None:
    all_agents = _walk_agents(root_agent)
    llm_agents = [a for a in all_agents if isinstance(a, LlmAgent)]
    assert len(llm_agents) == 7

    for agent in llm_agents:
        has_schema = agent.output_schema is not None
        has_tools = bool(agent.tools)
        assert not (has_schema and has_tools), (
            f"ADK invariant violated on {agent.name}: cannot combine output_schema and tools."
        )


async def test_deterministic_base_agents_run_via_adk_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "mini-proj"
    repo.mkdir()
    (repo / "README.md").write_text("# Mini Proj\nThin Python service.", encoding="utf-8")
    (repo / "app.py").write_text("def ping() -> str:\n    return 'pong'\n", encoding="utf-8")

    out_dir = tmp_path / "outputs"
    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "auto_approval: false",
                "publisher_mode: dry_run",
                "content_language: tr",
                f"output_base_dir: {out_dir}",
                "mermaid_renderer:",
                "  url: http://127.0.0.1:9/unreachable",
                "  timeout_sec: 1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("OUTPUT_BASE_DIR", str(out_dir))

    # 1. Run RepoIngestorAgent via ADK InMemoryRunner
    ingestor_runner = InMemoryRunner(agent=RepoIngestorAgent(), app_name="test_app")
    session = await ingestor_runner.session_service.create_session(
        app_name="test_app", user_id="u1"
    )
    events = [
        ev
        async for ev in ingestor_runner.run_async(
            user_id="u1",
            session_id=session.id,
            new_message=types.Content(
                role="user",
                parts=[
                    types.Part(
                        text=f"{repo} | story mode: hero story | focus: zero chromium overhead"
                    )
                ],
            ),
        )
    ]
    assert events
    updated_session = await ingestor_runner.session_service.get_session(
        app_name="test_app", user_id="u1", session_id=session.id
    )
    assert updated_session is not None
    assert updated_session.state["project_name"] == "mini-proj"
    assert updated_session.state["story_mode"] == "hero_story"
    assert "focus: zero chromium overhead" in updated_session.state["user_brief"]
    assert "def ping()" in updated_session.state["repo_context"]

    # 2. Seed drafts & run MediaProductionAgent + DeterministicSecurityAgent via Runner
    stage_pipeline = SequentialAgent(
        name="DeterministicStages",
        sub_agents=[MediaProductionAgent(), DeterministicSecurityAgent()],
    )
    media_runner = InMemoryRunner(agent=stage_pipeline, app_name="test_media")
    media_session = await media_runner.session_service.create_session(
        app_name="test_media",
        user_id="u1",
        state={
            "project_name": "mini-proj",
            "story_mode": "hero_story",
            "user_brief": "focus: zero chromium overhead",
            "linkedin_draft": {
                "hook": "Mini Proj mimarisi.",
                "body": "Hafif container ile 150 MB altinda calisiyor.",
                "key_takeaways": ["Sifir tarayici bagimliligi"],
                "hashtags": ["#Python"],
                "full_text": "Mini Proj mimarisi.\n\nHafif container ile 150 MB altinda calisiyor.",
            },
            "x_draft": {
                "tweets": ["1/ Mini Proj mimarisi."],
                "code_snippets": [
                    {
                        "tweet_index": 0,
                        "language": "python",
                        "code": "def ping() -> str:\n    return 'pong'",
                        "caption": "app.py",
                    }
                ],
                "mermaid_diagram": "flowchart LR\n  A-->B",
            },
            "ig_script": {
                "caption": "Kisa teknik ozet.",
                "hashtags": ["#Python"],
                "total_duration_sec": 15,
                "scenes": [
                    {
                        "scene_number": 1,
                        "duration_sec": 15,
                        "voiceover_line": "Basit ve hizli.",
                        "on_screen_subtitle": "Basit mimari",
                        "visual_directive": "Kod karti goster",
                    }
                ],
                "comfy_background_prompt": "Dark minimal abstract grid",
            },
        },
    )
    _ = [
        ev
        async for ev in media_runner.run_async(
            user_id="u1",
            session_id=media_session.id,
            new_message=types.Content(role="user", parts=[types.Part(text="render")]),
        )
    ]
    final_media_session = await media_runner.session_service.get_session(
        app_name="test_media", user_id="u1", session_id=media_session.id
    )
    assert final_media_session is not None
    bundle = final_media_session.state["media_bundle"]
    assert len(bundle["x_code_images"]) == 1
    assert Path(bundle["x_code_images"][0]).is_file()
    assert bundle["x_diagram_image"].endswith("x_architecture.mmd")
    assert Path(bundle["ig_comfy_payload_path"]).is_file()
    assert bundle["artifact_names"] == [
        "x_code_1_tweet_0.png",
        "x_architecture.mmd",
        "ig_comfy_payload.json",
    ]
    saved_keys = await media_runner.artifact_service.list_artifact_keys(
        app_name="test_media", user_id="u1", session_id=media_session.id
    )
    assert set(bundle["artifact_names"]).issubset(set(saved_keys))
    assert final_media_session.state["security_scan_report"]["passed"] is True

    # 3. Verify InstructionProviders and before_model_callback inject hot-reloaded config & story context
    class _FakeCtx:
        state = final_media_session.state

    for builder in (
        build_tech_writer_instruction,
        build_linkedin_instruction,
        build_x_thread_instruction,
        build_ig_director_instruction,
        build_auditor_instruction,
        build_revision_instruction,
        build_publisher_instruction,
    ):
        text = builder()(_FakeCtx())  # type: ignore[arg-type]
        assert "`tr`" in text or "mini-proj" in text

    linkedin_prompt = build_linkedin_instruction()(_FakeCtx())  # type: ignore[arg-type]
    assert "hero_story" in linkedin_prompt
    assert "focus: zero chromium overhead" in linkedin_prompt
    assert "FIRST PERSON" in linkedin_prompt

    req = LlmRequest(model="old-model", config=types.GenerateContentConfig(temperature=0.2))
    cb = make_runtime_model_callback("tech_writer")
    assert cb(None, req) is None  # type: ignore[arg-type]
    assert req.model == "gemini-4-hydrogen"
    assert req.config is not None
    assert req.config.thinking_config is not None
    assert req.config.thinking_config.thinking_level == types.ThinkingLevel.HIGH
    assert req.config.temperature == 0.2


def test_repo_link_injection_and_local_path_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text("content_strategy:\n  include_repo_link: true\n", encoding="utf-8")
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))

    class _Ctx:
        def __init__(self, state: dict[str, object]) -> None:
            self.state = state

    public_ctx = _Ctx(
        {
            "project_name": "sample-project",
            "repo_source": "https://github.com/example-org/sample-project.git",
            "repo_context": "readme",
        }
    )
    expected_url = "https://github.com/example-org/sample-project"

    for builder in (
        build_tech_writer_instruction,
        build_linkedin_instruction,
        build_x_thread_instruction,
        build_ig_director_instruction,
        build_auditor_instruction,
    ):
        prompt = builder()(public_ctx)  # type: ignore[arg-type]
        assert expected_url in prompt

    li_prompt = build_linkedin_instruction()(public_ctx)  # type: ignore[arg-type]
    assert "No Duplicate Summary Block" in li_prompt
    assert "Key takeaways:" in li_prompt
    x_prompt = build_x_thread_instruction()(public_ctx)  # type: ignore[arg-type]
    assert "do NOT end with a question" in x_prompt
    ig_prompt = build_ig_director_instruction()(public_ctx)  # type: ignore[arg-type]
    assert "save/comment CTA" in ig_prompt

    # Local filesystem paths must NEVER be injected into public posts
    local_ctx = _Ctx(
        {
            "project_name": "local-private-dir",
            "repo_source": "/tmp/local-private-dir",
            "repo_context": "readme",
        }
    )
    for builder in (
        build_tech_writer_instruction,
        build_linkedin_instruction,
        build_x_thread_instruction,
        build_ig_director_instruction,
        build_auditor_instruction,
    ):
        assert "/tmp/local-private-dir" not in builder()(local_ctx)  # type: ignore[arg-type]

    # Disabling include_repo_link omits even public URLs
    cfg_path.write_text("content_strategy:\n  include_repo_link: false\n", encoding="utf-8")
    for builder in (
        build_tech_writer_instruction,
        build_linkedin_instruction,
        build_x_thread_instruction,
        build_ig_director_instruction,
        build_auditor_instruction,
    ):
        assert expected_url not in builder()(public_ctx)  # type: ignore[arg-type]


async def test_auto_story_mode_selection_and_downstream_propagation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "thermal-mesh"
    repo.mkdir()
    (repo / "README.md").write_text("# Thermal Mesh\n", encoding="utf-8")
    (repo / "thermal.py").write_text("def step():\n    return 1\n", encoding="utf-8")

    cfg_path = tmp_path / "runtime_config.yaml"
    cfg_path.write_text("content_strategy:\n  default_story_mode: auto\n", encoding="utf-8")
    monkeypatch.setenv("RUNTIME_CONFIG_PATH", str(cfg_path))

    # 1. Bare repo prompt without explicit story_mode resolves to 'auto' via RepoIngestorAgent
    runner = InMemoryRunner(agent=RepoIngestorAgent(), app_name="test_auto_mode")
    session = await runner.session_service.create_session(app_name="test_auto_mode", user_id="u1")
    _ = [
        ev
        async for ev in runner.run_async(
            user_id="u1",
            session_id=session.id,
            new_message=types.Content(
                role="user",
                parts=[types.Part(text=f"{repo} | thermal twin setup in 5 minutes")],
            ),
        )
    ]
    updated = await runner.session_service.get_session(
        app_name="test_auto_mode", user_id="u1", session_id=session.id
    )
    assert updated is not None
    assert updated.state["story_mode"] == "auto"

    class _Ctx:
        def __init__(self, state: dict[str, object]) -> None:
            self.state = state

    # 2. TechWriterAgent receives full story_modes catalog when active story_mode == 'auto'
    auto_state: dict[str, object] = {
        "project_name": "thermal-mesh",
        "repo_context": "readme",
        "story_mode": "auto",
        "user_brief": "thermal twin setup in 5 minutes",
        "media_bundle": {"output_dir": str(tmp_path)},
    }
    tech_prompt = build_tech_writer_instruction()(_Ctx(auto_state))  # type: ignore[arg-type]
    assert "selected_story_mode" in tech_prompt
    assert "Available Story Modes Catalog" in tech_prompt
    for key in ("hero_story", "builder_log", "lessons_learned", "contrarian_hook", "deep_dive"):
        assert f"`{key}`" in tech_prompt

    # 3. Once TechWriterAgent selects builder_log in master_article, all downstream agents follow it
    auto_state["master_article"] = {
        "project_name": "thermal-mesh",
        "title": "Thermal Twin",
        "problem_statement": "Costly heating.",
        "architecture_overview": "RC model.",
        "full_markdown": "# Thermal Twin",
        "selected_story_mode": "builder_log",
        "story_mode_rationale": "Hands-on project build showcase.",
    }
    for builder in (
        build_linkedin_instruction,
        build_x_thread_instruction,
        build_ig_director_instruction,
        build_auditor_instruction,
        build_revision_instruction,
    ):
        prompt = builder()(_Ctx(auto_state))  # type: ignore[arg-type]
        assert "`builder_log` (auto-selected by TechWriterAgent)" in prompt
        assert "Hands-on project build showcase." in prompt

    pub_prompt = build_publisher_instruction()(_Ctx(auto_state))  # type: ignore[arg-type]
    assert "## Story Mode: `builder_log` (auto-selected)" in pub_prompt
    assert "Hands-on project build showcase." in pub_prompt

    # 4. Explicit request mode overrides master_article.selected_story_mode
    override_state = dict(auto_state)
    override_state["story_mode"] = "deep_dive"
    override_li = build_linkedin_instruction()(_Ctx(override_state))  # type: ignore[arg-type]
    assert "`deep_dive` —" in override_li
    assert "auto-selected by TechWriterAgent" not in override_li

