# Architectural Decision Records (ADRs)

This document records the key structural and architectural decisions behind `socialMedia-agent-mesh`.

---

## ADR-001: Standard Python `src/` Layout (`src/social_media_mesh/`) for Google ADK

### Context
Two competing conventions existed when structuring this repository:
1. **Bare `src/` (`src/agent.py`):** Common for standalone FastAPI/CLI applications (`python -m src.main`), where `src` acts as the direct module root.
2. **Flat ADK layout (`social_media_mesh/agent.py`):** Common in Google ADK quickstarts, where `adk web .` inspects subdirectories of the repository root and discovers `social_media_mesh/`.

### Why Bare `src/agent.py` Was Rejected
Google ADK's discovery mechanism (`AgentLoader` / `adk web <agents_dir>`) derives the **application name** shown in the ADK Web UI and CLI directly from the subdirectory name containing `agent.py`:
- Placing `agent.py` directly at `src/agent.py` and launching `adk web .` would register the agent in the Web UI under the generic name **`src`** (`adk run src`).
- Using `src` as a top-level importable Python package also risks module name collisions when installed into shared virtual environments.

### Decision
Adopt **Option B: Standard Python `src/` Layout (`src/social_media_mesh/`)**:
- Source code lives under `src/social_media_mesh/` with `[tool.setuptools.packages.find] where = ["src"]` in `pyproject.toml`.
- ADK serves the package cleanly via `adk web src` (or `/app/src` inside Docker) and `adk run src/social_media_mesh`.

### Consequences
- **Clean repository root:** Top-level directories stay cleanly separated (`src/`, `tests/`, `config/`, `docs/`).
- **Preserved ADK app identity:** ADK Web UI and `AgentLoader("src")` still expose the meaningful app name `social_media_mesh`.
- **Import discipline:** Tests run against the actual installed/editable package rather than accidentally importing loose files from the working directory.

---

## ADR-002: Dual Independent Sibling Repositories + SOPS/`age` GitOps

### Decision
Keep the application repository (`social-media-agent-mesh`, designed to be `Public`-safe) and the operational deployment repository (`social-media-agent-mesh-ops`, strictly `Private`) as **two independent sibling Git repositories** under a non-Git umbrella workspace, instead of combining them or using Git submodules.

### Rationale
- Prevents secret, IP, or operational topology leaks in `git log` so `social-media-agent-mesh` can become `Public` without history rewriting.
- Avoids `.gitmodules` leakage and `detached HEAD` friction inherent to Git submodules.
- `SOPS + age` keeps encrypted credentials versioned in `social-media-agent-mesh-ops` and streams decrypted `.env` over SSH into memory/target host (`umask 077`), keeping plaintext `.env` and `age` private keys off Git history and target servers.

---

## ADR-003: Zero-Browser Thin-Container Asset Rendering (<150 MB RAM, No GPU)

### Decision
Forbid headless Chromium (`Playwright`, `Puppeteer`, `mermaid-cli`) and local PyTorch/diffusion pipelines in v1.0:
- **X code cards:** Rendered deterministically in pure Python via `Pygments` (`ImageFormatter`) + `Pillow`.
- **X architecture diagrams:** Rendered via lightweight `httpx` requests to configurable `mermaid.ink` / Kroki endpoints, with automatic fallback to saving raw `.mmd` source when offline.
- **Instagram Reels:** Abstracted behind `MediaEngineInterface` (`ComfyStubEngine` in v1.0 emits 9:16 ComfyUI JSON payloads; Phase 2 remote serverless GPU ComfyUI plugs in without altering ADK orchestration).

---

## ADR-004: ADK `output_schema` vs `tools` Isolation & Deterministic `BaseAgent`s

### Decision
- Never attach both `output_schema` and `tools` to the same `LlmAgent` (ADK/Gemini restricts tool calling alongside enforced structured output schemas).
- Use deterministic `BaseAgent` subclasses (`RepoIngestorAgent`, `MediaProductionAgent`, `DeterministicSecurityAgent`) for non-LLM I/O, rendering, and regex/entropy scanning to eliminate unnecessary token burn and schema/tool conflicts.
- Inject runtime language, brand voice, model IDs, and `thinking_level` dynamically via `InstructionProvider` callables and `before_model_callback`, reading `config/runtime_config.yaml` fresh on every turn without caching.
