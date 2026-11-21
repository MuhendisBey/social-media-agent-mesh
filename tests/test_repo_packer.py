"""Unit tests for deterministic repository packing and secret exclusions."""

from __future__ import annotations

from pathlib import Path

from social_media_mesh.tools.repo_packer import extract_repo_source, pack_repository, parse_user_request


def test_repo_packer_excludes_secrets_lockfiles_and_binaries(tmp_path: Path) -> None:
    repo = tmp_path / "sample-service"
    repo.mkdir()

    # Included files
    (repo / "README.md").write_text("# Sample Service\nArchitecture notes.\n", encoding="utf-8")
    src = repo / "src"
    src.mkdir()
    (src / "main.py").write_text("def handler() -> str:\n    return 'ok'\n", encoding="utf-8")

    # Strictly excluded files & directories
    (repo / ".env").write_text("SECRET_VALUE=do-not-read\n", encoding="utf-8")
    (repo / ".env.local").write_text("LOCAL_TOKEN=do-not-read\n", encoding="utf-8")
    (repo / "private.pem").write_text("PRIVATE KEY MATERIAL", encoding="utf-8")
    (repo / "signing.key").write_text("KEY MATERIAL", encoding="utf-8")
    (repo / "package-lock.json").write_text('{"lockfileVersion": 3}', encoding="utf-8")
    (repo / "poetry.lock").write_text("[[package]]\nname='x'\n", encoding="utf-8")
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    (src / "binary.dat").write_bytes(b"hello\x00world\x00binary")

    git_dir = repo / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("[core]\n", encoding="utf-8")

    node_mods = repo / "node_modules" / "pkg"
    node_mods.mkdir(parents=True)
    (node_mods / "index.js").write_text("module.exports = 1;", encoding="utf-8")

    packed = pack_repository(str(repo))

    assert packed.project_name == "sample-service"
    assert packed.is_remote is False
    assert "README.md" in packed.included_files
    assert "src/main.py" in packed.included_files

    excluded_names = {
        ".env",
        ".env.local",
        "private.pem",
        "signing.key",
        "package-lock.json",
        "poetry.lock",
        "logo.png",
        "src/binary.dat",
        ".git/config",
        "node_modules/pkg/index.js",
    }
    assert excluded_names.isdisjoint(set(packed.included_files))
    assert "do-not-read" not in packed.markdown
    assert "PRIVATE KEY MATERIAL" not in packed.markdown
    assert "lockfileVersion" not in packed.markdown


def test_repo_packer_enforces_max_repo_chars_budget(tmp_path: Path) -> None:
    repo = tmp_path / "large-repo"
    repo.mkdir()
    (repo / "README.md").write_text("# Large Repo\n", encoding="utf-8")
    for idx in range(10):
        (repo / f"module_{idx}.py").write_text(f"# file {idx}\n" + ("x = 12345\n" * 120), encoding="utf-8")

    budget = 1200
    packed = pack_repository(str(repo), max_repo_chars=budget)

    assert packed.truncated is True
    assert len(packed.markdown) <= budget
    assert "[TRUNCATED:" in packed.markdown


def test_extract_repo_source_handles_urls_and_local_paths(tmp_path: Path) -> None:
    repo = tmp_path / "my-proj"
    repo.mkdir()

    assert (
        extract_repo_source("Please write posts for https://github.com/example-org/demo-repo.")
        == "https://github.com/example-org/demo-repo"
    )
    assert extract_repo_source(f"Analyze {repo} and publish") == str(repo.resolve())


def test_parse_user_request_extracts_story_mode_and_user_brief(tmp_path: Path) -> None:
    repo = tmp_path / "gateway-poc"
    repo.mkdir()

    parsed_directive = parse_user_request(
        "https://github.com/example-org/gateway-poc | story mode: hero story | odak: filtre cakismasi"
    )
    assert parsed_directive.repo_source == "https://github.com/example-org/gateway-poc"
    assert parsed_directive.story_mode == "hero story"
    assert parsed_directive.user_brief == "odak: filtre cakismasi"

    parsed_inline = parse_user_request(
        f"Write a builder log post for {repo} highlighting startup bugs"
    )
    assert parsed_inline.repo_source == str(repo.resolve())
    assert parsed_inline.story_mode == "builder_log"
    assert "builder log" in parsed_inline.user_brief
    assert "startup bugs" in parsed_inline.user_brief

    parsed_bare = parse_user_request("https://github.com/example-org/bare-repo")
    assert parsed_bare.repo_source == "https://github.com/example-org/bare-repo"
    assert parsed_bare.story_mode is None
    assert parsed_bare.target_channels is None
    assert parsed_bare.user_brief == ""

    # Test natural language & directive channel parsing
    parsed_only_li = parse_user_request(
        "https://github.com/example-org/demo | sadece linkedin için hazırla"
    )
    assert parsed_only_li.target_channels == ["linkedin"]

    parsed_channels = parse_user_request(
        "https://github.com/example-org/demo | channels: linkedin, x | story mode: hero_story"
    )
    assert parsed_channels.target_channels == ["linkedin", "x"]
    assert parsed_channels.story_mode == "hero_story"
