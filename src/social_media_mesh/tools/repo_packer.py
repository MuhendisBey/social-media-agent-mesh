"""Deterministic repository packer with strict secret, lockfile, and binary exclusions."""

from __future__ import annotations

import difflib
import fnmatch
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, Field

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "dist",
        "build",
        ".next",
        ".nuxt",
        "target",
        "vendor",
        ".idea",
        ".vscode",
        ".agent_workspace",
        "outputs",
        "coverage",
        "htmlcov",
        ".terraform",
        ".serverless",
    }
)

LOCKFILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "uv.lock",
        "pipfile.lock",
        "cargo.lock",
        "gemfile.lock",
        "composer.lock",
        "go.sum",
        "flake.lock",
        "bun.lock",
        "bun.lockb",
        "podfile.lock",
    }
)

SENSITIVE_EXACT_FILENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "settings.yaml",
        "settings.yml",
        "runtime_config.yaml",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
        ".ds_store",
        "thumbs.db",
    }
)

SENSITIVE_GLOBS: tuple[str, ...] = (
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.crt",
    "*.cer",
    "*.der",
    "*.kdbx",
    "*.db",
    "*.sqlite",
    "*.sqlite3",
    "*.local.yaml",
    "*.local.yml",
    "id_rsa*",
    "id_ed25519*",
    "credentials*.json",
    "service-account*.json",
    "*secret*",
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".tiff",
        ".ico",
        ".mp3",
        ".wav",
        ".ogg",
        ".flac",
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".webm",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".whl",
        ".so",
        ".dylib",
        ".dll",
        ".exe",
        ".bin",
        ".o",
        ".a",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
        ".wasm",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
        ".eot",
        ".pt",
        ".pth",
        ".onnx",
        ".safetensors",
        ".gguf",
        ".parquet",
    }
)

PRIORITY_FILENAMES: frozenset[str] = frozenset(
    {
        "readme.md",
        "readme.rst",
        "readme.txt",
        "readme",
        "pyproject.toml",
        "package.json",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "makefile",
    }
)

CODE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".go",
        ".rs",
        ".java",
        ".kt",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".cs",
        ".rb",
        ".sh",
        ".zsh",
        ".sql",
    }
)

BRIEF_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "about",
        "into",
        "onto",
        "over",
        "under",
        "your",
        "our",
        "you",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "can",
        "could",
        "will",
        "would",
        "should",
        "all",
        "now",
        "how",
        "why",
        "what",
        "when",
        "where",
        "who",
        "just",
        "only",
        "focus",
        "theme",
        "post",
        "posts",
        "write",
        "make",
        "create",
        "build",
        "built",
        "using",
        "based",
        "repo",
        "repository",
        "github",
        "project",
        "system",
        "also",
        "like",
        "here",
        "more",
        "most",
        "very",
        "story",
        "mode",
        "linkedin",
        "twitter",
        "instagram",
        "channel",
        "channels",
        "icin",
        "ile",
        "bir",
        "iki",
        "ama",
        "fakat",
        "veya",
        "yada",
        "gibi",
        "artik",
        "tum",
        "butun",
        "her",
        "kendi",
        "bunu",
        "sunu",
        "bana",
        "benim",
        "bizim",
        "olarak",
        "uzerine",
        "uzerinde",
        "hakkinda",
        "odak",
        "odaklanmak",
        "istedigim",
        "nokta",
        "tema",
        "yazi",
        "yaz",
        "hazirla",
        "paylas",
        "paylasim",
        "ustelik",
        "kadar",
        "nasil",
        "nerede",
        "sadece",
        "yalnizca",
        "mesela",
        "ornegin",
        "soyle",
        "boyle",
        "daha",
        "cok",
        "yani",
        "olan",
        "oldu",
        "aldim",
        "aldi",
        "kurmak",
        "takip",
        "edebiliyorum",
        "dayanarak",
        "olusturduk",
        "hikaye",
        "modu",
        "kanallar",
        "kanal",
        "sistem",
        "sistemi",
    }
)

