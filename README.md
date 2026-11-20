# socialMedia-agent-mesh (v1.0)

Autonomous, thin-container multi-agent technical content pipeline built with **Python 3.12+** and the official **Google Agent Development Kit (`google-adk`)**.

Given a GitHub repository URL or local directory path, `socialMedia-agent-mesh`:
1. **Deterministically ingests** the codebase (excluding `.env*`, keys, lockfiles, and binaries) within a strict character budget.
2. **Synthesizes** a deep engineering master article (`TechWriterAgent`, `thinking_level="high"`).
3. **Adapts in parallel** for **LinkedIn**, **X (Twitter)**, and **Instagram Reels**.
4. **Deterministically renders** dark-mode X code snippet PNG cards (`Pygments` + `Pillow`), X Mermaid architecture diagrams via `mermaid.ink` / Kroki (with `.mmd` fallback), and a Phase 2 ComfyUI workflow JSON payload (`ComfyStubEngine`)—requiring **no GPU, no Chromium/Playwright, and <150 MB RAM**.
5. **Audits and irons** every draft via `QARefinementLoop` (`DeterministicSecurityAgent` + `FinalIronerAuditor` + `RevisionAgent`) to catch secret/private-IP leaks, banned hype terms, and character limits.
6. **Publishes sequentially** (`LinkedIn -> X -> Instagram`) behind a runtime-toggleable Human-in-the-Loop confirmation gate.

---

## Documentation

- [Architecture Specification & Engineering Guide](docs/architecture.md) — C4 diagrams, ADK role/invariant matrix, `session.state` contracts, and Phase 2 `MediaEngineInterface` hook.
- [Deployment & GitOps Guide](docs/deployment.md) — Dual-repo GitOps workflow, SOPS + `age` secret delivery, zero-restart `sync-config`, and container/GHCR hardening.
- [Architectural Decision Records (ADRs)](docs/architectural_decisions.md) — Rationale for the `src/social_media_mesh/` layout, independent sibling repos, thin rendering, and ADK `output_schema` isolation.

---

## ADK Orchestration Topology

```text
SocialMediaPipeline (SequentialAgent -> `root_agent`)
 ├── 1. RepoIngestorAgent      (BaseAgent — deterministic, 0 LLM tokens)
 ├── 2. TechWriterAgent        (LlmAgent — thinking_level="high", output_schema=MasterArticleSchema)
 ├── 3. ContentAdaptationStage (ParallelAgent)
 │     ├── LinkedInEditor      (LlmAgent — thinking_level="low", output_schema=LinkedInPostSchema)
 │     ├── XThreadEditor       (LlmAgent — thinking_level="low", output_schema=XThreadSchema)
 │     └── IGDirector          (LlmAgent — thinking_level="low", output_schema=IGReelScriptSchema)
 ├── 4. MediaProductionAgent   (BaseAgent — Pygments/Pillow + mermaid.ink/Kroki + ComfyStubEngine)
 ├── 5. QARefinementLoop       (LoopAgent, max_iterations=3)
 │     ├── DeterministicSecurityAgent (BaseAgent — RFC1918 IPs, secret patterns, emails, char limits)
 │     ├── FinalIronerAuditor         (LlmAgent — tools only: approve_and_exit_loop, record_qa_feedback)
 │     └── RevisionAgent              (LlmAgent — tools only: schema-validated state updates)
 └── 6. PublishingHouse        (LlmAgent — tool only: publish_campaign with HITL gate)
```

---

## Quickstart

### 1. Install Dependencies (`uv` or `pip`)

Using `uv`:
```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"
```

Using standard `pip`:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
```

### 2. Configure Secrets & Runtime YAML

Copy the tracked examples into your local gitignored config files:
```bash
cp .env.example .env
cp config/runtime_config.example.yaml config/runtime_config.yaml
```

Edit `.env` and fill in your credentials (`GEMINI_API_KEY`, and optionally `PUBLISHER_API_KEY` / `PUBLISHER_BASE_URL` if publishing via Postiz):
```dotenv
GEMINI_API_KEY=YOUR_GEMINI_API_KEY_HERE
PUBLISHER_API_KEY=YOUR_PUBLISHER_API_KEY_HERE
PUBLISHER_BASE_URL=https://postiz.example.com/api/public/v1
```

Edit `config/runtime_config.yaml` to set `content_language` (`"en"`, `"tr"`, etc.), `brand_voice`, `default_model` (`gemini-4-hydrogen`), `custom_sensitive_terms`, `char_limits`, and `content_strategy` (storytelling presets and agency pacing targets).

---

## Running Locally with Google ADK

### Option A: ADK Web UI (Recommended for HITL Approval & Artifact Preview)
Launch from the repository root pointing ADK at `src/` (see [docs/architectural_decisions.md](docs/architectural_decisions.md) for why `src/social_media_mesh/` is structured this way):
```bash
adk web src
```
Open the local URL printed by ADK, select `social_media_mesh`, and send a prompt with optional inline `story mode` and focus brief overrides:
> `https://github.com/example-org/sample-project`
> `https://github.com/example-org/sample-project | story mode: hero_story | odak: filter collision lesson`

