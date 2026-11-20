# Architecture Specification & Engineering Guide (`v1.0`)
*Autonomous Multi-Agent Content Pipeline (`socialMedia-agent-mesh`)*

> [!IMPORTANT]
> **Public-Safe Specification:** All configuration examples, network endpoints, and credentials referenced here use RFC 5737 documentation addresses (`192.0.2.x`, `198.51.100.x`, `203.0.113.x`), `example.com` hosts, and explicit placeholders. Real secrets and private host coordinates live solely in the separate `.env`, `config/runtime_config.yaml`, and private GitOps repository.

---

## 1. System Overview & Context (C4 Level 1)

`socialMedia-agent-mesh` transforms a target Git repository URL or local project directory into a verified, multi-platform technical campaign (**Master Article**, **LinkedIn**, **X Thread + Code Cards + Architecture Diagram**, and **Instagram Reel Script + Phase 2 ComfyUI Payload**). It runs on **Python 3.12+** and the official **Google Agent Development Kit (`google-adk`)** inside a thin, GPU-free container (`<150 MB` application RSS target).

```mermaid
flowchart TD
    Operator["Engineer / Operator<br/>(ADK Web UI / CLI)"] -->|"Prompt with repo URL or path<br/>+ HITL Approval"| Mesh["SocialMediaPipeline Container<br/>Python 3.12+ · google-adk · non-root appuser"]

    Mesh -->|"Shallow git clone or local walk<br/>(secrets, lockfiles & binaries excluded)"| TargetRepo["Target GitHub Repo / Local Directory"]
    Mesh -->|"Reasoning & Structured Output<br/>(gemini-4-hydrogen)"| Gemini["Google Gemini API"]
    Mesh -->|"HTTPS GET/POST<br/>(automatic .mmd fallback if offline)"| MermaidAPI["mermaid.ink / Kroki Renderer"]
    Mesh -->|"REST API v1 (optional postiz mode)"| Postiz["Postiz Social Scheduler"]
    Mesh -->|"campaign_preview.md + PNGs + JSON<br/>(default dry_run mode)"| Outputs[("outputs/<timestamp>_<project>/")]
    Mesh -.->|"Phase 2 MediaEngineInterface hook"| Comfy["Remote Serverless ComfyUI (Phase 2)"]
```

---

## 2. ADK Orchestration Topology (C4 Level 2)

The entrypoint [`src/social_media_mesh/agent.py`](../src/social_media_mesh/agent.py) exposes `root_agent` as a 6-stage `SequentialAgent` (`SocialMediaPipeline`) discoverable by `adk web src` and `adk run src/social_media_mesh`.

```mermaid
flowchart TD
    Start(["User Prompt (Git URL or Local Path)"]) --> Stage1

    subgraph Stage1["1. Deterministic Ingestion"]
        Ingest["RepoIngestorAgent<br/>(BaseAgent · 0 LLM tokens)"]
    end

    Stage1 -->|"state['repo_context'], state['project_name']"| Stage2

    subgraph Stage2["2. Deep Technical Synthesis"]
        Writer["TechWriterAgent<br/>(LlmAgent · thinking_level='high' · output_schema=MasterArticleSchema)"]
    end

    Stage2 -->|"state['master_article']"| Stage3

    subgraph Stage3["3. ContentAdaptationStage (ParallelAgent)"]
        LI["LinkedInEditor<br/>(thinking_level='low')"]
        XT["XThreadEditor<br/>(thinking_level='low')"]
        IG["IGDirector<br/>(thinking_level='low')"]
    end

    Stage3 -->|"linkedin_draft, x_draft, ig_script"| Stage4

    subgraph Stage4["4. Deterministic Asset Rendering"]
        Media["MediaProductionAgent<br/>(BaseAgent · Pygments/Pillow + mermaid.ink/Kroki + ComfyStubEngine)"]
    end

    Stage4 -->|"state['media_bundle']"| Stage5

    subgraph Stage5["5. QARefinementLoop (LoopAgent · max_iterations=3)"]
        direction TB
        Sec["DeterministicSecurityAgent<br/>(BaseAgent · RFC1918 IPs, secrets, emails, char limits)"]
        Aud["FinalIronerAuditor<br/>(LlmAgent · tools: approve_and_exit_loop, record_qa_feedback)"]
        Rev["RevisionAgent<br/>(LlmAgent · tools: update_linkedin_draft, update_x_draft, update_ig_script)"]
        Sec --> Aud
        Aud -->|"Issues found -> qa_feedback"| Rev
        Rev -->|"Next loop iteration"| Sec
    end

    Aud -->|"Clean & security passed -> escalate=True"| Stage6

    subgraph Stage6["6. Sequential Publication & HITL Gate"]
        Pub["PublishingHouse<br/>(LlmAgent · tool: publish_campaign)"]
    end
```