TR_EN_TECH_SYNONYMS: dict[str, tuple[str, ...]] = {
    "termal": ("thermal", "heat", "temp"),
    "isit": ("heat", "heating", "thermal"),
    "sogut": ("cool", "cooling", "thermal"),
    "ikiz": ("twin", "model", "simulat"),
    "matematik": ("math", "formula", "equation", "calc", "physics"),
    "formul": ("formula", "equation", "math", "calc", "coeff"),
    "ucuz": ("cost", "price", "cheap", "tariff", "optimi"),
    "efektif": ("efficien", "optimi", "cop"),
    "enerji": ("energy", "power", "watt", "kwh"),
    "maliyet": ("cost", "price", "tariff"),
    "sicaklik": ("temp", "temperature", "thermal"),
    "nem": ("humid", "psychro", "dew"),
    "ajan": ("agent", "llm", "tool"),
    "mimari": ("arch", "design", "pipeline"),
    "guvenlik": ("security", "auth", "guard", "secret"),
    "veritabani": ("database", "store", "sql", "sqlite", "postgres"),
    "onbellek": ("cache", "redis"),
    "zamanlayici": ("schedul", "cron", "timer"),
    "bildirim": ("notif", "alert", "announc"),
    "filtre": ("filter", "gateway", "middleware"),
    "yonlendir": ("route", "router", "proxy", "gateway"),
    "dagitim": ("deploy", "docker", "compose"),
    "yapilandir": ("config", "setting"),
    "hafiza": ("memory", "store"),
    "izle": ("monitor", "track", "metric", "telemetry"),
}

_TR_ASCII_MAP = str.maketrans("ıİğĞüÜşŞöÖçÇ", "iigguussoocc")

EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".sh": "bash",
    ".zsh": "bash",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".md": "markdown",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
}

REMOTE_URL_RE = re.compile(
    r"(?:https?://[^\s'\"<>]+|ssh://[^\s'\"<>]+|git@[^\s'\"<>:]+:[^\s'\"<>]+)"
)


class PackedRepository(BaseModel):
    """Result of deterministically packing a GitHub URL or local directory."""

    source: str
    project_name: str
    is_remote: bool
    included_files: list[str] = Field(default_factory=list)
    skipped_files: int = 0
    truncated: bool = False
    markdown: str


class ParsedUserRequest(BaseModel):
    """Structured prompt components extracted from the user's message."""

    repo_source: str | None = None
    story_mode: str | None = None
    target_channels: list[str] | None = None
    user_brief: str = ""


_STORY_MODE_DIRECTIVE_RE = re.compile(
    r"(?i)\b(?:story[\s_-]*mode|hikaye[\s_-]*modu|mode)\s*[:=]\s*([^\|\n;]+)"
)
_CHANNEL_DIRECTIVE_RE = re.compile(
    r"(?i)\b(?:channels?|kanallar?|yayin[\s_-]*kanallari?)\s*[:=]\s*([^\|\n;]+)"
)
_INLINE_STORY_MODE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hero_story", re.compile(r"(?i)\bhero[\s_-]+story\b")),
    ("builder_log", re.compile(r"(?i)\bbuilder[\s_-]+log\b")),
    ("lessons_learned", re.compile(r"(?i)\blessons[\s_-]+learned\b")),
    ("contrarian_hook", re.compile(r"(?i)\bcontrarian[\s_-]+hook\b")),
    ("deep_dive", re.compile(r"(?i)\bdeep[\s_-]+dive\b")),
)

_KNOWN_CHANNELS = frozenset({"linkedin", "x", "twitter", "instagram", "ig"})


def _extract_target_channels(text: str) -> tuple[list[str] | None, str]:
    """Detect explicitly requested social media channels from prompt text."""
    # 1. Explicit directive: channel(s): linkedin, x
    directive_match = _CHANNEL_DIRECTIVE_RE.search(text)
    if directive_match:
        raw_val = directive_match.group(1).lower()
        channels: list[str] = []
        for token in re.split(r"[\s,+/&]+", raw_val):
            token = token.strip().strip("'\"")
            if token in ("x", "twitter"):
                channels.append("x")
            elif token == "linkedin":
                channels.append("linkedin")
            elif token in ("instagram", "ig"):
                channels.append("instagram")
        cleaned_text = (
            text[: directive_match.start()] + " " + text[directive_match.end() :]
        )
        if channels:
            # preserve order, unique
            seen = set()
            unique_channels = [c for c in channels if not (c in seen or seen.add(c))]
            return unique_channels, cleaned_text

    # 2. Natural language patterns: "sadece linkedin", "only linkedin", "just x"
    only_re = re.compile(
        r"(?i)\b(?:sadece|yalnizca|only|just)\s+([a-z0-9\s,&+/_-]+?)(?:\s+(?:icin|için|for|de|da|veya|ve|\.|$))"
    )
    for m in only_re.finditer(text):
        target_str = m.group(1).lower()
        matched = []
        for word in re.split(r"[\s,+/&]+", target_str):
            if word in ("linkedin",):
                matched.append("linkedin")
            elif word in ("x", "twitter"):
                matched.append("x")
            elif word in ("instagram", "ig"):
                matched.append("instagram")
        if matched:
            seen = set()
            unique_channels = [c for c in matched if not (c in seen or seen.add(c))]
            cleaned_text = text[: m.start()] + " " + text[m.end() :]
            return unique_channels, cleaned_text

    return None, text