Available hot-reloaded `story_modes` presets: `hero_story` (default), `builder_log`, `lessons_learned`, `contrarian_hook`, `deep_dive` (or pass any custom mode description).

Rendered X code cards (`x_code_*.png`), architecture diagrams (`x_architecture.png`), ComfyUI JSON (`ig_comfy_payload.json`), and published `campaign_preview.md` + `campaign_manifest.json` are automatically saved to the ADK Web UI **Artifacts** tab so you can inspect visuals directly in the browser before clicking **Approve**.

### Option B: ADK CLI Runner
```bash
adk run src/social_media_mesh
```

---

## Hot-Reloading Runtime Behavior (Zero Restart Required)

`src/social_media_mesh/settings.py` reads `config/runtime_config.yaml` fresh from disk on every pipeline stage and tool call (`load_runtime_config()` has no stale cache).

### Toggle Human-in-the-Loop Approval (`auto_approval: false -> true`)
While `adk web src` or the Docker container is running, edit `config/runtime_config.yaml`:
```yaml
# Pause at PublishingHouse via ADK request_confirmation:
auto_approval: false

# Or skip confirmation prompt and publish automatically once QA approves:
auto_approval: true
```
The next run immediately picks up the new setting without restarting the server.

### Switch Publisher Mode (`publisher_mode: dry_run -> postiz`)
1. Verify `PUBLISHER_API_KEY` and `PUBLISHER_BASE_URL` are set in `.env`.
2. Optionally set channel IDs under `postiz.integration_ids` in `config/runtime_config.yaml` (or leave empty to auto-discover from `GET /integrations`).
3. Change `publisher_mode` in `config/runtime_config.yaml`:
   ```yaml
   publisher_mode: "postiz"
   ```
   - `dry_run` (default): writes `campaign_preview.md`, `campaign_manifest.json`, rendered PNGs, and `ig_comfy_payload.json` into `outputs/<timestamp>_<project>/`.
   - `postiz`: uploads X code/diagram PNGs and submits posts sequentially (`LinkedIn -> X -> Instagram`) via the Postiz Public API (`v1`).

---

## Running Deterministic Unit Tests (Zero API Cost)

All repository packing, secret/IP scanning, hot-reload YAML tests, Pygments/Pillow rendering, Mermaid offline fallback, ComfyUI stub generation, QA schema validation, HITL confirmation gating, and ADK topology checks run offline without calling Gemini:

```bash
pytest -v
```

---

## Thin-Container Docker Deployment

The `Dockerfile` builds on `python:3.12-slim` with `git` and `fonts-dejavu-core`, runs as non-root user `appuser`, persists ADK SQLite sessions and `FileArtifactService` artifacts in `./data:/app/data` (with automatic `storage:` self-pruning retention in `runtime_config.yaml`), mounts `./config` and `./outputs`, and exposes `adk web` on port `8000`:

```bash
docker compose up --build -d
```

---

## Phase 2 Roadmap Hook: Serverless ComfyUI Video Rendering

Instagram Reel generation is abstracted behind `MediaEngineInterface` in [`src/social_media_mesh/tools/media_engine.py`](src/social_media_mesh/tools/media_engine.py):

```python
class MediaEngineInterface(ABC):
    @abstractmethod
    def generate_reel_assets(
        self,
        script: IGReelScriptSchema,
        output_dir: Path,
        project_name: str,
    ) -> Path:
        ...
```

- **v1.0 (`media_engine_mode: "comfy_stub"`):** `ComfyStubEngine` emits a 9:16 (`1080x1920`) ComfyUI API graph populated from `IGReelScriptSchema.comfy_background_prompt` into `ig_comfy_payload.json`.
- **Phase 2 (`media_engine_mode: "comfy_remote"`):** Implement a `RemoteComfyEngine(MediaEngineInterface)` subclass that submits the workflow graph to a remote serverless GPU ComfyUI endpoint, polls completion, downloads the rendered `.mp4`, and registers it inside `create_media_engine()`—requiring zero changes to `MediaProductionAgent` or any ADK orchestration code.