### Agent Role & ADK Invariant Matrix

Google ADK / Gemini restricts tool calling when `output_schema` is enforced on the same `LlmAgent`. Every agent in this mesh strictly respects that separation:

| Stage | Agent Name | ADK Type | Config Role | Default `thinking_level` | `output_schema` | `tools` | State Written |
|---|---|---|---|---|---|---|---|
| 1 | `RepoIngestorAgent` | `BaseAgent` | — | — | None | None | `repo_source`, `project_name`, `repo_context`, `story_mode`, `user_brief` |
| 2 | `TechWriterAgent` | `LlmAgent` | `tech_writer` | `high` | `MasterArticleSchema` | **None** | `master_article` |
| 3a | `LinkedInEditor` | `LlmAgent` | `linkedin_editor` | `low` | `LinkedInPostSchema` | **None** | `linkedin_draft` |
| 3b | `XThreadEditor` | `LlmAgent` | `x_thread_editor` | `low` | `XThreadSchema` | **None** | `x_draft` |
| 3c | `IGDirector` | `LlmAgent` | `ig_director` | `low` | `IGReelScriptSchema` | **None** | `ig_script` |
| 4 | `MediaProductionAgent` | `BaseAgent` | — | — | None | None | `media_bundle` (+ ADK Artifacts) |
| 5a | `DeterministicSecurityAgent` | `BaseAgent` | — | — | None | None | `security_scan_report` |
| 5b | `FinalIronerAuditor` | `LlmAgent` | `final_ironer_auditor` | `low` | **None** | `approve_and_exit_loop`, `record_qa_feedback` | `qa_approved`, `qa_feedback` |
| 5c | `RevisionAgent` | `LlmAgent` | `revision_agent` | `low` | **None** | `update_linkedin_draft`, `update_x_draft`, `update_ig_script` | Flagged draft keys |
| 6 | `PublishingHouse` | `LlmAgent` | `publishing_house` | `low` | **None** | `publish_campaign` | `publish_result` |

---

## 3. Session State Contracts & Strategy Interfaces (C4 Level 3)

### `session.state` Data Flow