def is_remote_repo_url(source: str) -> bool:
    """Return True when source points to a remote Git URL."""
    stripped = source.strip()
    return stripped.startswith(("https://", "http://", "ssh://", "git@"))


def extract_repo_source(text: str) -> str | None:
    """Extract a remote Git URL or existing local directory path from prompt text."""
    if not text or not text.strip():
        return None

    url_match = REMOTE_URL_RE.search(text)
    if url_match:
        return url_match.group(0).rstrip(".,;:!?)]}>'\"")

    stripped = text.strip().strip("'\"")
    direct_path = Path(stripped).expanduser()
    if direct_path.is_dir():
        return str(direct_path.resolve())

    for token in re.split(r"\s+", text.strip()):
        cleaned = token.strip("'\".,;:!?()[]{}<>")
        if not cleaned or "/" not in cleaned and "\\" not in cleaned and not cleaned.startswith("."):
            continue
        candidate = Path(cleaned).expanduser()
        if candidate.is_dir():
            return str(candidate.resolve())
    return None


def _strip_source_from_prompt(text: str, repo_source: str | None) -> str:
    if not repo_source:
        return text.strip()
    updated = re.sub(re.escape(repo_source), " ", text.strip(), count=1)
    if updated != text.strip():
        return updated
    if not is_remote_repo_url(repo_source):
        target = Path(repo_source).resolve()
        if Path(text.strip().strip("'\"")).expanduser().resolve() == target:
            return ""
        kept: list[str] = []
        for token in re.split(r"\s+", text.strip()):
            cleaned = token.strip("'\".,;:!?()[]{}<>")
            if cleaned and ("/" in cleaned or "\\" in cleaned or cleaned.startswith(".")):
                try:
                    if Path(cleaned).expanduser().resolve() == target:
                        continue
                except OSError:
                    pass
            kept.append(token)
        return " ".join(kept)
    return updated


def parse_user_request(text: str) -> ParsedUserRequest:
    """Extract `repo_source`, optional `story_mode`, `target_channels`, and `user_brief`."""
    if not text or not text.strip():
        return ParsedUserRequest()

    repo_source = extract_repo_source(text)
    working = _strip_source_from_prompt(text, repo_source)

    target_channels, working = _extract_target_channels(working)

    story_mode: str | None = None
    directive_match = _STORY_MODE_DIRECTIVE_RE.search(working)
    if directive_match:
        story_mode = directive_match.group(1).strip().strip("'\"") or None
        working = (
            working[: directive_match.start()] + " " + working[directive_match.end() :]
        )
    else:
        for mode_key, pattern in _INLINE_STORY_MODE_PATTERNS:
            if pattern.search(working):
                story_mode = mode_key
                break

    segments = [
        seg.strip(" \t\r\n.,;:-")
        for seg in re.split(r"[|\n]+", working)
        if seg.strip(" \t\r\n.,;:-|")
    ]
    user_brief = " | ".join(segments)

    return ParsedUserRequest(
        repo_source=repo_source,
        story_mode=story_mode,
        target_channels=target_channels,
        user_brief=user_brief,
    )


def infer_project_name(source: str) -> str:
    """Derive a clean slug from a remote repository URL or local directory path."""
    cleaned = source.strip().rstrip("/")
    if is_remote_repo_url(cleaned):
        if cleaned.startswith("git@") and ":" in cleaned:
            path_part = cleaned.split(":", 1)[1]
        else:
            path_part = urlparse(cleaned).path
        raw_name = Path(path_part).name
    else:
        raw_name = Path(cleaned).expanduser().resolve().name

    if raw_name.endswith(".git"):
        raw_name = raw_name[:-4]
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", raw_name).strip("-")
    return slug or "project"


