"""Unit tests for Pygments/Pillow code cards, Mermaid HTTP fallback, ComfyStubEngine, and QA tools."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

from social_media_mesh.schemas import CodeSnippetSpec, IGReelScriptSchema, IGSceneSpec
from social_media_mesh.settings import MermaidRendererConfig
from social_media_mesh.tools.media_engine import ComfyStubEngine
from social_media_mesh.tools.qa_tools import (
    approve_and_exit_loop,
    record_qa_feedback,
    update_linkedin_draft,
    update_x_draft,
)
from social_media_mesh.tools.x_asset_renderer import (
    PNG_MAGIC,
    render_code_card_png,
    render_mermaid_diagram,
    sanitize_mermaid_source,
)


class _MockToolContext:
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self.actions = SimpleNamespace(escalate=False)


def test_render_code_card_png_produces_valid_png(tmp_path: Path) -> None:
    out_file = tmp_path / "card.png"
    snippet = CodeSnippetSpec(
        tweet_index=0,
        language="python",
        code="async def scan() -> bool:\n    return True\n",
        caption="security_scanner.py",
    )

    result_path = render_code_card_png(snippet, out_file)
    assert result_path.is_file()
    raw = result_path.read_bytes()
    assert raw.startswith(PNG_MAGIC)
    assert len(raw) > 500


def test_render_mermaid_diagram_success_and_offline_fallback(tmp_path: Path) -> None:
    cfg = MermaidRendererConfig(url="https://mermaid.ink/img", provider="mermaid_ink")
    fake_png = PNG_MAGIC + b"fakepngpayload"

    ok_transport = httpx.MockTransport(lambda req: httpx.Response(200, content=fake_png))
    with httpx.Client(transport=ok_transport) as client:
        png_path, mmd_path = render_mermaid_diagram("flowchart LR\n  A-->B", tmp_path / "ok", cfg, client=client)
    assert png_path is not None and png_path.is_file()
    assert png_path.read_bytes().startswith(PNG_MAGIC)
    assert mmd_path is None

    def _fail_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=req)

    fail_transport = httpx.MockTransport(_fail_handler)
    with httpx.Client(transport=fail_transport) as client:
        png_path2, mmd_path2 = render_mermaid_diagram("flowchart LR\n  A-->B", tmp_path / "offline", cfg, client=client)
    assert png_path2 is None
    assert mmd_path2 is not None and mmd_path2.is_file()
    assert "flowchart LR" in mmd_path2.read_text(encoding="utf-8")


def test_comfy_stub_engine_writes_valid_workflow_json(tmp_path: Path) -> None:
    script = IGReelScriptSchema(
        caption="Quick tour of our pipeline",
        hashtags=["#Python"],
        total_duration_sec=20,
        scenes=[
            IGSceneSpec(
                scene_number=1,
                duration_sec=10,
                voiceover_line="Step one.",
                on_screen_subtitle="Step 1",
                visual_directive="Zoom on node graph",
            )
        ],
        comfy_background_prompt="Minimalist dark grid, glowing cyan nodes",
    )
    out = ComfyStubEngine().generate_reel_assets(script, tmp_path, "sample-proj")
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == "comfyui-api-v1-stub"
    assert data["target_resolution"] == {"width": 1080, "height": 1920, "aspect_ratio": "9:16"}
    assert "comfy_prompt_graph" in data
    assert "Minimalist dark grid" in data["comfy_prompt_graph"]["3"]["inputs"]["text"]


def test_qa_tools_security_guard_escalation_and_schema_updates() -> None:
    # Cannot approve when deterministic scan failed
    blocked_ctx = _MockToolContext({"security_scan_report": {"passed": False, "findings": ["leak"]}})
    res_blocked = approve_and_exit_loop(blocked_ctx)  # type: ignore[arg-type]
    assert res_blocked["approved"] is False
    assert blocked_ctx.actions.escalate is False

    # Feedback sets qa_feedback
    fb_res = record_qa_feedback("Shorten tweet 0", blocked_ctx)  # type: ignore[arg-type]
    assert fb_res["status"] == "feedback_recorded"
    assert blocked_ctx.state["qa_feedback"] == "Shorten tweet 0"

    # Valid update_x_draft stores validated dict
    x_json = json.dumps({"tweets": ["1/ Clean short tweet."], "code_snippets": [], "mermaid_diagram": None})
    upd = update_x_draft(f"```json\n{x_json}\n```", blocked_ctx)  # type: ignore[arg-type]
    assert upd["updated"] is True
    assert blocked_ctx.state["x_draft"]["tweets"] == ["1/ Clean short tweet."]

    # Invalid update_linkedin_draft rejects bad payload without mutating state
    bad_upd = update_linkedin_draft('{"hook": "only hook"}', blocked_ctx)  # type: ignore[arg-type]
    assert bad_upd["updated"] is False
    assert "linkedin_draft" not in blocked_ctx.state

    # Clean security report allows escalation
    clean_ctx = _MockToolContext({"security_scan_report": {"passed": True, "findings": []}})
    res_ok = approve_and_exit_loop(clean_ctx)  # type: ignore[arg-type]
    assert res_ok["approved"] is True
    assert clean_ctx.actions.escalate is True


def test_sanitize_mermaid_source_quotes_special_edges() -> None:
    raw = (
        "flowchart LR\n"
        "  Client --> GW\n"
        "  Consumer -->|@FeignClient producer| Producer\n"
        "  Producer -.->|Register & Fetch| Eureka\n"
        '  GW -->|"Already Quoted"| Eureka\n'
    )
    sanitized = sanitize_mermaid_source(raw)
    assert 'Consumer -->|"@FeignClient producer"| Producer' in sanitized
    assert 'Producer -.->|"Register & Fetch"| Eureka' in sanitized
    assert 'GW -->|"Already Quoted"| Eureka' in sanitized