| Key | Producer | Pydantic v2 Contract (`schemas.py`) | Primary Consumers |
|---|---|---|---|
| `repo_source` | `RepoIngestorAgent` | `str` | Diagnostics |
| `story_mode` | `RepoIngestorAgent` | `str` (`hero_story`, `builder_log`, etc.) | All LLM editors & QA auditor |
| `user_brief` | `RepoIngestorAgent` | `str` (optional prompt focus) | All LLM editors & QA auditor |
| `project_name` | `RepoIngestorAgent` | `str` (sanitized slug) | `TechWriterAgent`, `MediaProductionAgent`, `PublishingHouse` |
| `repo_context` | `RepoIngestorAgent` | `str` (budgeted Markdown) | `TechWriterAgent` |
| `master_article` | `TechWriterAgent` | `MasterArticleSchema` | `LinkedInEditor`, `XThreadEditor`, `IGDirector`, `MediaProductionAgent`, `FinalIronerAuditor`, `DryRunPublisher` |
| `linkedin_draft` | `LinkedInEditor` / `RevisionAgent` | `LinkedInPostSchema` | `DeterministicSecurityAgent`, `FinalIronerAuditor`, `RevisionAgent`, `PublishingHouse` |
| `x_draft` | `XThreadEditor` / `RevisionAgent` | `XThreadSchema` | `MediaProductionAgent`, `DeterministicSecurityAgent`, `FinalIronerAuditor`, `RevisionAgent`, `PublishingHouse` |
| `ig_script` | `IGDirector` / `RevisionAgent` | `IGReelScriptSchema` | `MediaProductionAgent`, `DeterministicSecurityAgent`, `FinalIronerAuditor`, `RevisionAgent`, `PublishingHouse` |
| `media_bundle` | `MediaProductionAgent` | `MediaBundleSchema` | `PublishingHouse` |
| `security_scan_report` | `DeterministicSecurityAgent` | `SecurityScanReport` | `FinalIronerAuditor`, `approve_and_exit_loop` |
| `qa_feedback` | `FinalIronerAuditor` | `str` | `RevisionAgent` |
| `qa_approved` | `qa_tools.py` | `bool` | Run diagnostics |
| `publish_result` | `publish_campaign` | `dict` (ordered results & paths) | Final response |

### Pluggable Strategy Interfaces (`tools/media_engine.py`, `tools/publisher_engine.py`)

```mermaid
classDiagram
    class MediaEngineInterface {
        <<abstract>>
        +generate_reel_assets(script, output_dir, project_name) Path
    }
    class ComfyStubEngine {
        +build_workflow_payload(script, project_name) dict
        +generate_reel_assets(script, output_dir, project_name) Path
    }
    class RemoteComfyEngine_Phase2 {
        +generate_reel_assets(script, output_dir, project_name) Path
    }

    class PublisherInterface {
        <<abstract>>
        +publish_linkedin(campaign) dict
        +publish_x(campaign) dict
        +publish_instagram(campaign) dict
        +publish_all(campaign) dict
    }
    class DryRunPublisher {
        +publish_linkedin(campaign) dict
        +publish_x(campaign) dict
        +publish_instagram(campaign) dict
        +publish_all(campaign) dict
    }
    class PostizPublisher {
        +publish_linkedin(campaign) dict
        +publish_x(campaign) dict
        +publish_instagram(campaign) dict
    }

    MediaEngineInterface <|-- ComfyStubEngine
    MediaEngineInterface <|.. RemoteComfyEngine_Phase2 : "Phase 2 plug-in"
    PublisherInterface <|-- DryRunPublisher
    PublisherInterface <|-- PostizPublisher
```

`PublisherInterface.publish_all()` implements a template method guaranteeing strict sequential delivery order: **`LinkedIn -> X -> Instagram`**.

---

## 4. Configuration & Zero-Restart Hot-Reload Lifecycle

Configuration is split cleanly between **secrets** and **runtime policy** in [`src/social_media_mesh/settings.py`](../src/social_media_mesh/settings.py):

1. **`EnvSettings` (`pydantic-settings`):** Loads `GEMINI_API_KEY`, `PUBLISHER_API_KEY`, `PUBLISHER_BASE_URL`, and optional `RUNTIME_CONFIG_PATH` / `OUTPUT_BASE_DIR` overrides from `.env` or environment variables.
2. **`RuntimeConfig` (`load_runtime_config()`):** Reads `config/runtime_config.yaml` (falling back to `config/runtime_config.example.yaml` if absent) **fresh from disk on every call with zero caching**.

Every `LlmAgent` uses two runtime hooks defined in [`src/social_media_mesh/prompts.py`](../src/social_media_mesh/prompts.py):
- **`InstructionProvider` callables** (`build_*_instruction()`): Re-read `content_language`, `brand_voice`, `banned_hype_words`, `char_limits`, `content_strategy` (agency pacing targets, `perspective`, and `story_modes` presets), and `custom_sensitive_terms` on every turn and format `ctx.state` cleanly without brittle `{var}` template collisions.
- **`make_runtime_model_callback(role)` (`before_model_callback`)**: Re-reads `cfg.get_model(role)` and updates `llm_request.config.thinking_config` (`types.ThinkingConfig(thinking_level=...)`) in-place while preserving ADK's `response_schema` settings.