def is_excluded_file(rel_path: Path) -> bool:
    """Return True when a relative file path violates secret, lockfile, or binary rules."""
    for part in rel_path.parts[:-1]:
        if part in IGNORED_DIRS or part.lower() in IGNORED_DIRS:
            return True

    filename = rel_path.name
    lower_name = filename.lower()

    if lower_name in LOCKFILES or lower_name in SENSITIVE_EXACT_FILENAMES:
        return True
    if rel_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    for pattern in SENSITIVE_GLOBS:
        if fnmatch.fnmatch(lower_name, pattern):
            return True
    return False


def _is_binary_bytes(raw: bytes) -> bool:
    return b"\x00" in raw[:4096]


def _fold_ascii(text: str) -> str:
    mapped = text.translate(_TR_ASCII_MAP).lower()
    normalized = unicodedata.normalize("NFKD", mapped)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def _extract_brief_keywords(user_brief: str) -> set[str]:
    if not user_brief or not user_brief.strip():
        return set()
    folded = _fold_ascii(user_brief)
    tokens = re.findall(r"[a-z0-9]+", folded)
    keywords: set[str] = set()
    for token in tokens:
        if len(token) < 3 or token in BRIEF_STOPWORDS:
            continue
        keywords.add(token)
        for tr_prefix, en_terms in TR_EN_TECH_SYNONYMS.items():
            if token.startswith(tr_prefix):
                keywords.update(en_terms)
    return keywords


def _is_test_file(rel_path: Path) -> bool:
    lower_name = rel_path.name.lower()
    return (
        any(part.lower() in {"tests", "test", "__tests__"} for part in rel_path.parts)
        or lower_name.startswith("test_")
        or lower_name.endswith(
            ("_test.py", "_test.go", ".spec.ts", ".spec.js", ".test.ts", ".test.js")
        )
    )


def _is_code_file(rel_path: Path) -> bool:
    return rel_path.suffix.lower() in CODE_EXTENSIONS


def _score_file_relevance(rel_path: Path, full_path: Path, keywords: set[str]) -> int:
    if not keywords:
        return 0
    score = 0
    path_tokens = re.findall(r"[a-z0-9]+", _fold_ascii(rel_path.as_posix()))
    for kw in keywords:
        if any(
            pt == kw
            or (
                len(kw) >= 4
                and (pt.startswith(kw) or (len(pt) >= 4 and kw.startswith(pt)))
            )
            for pt in path_tokens
        ):
            score += 10
        elif len(kw) >= 5 and any(
            len(pt) >= 5 and difflib.SequenceMatcher(None, kw, pt).ratio() >= 0.80
            for pt in path_tokens
        ):
            score += 8

    try:
        with full_path.open("rb") as fh:
            raw = fh.read(16384)
    except OSError:
        return score

    if _is_binary_bytes(raw):
        return score

    try:
        folded_preview = _fold_ascii(raw.decode("utf-8", errors="ignore"))
    except UnicodeDecodeError:
        return score

    for kw in keywords:
        if len(kw) >= 4 and kw in folded_preview:
            score += 2

    return score


def _file_priority(
    rel_path: Path, *, relevance_score: int = 0
) -> tuple[int, int, int, str]:
    lower_str = rel_path.as_posix().lower()
    lower_name = rel_path.name.lower()
    if lower_name in PRIORITY_FILENAMES:
        return (0, 0, -relevance_score, lower_str)
    if _is_test_file(rel_path):
        return (4, 0, -relevance_score, lower_str)
    if relevance_score > 0:
        return (1, 0 if _is_code_file(rel_path) else 1, -relevance_score, lower_str)
    if _is_code_file(rel_path):
        return (2, 0, 0, lower_str)
    return (3, 0, 0, lower_str)


def _language_hint(path: Path) -> str:
    if path.name.lower() == "dockerfile":
        return "dockerfile"
    return EXT_TO_LANG.get(path.suffix.lower(), "")


