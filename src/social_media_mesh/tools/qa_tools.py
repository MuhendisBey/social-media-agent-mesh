"""ADK tools for FinalIronerAuditor and RevisionAgent inside QARefinementLoop."""

from __future__ import annotations

import json
import re
from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import BaseModel, ValidationError

from social_media_mesh.schemas import IGReelScriptSchema, LinkedInPostSchema, XThreadSchema

FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def _strip_json_fences(raw: str) -> str:
    match = FENCE_RE.match(raw.strip())
    return match.group(1).strip() if match else raw.strip()


def _validate_and_store(
    raw_json: str,
    schema_cls: type[BaseModel],
    state_key: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw_json)
    try:
        parsed = schema_cls.model_validate_json(cleaned)
    except ValidationError as exc:
        return {
            "updated": False,
            "state_key": state_key,
            "error": f"Schema validation failed: {exc}",
        }
    except json.JSONDecodeError as exc:
        return {
            "updated": False,
            "state_key": state_key,
            "error": f"Invalid JSON payload: {exc}",
        }

    tool_context.state[state_key] = parsed.model_dump()
    return {
        "updated": True,
        "state_key": state_key,
    }


def approve_and_exit_loop(tool_context: ToolContext) -> dict[str, Any]:
    """Approve all drafts and escalate out of QARefinementLoop if deterministic security passed."""
    report = tool_context.state.get("security_scan_report")
    if not isinstance(report, dict) or not report.get("passed", False):
        findings = report.get("findings", ["Missing security scan report"]) if isinstance(report, dict) else ["Missing security scan report"]
        return {
            "approved": False,
            "error": (
                "Cannot approve while deterministic security scan has unresolved findings. "
                "Call record_qa_feedback with these findings instead."
            ),
            "findings": findings,
        }

    tool_context.state["qa_approved"] = True
    tool_context.state["qa_feedback"] = ""
    tool_context.actions.escalate = True
    return {
        "approved": True,
        "status": "escalated_exit",
    }


def record_qa_feedback(feedback: str, tool_context: ToolContext) -> dict[str, Any]:
    """Record surgical QA fix instructions in session state for RevisionAgent."""
    cleaned = feedback.strip()
    tool_context.state["qa_approved"] = False
    tool_context.state["qa_feedback"] = cleaned
    return {
        "status": "feedback_recorded",
        "feedback": cleaned,
    }


def update_linkedin_draft(draft_json: str, tool_context: ToolContext) -> dict[str, Any]:
    """Validate revised LinkedInPostSchema JSON and update `state['linkedin_draft']`."""
    return _validate_and_store(draft_json, LinkedInPostSchema, "linkedin_draft", tool_context)


def update_x_draft(draft_json: str, tool_context: ToolContext) -> dict[str, Any]:
    """Validate revised XThreadSchema JSON and update `state['x_draft']`."""
    return _validate_and_store(draft_json, XThreadSchema, "x_draft", tool_context)


def update_ig_script(script_json: str, tool_context: ToolContext) -> dict[str, Any]:
    """Validate revised IGReelScriptSchema JSON and update `state['ig_script']`."""
    return _validate_and_store(script_json, IGReelScriptSchema, "ig_script", tool_context)