In addition, `MediaProductionAgent` (before HITL) and `publish_campaign` (on dry-run publication) save PNG code cards, Mermaid diagrams, ComfyUI JSON, `campaign_preview.md`, and `campaign_manifest.json` via ADK's `ArtifactService` so operators can preview visual assets directly in the ADK Web UI **Artifacts** tab.

---

## 5. Security & Privacy Defense-in-Depth

1. **Deterministic Ingestion Boundary (`repo_packer.py`):**
   - Strictly excludes `.git`, `node_modules`, `.venv`, `.env*`, key/certificate extensions (`*.pem`, `*.key`, `*.p12`, `*.crt`), local configs (`runtime_config.yaml`, `*.local.yaml`), lockfiles, databases (`*.db`, `*.sqlite*`), and binary files (extension filter + null-byte inspection + UTF-8 check).
   - Remote clones use `git clone --depth 1 --single-branch -- <url> <dest>` with `GIT_TERMINAL_PROMPT=0` inside an auto-cleaned `TemporaryDirectory`, preventing git option injection and leftover temp directories.
2. **Deterministic QA Gate (`security_scanner.py` + `qa_tools.py`):**
   - Scans all fields of `linkedin_draft`, `x_draft`, and `ig_script` for RFC1918 private IPv4 ranges (`10.x.x.x`, `172.16-31.x.x`, `192.168.x.x`), secret token prefixes, `.env` credential assignments, high-entropy auth tokens, emails, `custom_sensitive_terms`, and platform character budgets.
   - `approve_and_exit_loop()` refuses to set `tool_context.actions.escalate = True` unless `state["security_scan_report"]["passed"]` is explicitly `True`.
3. **Runtime-Toggleable Human-in-the-Loop Gate (`publish_campaign`):**

```mermaid
sequenceDiagram
    autonumber
    participant PubAgent as PublishingHouse
    participant Tool as publish_campaign
    participant Cfg as runtime_config.yaml
    participant User as Operator (ADK Web / CLI)
    participant Engine as PublisherInterface

    PubAgent->>Tool: invoke publish_campaign(tool_context)
    Tool->>Cfg: load_runtime_config() (fresh disk read)
    alt auto_approval == false and tool_confirmation is None
        Tool->>User: tool_context.request_confirmation(hint, payload)
        Note over Tool,User: ADK pauses invocation until user responds
        User-->>Tool: confirmed=true / confirmed=false
    end
    alt confirmed == true or auto_approval == true
        Tool->>Engine: publish_all() -> LinkedIn -> X -> Instagram
        Engine-->>Tool: ordered channel results
    else confirmed == false
        Tool-->>PubAgent: {status: "cancelled", published: false}
    end
```

---

## 6. Thin-Container Rendering & Phase 2 Extensibility

- **No Headless Browsers or Local GPUs:** Code snippet cards (`render_code_card_png`) use `Pygments` (`ImageFormatter`) + `Pillow` with system monospace fonts (`fonts-dejavu-core` in Docker). Architecture diagrams (`render_mermaid_diagram`) send one HTTP call via `httpx` to `mermaid.ink` or Kroki and fall back to writing `x_architecture.mmd` on timeout/offline error.
- **Phase 2 Serverless ComfyUI Hook:** To upgrade Instagram Reel rendering from v1.0 workflow JSON stubs (`ComfyStubEngine`) to rendered `.mp4` videos, implement a `RemoteComfyEngine(MediaEngineInterface)` class in `src/social_media_mesh/tools/media_engine.py`, register it for `media_engine_mode == "comfy_remote"` inside `create_media_engine()`, and keep all ADK agents untouched.