def _clone_shallow(repo_url: str, destination: Path, timeout_sec: int) -> None:
    env = {"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"}
    result = subprocess.run(
        ["git", "clone", "--depth", "1", "--single-branch", "--", repo_url, str(destination)],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(f"Git shallow clone failed ({result.returncode}): {stderr}")


def _pack_directory(
    root: Path,
    source: str,
    project_name: str,
    is_remote: bool,
    max_repo_chars: int,
    max_file_bytes: int,
    user_brief: str = "",
) -> PackedRepository:
    candidates: list[Path] = []
    skipped_files = 0

    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        rel_path = path.relative_to(root)
        if is_excluded_file(rel_path):
            skipped_files += 1
            continue
        try:
            size = path.stat().st_size
        except OSError:
            skipped_files += 1
            continue
        if size > max_file_bytes:
            skipped_files += 1
            continue
        candidates.append(rel_path)

    keywords = _extract_brief_keywords(user_brief)
    scores = (
        {rel: _score_file_relevance(rel, root / rel, keywords) for rel in candidates}
        if keywords
        else {}
    )
    candidates.sort(
        key=lambda rel: _file_priority(rel, relevance_score=scores.get(rel, 0))
    )

    included_files: list[str] = []
    sections: list[str] = []
    truncated = False

    tree_lines = [f"- {p.as_posix()}" for p in candidates[:120]]
    if len(candidates) > 120:
        tree_lines.append(f"- ... ({len(candidates) - 120} more files)")

    header = (
        f"# Repository: {project_name}\n\n"
        f"## Eligible Files ({len(candidates)})\n"
        + ("\n".join(tree_lines) if tree_lines else "_No eligible text files found._")
        + "\n\n## File Contents\n\n"
    )

    truncation_notice = "\n\n[TRUNCATED: reached max_repo_chars budget]\n"
    if len(header) >= max_repo_chars:
        markdown = (header[: max(0, max_repo_chars - len(truncation_notice))] + truncation_notice)[
            :max_repo_chars
        ]
        return PackedRepository(
            source=source,
            project_name=project_name,
            is_remote=is_remote,
            included_files=[],
            skipped_files=skipped_files,
            truncated=True,
            markdown=markdown,
        )

    current_len = len(header)
    for rel_path in candidates:
        full_path = root / rel_path
        try:
            raw = full_path.read_bytes()
        except OSError:
            skipped_files += 1
            continue
        if _is_binary_bytes(raw):
            skipped_files += 1
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            skipped_files += 1
            continue

        lang = _language_hint(rel_path)
        block = f"### `{rel_path.as_posix()}`\n```{lang}\n{text.rstrip()}\n```\n\n"
        remaining = max_repo_chars - current_len - len(truncation_notice)
        if remaining <= 0:
            truncated = True
            break

        if len(block) <= remaining:
            sections.append(block)
            included_files.append(rel_path.as_posix())
            current_len += len(block)
        else:
            if remaining > 160:
                prefix = f"### `{rel_path.as_posix()}`\n```{lang}\n"
                suffix = "\n```\n"
                avail_for_code = remaining - len(prefix) - len(suffix)
                if avail_for_code > 40:
                    sections.append(prefix + text[:avail_for_code].rstrip() + suffix)
                    included_files.append(rel_path.as_posix())
                    current_len += len(sections[-1])
            truncated = True
            break

    markdown = header + "".join(sections)
    if truncated:
        markdown = markdown[: max(0, max_repo_chars - len(truncation_notice))] + truncation_notice
    markdown = markdown[:max_repo_chars]

    return PackedRepository(
        source=source,
        project_name=project_name,
        is_remote=is_remote,
        included_files=included_files,
        skipped_files=skipped_files,
        truncated=truncated,
        markdown=markdown,
    )


def pack_repository(
    source: str,
    *,
    max_repo_chars: int = 360000,
    max_file_bytes: int = 262144,
    clone_timeout_sec: int = 60,
    user_brief: str = "",
) -> PackedRepository:
    """Deterministically pack a remote Git repo or local project directory into Markdown."""
    cleaned = source.strip()
    if not cleaned:
        raise ValueError("Repository source cannot be empty.")

    project_name = infer_project_name(cleaned)
    if is_remote_repo_url(cleaned):
        with tempfile.TemporaryDirectory(prefix="smm_repo_") as tmp_dir:
            repo_dir = Path(tmp_dir) / "repo"
            _clone_shallow(cleaned, repo_dir, timeout_sec=clone_timeout_sec)
            return _pack_directory(
                root=repo_dir,
                source=cleaned,
                project_name=project_name,
                is_remote=True,
                max_repo_chars=max_repo_chars,
                max_file_bytes=max_file_bytes,
                user_brief=user_brief,
            )

    local_root = Path(cleaned).expanduser().resolve()
    if not local_root.is_dir():
        raise FileNotFoundError(f"Local repository directory not found: {cleaned}")

    return _pack_directory(
        root=local_root,
        source=str(local_root),
        project_name=project_name,
        is_remote=False,
        max_repo_chars=max_repo_chars,
        max_file_bytes=max_file_bytes,
        user_brief=user_brief,
    )
