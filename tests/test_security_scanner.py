"""Unit tests for deterministic security, IP, secret, email, and char-limit scanning."""

from __future__ import annotations

from social_media_mesh.schemas import IGReelScriptSchema, IGSceneSpec, LinkedInPostSchema, XThreadSchema
from social_media_mesh.settings import CharLimitsConfig, RuntimeConfig
from social_media_mesh.tools.security_scanner import scan_campaign_drafts


def _clean_drafts() -> tuple[LinkedInPostSchema, XThreadSchema, IGReelScriptSchema]:
    linkedin = LinkedInPostSchema(
        hook="We cut container memory usage under 150 MB.",
        body="Replacing headless browsers with Pygments and Pillow removed 400 MB of RSS overhead.",
        key_takeaways=["Deterministic BaseAgent ingestion", "Zero Playwright in v1.0"],
        hashtags=["#Python", "#SystemsEngineering"],
        full_text=(
            "We cut container memory usage under 150 MB.\n\n"
            "Replacing headless browsers with Pygments and Pillow removed 400 MB of RSS overhead."
        ),
    )
    x_draft = XThreadSchema(
        tweets=[
            "1/ How we kept our ADK container under 150 MB RAM without GPUs.",
            "2/ Using RFC 5737 doc IP 192.0.2.10 and version 10.0.1 in examples stays safe.",
        ],
        code_snippets=[],
        mermaid_diagram="flowchart LR\n  A[Repo] --> B[Writer]",
    )
    ig = IGReelScriptSchema(
        caption="Thin container architecture in 30 seconds.",
        hashtags=["#SoftwareEngineering", "#Python"],
        total_duration_sec=30,
        scenes=[
            IGSceneSpec(
                scene_number=1,
                duration_sec=10,
                voiceover_line="Here is why we dropped Chromium from our homelab container.",
                on_screen_subtitle="Zero Chromium overhead",
                visual_directive="Terminal memory chart overlay",
            )
        ],
        comfy_background_prompt="Dark minimalist circuit board lighting, isometric camera",
    )
    return linkedin, x_draft, ig


def test_clean_drafts_pass_security_scan() -> None:
    li, x_draft, ig = _clean_drafts()
    report = scan_campaign_drafts(li, x_draft, ig, config=RuntimeConfig())
    assert report.passed is True
    assert report.findings == []


def test_detects_rfc1918_private_ips() -> None:
    li, x_draft, ig = _clean_drafts()
    ip_a = ".".join(["192", "168", "1", "42"])
    ip_b = ".".join(["10", "0", "4", "15"])
    ip_c = ".".join(["172", "18", "0", "9"])
    x_draft.tweets[0] = f"Deployed agent node to {ip_a} and {ip_b} via {ip_c}."

    report = scan_campaign_drafts(li, x_draft, ig, config=RuntimeConfig())
    assert report.passed is False
    assert any(ip_a in f for f in report.findings)
    assert any(ip_b in f for f in report.findings)
    assert any(ip_c in f for f in report.findings)


def test_detects_api_keys_and_env_assignments() -> None:
    li, x_draft, ig = _clean_drafts()
    google_key = "AIza" + "Sy" + ("A9" * 16)
    gh_token = "ghp" + "_" + ("Z8x7" * 9)
    sk_token = "sk" + "-" + ("proj-" + ("Ab12" * 6))
    li.full_text = f"GEMINI_API_KEY={google_key}\n{gh_token}\n{sk_token}"

    report = scan_campaign_drafts(li, x_draft, ig, config=RuntimeConfig())
    assert report.passed is False
    assert any("Google API key" in f for f in report.findings)
    assert any("GitHub token" in f for f in report.findings)
    assert any("OpenAI/Stripe" in f for f in report.findings)
    assert any("GEMINI_API_KEY" in f for f in report.findings)


def test_detects_email_and_custom_sensitive_terms() -> None:
    li, x_draft, ig = _clean_drafts()
    ig.caption = "Ping engineer@example.org about internal-codename-omega!"
    cfg = RuntimeConfig(custom_sensitive_terms=["internal-codename-omega"])

    report = scan_campaign_drafts(li, x_draft, ig, config=cfg)
    assert report.passed is False
    assert any("Email address detected" in f for f in report.findings)
    assert any("internal-codename-omega" in f for f in report.findings)


def test_detects_x_tweet_and_platform_character_limits() -> None:
    li, x_draft, ig = _clean_drafts()
    x_draft.tweets[0] = "A" * 281
    li.full_text = "B" * 305
    ig.caption = "C" * 210
    cfg = RuntimeConfig(
        char_limits=CharLimitsConfig(x_tweet_max=280, linkedin_post_max=300, ig_caption_max=200)
    )

    report = scan_campaign_drafts(li, x_draft, ig, config=cfg)
    assert report.passed is False
    assert any("x_draft.tweets[0]" in f and "281 > 280" in f for f in report.findings)
    assert any("linkedin_draft.full_text" in f and "305 > 300" in f for f in report.findings)
    assert any("ig_script.caption" in f and "210 > 200" in f for f in report.findings)


def test_detects_linkedin_wall_of_text_x_thread_count_and_ig_duration() -> None:
    li, x_draft, ig = _clean_drafts()
    li.full_text = ("Single dense technical sentence without blank line breaks. " * 9).strip()
    x_draft.tweets = [f"{i}/ Short technical point." for i in range(1, 8)]
    ig.total_duration_sec = 38
    ig.scenes[0].duration_sec = 38

    report = scan_campaign_drafts(li, x_draft, ig, config=RuntimeConfig())
    assert report.passed is False
    assert any("paragraph breaks" in f for f in report.findings)
    assert any("X thread max tweet count" in f for f in report.findings)
    assert any("IG Reel hard duration ceiling" in f for f in report.findings)
