"""Deterministic security, privacy, and platform-budget scanner for campaign drafts."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from social_media_mesh.schemas import (
    IGReelScriptSchema,
    LinkedInPostSchema,
    SecurityScanReport,
    XThreadSchema,
)
from social_media_mesh.settings import RuntimeConfig, load_runtime_config

_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
RFC1918_IP_RE = re.compile(
    rf"(?<![\d.])(?:"
    rf"10\.{_OCTET}\.{_OCTET}\.{_OCTET}"
    rf"|172\.(?:1[6-9]|2\d|3[01])\.{_OCTET}\.{_OCTET}"
    rf"|192\.168\.{_OCTET}\.{_OCTET}"
    rf")(?!(?:\.\d|\d))"
)

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

SECRET_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google API key prefix", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("GitHub token prefix", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("OpenAI/Stripe secret key prefix", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}|\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token prefix", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("JWT token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("PEM private key header", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
)

ENV_ASSIGNMENT_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|PASSWORD|PASSWD|PRIVATE_KEY|ACCESS_TOKEN|AUTH_TOKEN|CLIENT_SECRET|DATABASE_URL))\s*[:=]\s*(['\"]?)([^\s'\"]{6,})\2"
)

BEARER_OR_KEY_CONTEXT_RE = re.compile(
    r"(?i)(?:bearer\s+|authorization\s*[:=]\s*|token\s*[:=]\s*|secret\s*[:=]\s*|key\s*[:=]\s*)([A-Za-z0-9_/+=-]{24,})"
)

SAFE_PLACEHOLDER_PREFIXES = ("YOUR_", "<", "EXAMPLE", "PLACEHOLDER", "CHANGEME", "DUMMY", "REDACTED", "***")


def _is_safe_placeholder(value: str) -> bool:
    upper = value.strip().upper()
    return any(upper.startswith(prefix) or prefix in upper for prefix in SAFE_PLACEHOLDER_PREFIXES)


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    length = len(text)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def _has_mixed_char_classes(token: str) -> bool:
    classes = sum(
        [
            any(c.islower() for c in token),
            any(c.isupper() for c in token),
            any(c.isdigit() for c in token),
            any(not c.isalnum() for c in token),
        ]
    )
    return classes >= 2


def _coerce_model(value: Any, schema_cls: type[Any]) -> Any:
    if value is None:
        return None
    if isinstance(value, schema_cls):
        return value
    if isinstance(value, dict):
        return schema_cls.model_validate(value)
    return None


def _scan_text_field(
    field_name: str,
    text: str,
    custom_terms: list[str],
    findings: list[str],
) -> None:
    if not text:
        return

    for match in RFC1918_IP_RE.finditer(text):
        findings.append(f"[{field_name}] RFC1918 private IP detected: {match.group(0)}")

    for label, pattern in SECRET_TOKEN_PATTERNS:
        if pattern.search(text):
            findings.append(f"[{field_name}] Potential {label} detected.")

    for match in ENV_ASSIGNMENT_RE.finditer(text):
        var_name, _, assigned_val = match.groups()
        if not _is_safe_placeholder(assigned_val):
            findings.append(f"[{field_name}] Sensitive .env assignment pattern detected for '{var_name}'.")

    for match in BEARER_OR_KEY_CONTEXT_RE.finditer(text):
        token = match.group(1)
        if not _is_safe_placeholder(token) and _has_mixed_char_classes(token) and _shannon_entropy(token) >= 4.0:
            findings.append(f"[{field_name}] High-entropy credential token detected in auth/key context.")

    for match in EMAIL_RE.finditer(text):
        findings.append(f"[{field_name}] Email address detected: {match.group(0)}")

    lower_text = text.lower()
    for term in custom_terms:
        cleaned = term.strip()
        if cleaned and cleaned.lower() in lower_text:
            findings.append(f"[{field_name}] Custom sensitive term detected: '{cleaned}'")


def scan_campaign_drafts(
    linkedin_draft: LinkedInPostSchema | dict[str, Any] | None,
    x_draft: XThreadSchema | dict[str, Any] | None,
    ig_script: IGReelScriptSchema | dict[str, Any] | None,
    config: RuntimeConfig | None = None,
) -> SecurityScanReport:
    """Scan LinkedIn, X, and IG drafts for secret leaks, private IPs, emails, and char limits."""
    cfg = config or load_runtime_config()
    findings: list[str] = []
    text_fields: list[tuple[str, str]] = []

    li = _coerce_model(linkedin_draft, LinkedInPostSchema)
    if li is None:
        findings.append("[linkedin_draft] Missing or invalid LinkedIn draft.")
    else:
        text_fields.extend(
            [
                ("linkedin_draft.hook", li.hook),
                ("linkedin_draft.body", li.body),
                ("linkedin_draft.full_text", li.full_text),
            ]
        )
        for idx, item in enumerate(li.key_takeaways):
            text_fields.append((f"linkedin_draft.key_takeaways[{idx}]", item))
        for idx, tag in enumerate(li.hashtags):
            text_fields.append((f"linkedin_draft.hashtags[{idx}]", tag))

        li_len = len(li.full_text)
        if li_len > cfg.char_limits.linkedin_post_max:
            findings.append(
                f"[linkedin_draft.full_text] Exceeds LinkedIn character limit ({li_len} > {cfg.char_limits.linkedin_post_max})."
            )
        if li_len > 400 and "\n\n" not in li.full_text:
            findings.append(
                "[linkedin_draft.full_text] Missing blank-line paragraph breaks ('\\n\\n'); split into short scannable paragraphs for LinkedIn."
            )

    x_model = _coerce_model(x_draft, XThreadSchema)
    if x_model is None:
        findings.append("[x_draft] Missing or invalid X thread draft.")
    else:
        if len(x_model.tweets) > cfg.char_limits.x_thread_max_tweets:
            findings.append(
                f"[x_draft.tweets] Exceeds X thread max tweet count ({len(x_model.tweets)} > {cfg.char_limits.x_thread_max_tweets})."
            )
        for idx, tweet in enumerate(x_model.tweets):
            text_fields.append((f"x_draft.tweets[{idx}]", tweet))
            if len(tweet) > cfg.char_limits.x_tweet_max:
                findings.append(
                    f"[x_draft.tweets[{idx}]] Exceeds X tweet character limit ({len(tweet)} > {cfg.char_limits.x_tweet_max})."
                )
        for idx, snippet in enumerate(x_model.code_snippets):
            text_fields.append((f"x_draft.code_snippets[{idx}].caption", snippet.caption))
            text_fields.append((f"x_draft.code_snippets[{idx}].code", snippet.code))
        if x_model.mermaid_diagram:
            text_fields.append(("x_draft.mermaid_diagram", x_model.mermaid_diagram))

    ig_model = _coerce_model(ig_script, IGReelScriptSchema)
    if ig_model is None:
        findings.append("[ig_script] Missing or invalid Instagram Reel script.")
    else:
        text_fields.append(("ig_script.caption", ig_model.caption))
        text_fields.append(("ig_script.comfy_background_prompt", ig_model.comfy_background_prompt))
        for idx, tag in enumerate(ig_model.hashtags):
            text_fields.append((f"ig_script.hashtags[{idx}]", tag))
        for idx, scene in enumerate(ig_model.scenes):
            text_fields.append((f"ig_script.scenes[{idx}].voiceover_line", scene.voiceover_line))
            text_fields.append((f"ig_script.scenes[{idx}].on_screen_subtitle", scene.on_screen_subtitle))
            text_fields.append((f"ig_script.scenes[{idx}].visual_directive", scene.visual_directive))

        ig_len = len(ig_model.caption)
        if ig_len > cfg.char_limits.ig_caption_max:
            findings.append(
                f"[ig_script.caption] Exceeds Instagram caption limit ({ig_len} > {cfg.char_limits.ig_caption_max})."
            )
        scene_total = sum(scene.duration_sec for scene in ig_model.scenes)
        max_reel_sec = cfg.content_strategy.ig_reel_max_hard_sec
        if ig_model.total_duration_sec > max_reel_sec or scene_total > max_reel_sec:
            effective = max(ig_model.total_duration_sec, scene_total)
            findings.append(
                f"[ig_script.total_duration_sec] Exceeds IG Reel hard duration ceiling ({effective}s > {max_reel_sec}s)."
            )

    for field_name, value in text_fields:
        _scan_text_field(field_name, value, cfg.custom_sensitive_terms, findings)

    deduped = list(dict.fromkeys(findings))
    return SecurityScanReport(passed=len(deduped) == 0, findings=deduped)
