# `social-media-agent-mesh` Engineering Handbook (`AGENTS.md`)
*Current Version: `v1.1.1` (Production Release) | Status: 37/37 offline tests passing; verified & running on live homelab LXC*

This document gives any new engineering or agent session complete context on architecture, invariants, module layout, verified SDK behavior, and next milestones—without exposing secrets or operational endpoints.

For deep design & GitOps details, see:
- [docs/architecture.md](docs/architecture.md)
- [docs/deployment.md](docs/deployment.md)
- [docs/architectural_decisions.md](docs/architectural_decisions.md)
- [docs/architectural_roadmap.md](docs/architectural_roadmap.md)

---

## 1. Non-Negotiable Engineering Guardrails

1. **Zero Hardcoded Secrets, Personal Paths, or LAN IPs (Public-Safe Repo):**
   - Never commit `.env`, `config/runtime_config.yaml`, `*.local.yaml`, `*.db`, `*.sqlite*`, `outputs/`, or `.agent_workspace/`.
   - Never use realistic API key prefixes or RFC1918 LAN IPs (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`) in code, tests, or documentation. Use explicit placeholders (`YOUR_..._HERE`) and RFC 5737 documentation IPs (`192.0.2.x`, `198.51.100.x`, `203.0.113.x`).
   - Operational secrets, target host coordinates, and live `runtime_config.yaml` live strictly in the separate private sibling repo (`social-media-agent-mesh-ops`).
2. **Standard Python `src/` Layout (`src/social_media_mesh/`):**
   - Source code lives under `src/social_media_mesh/` (ADR-001) so ADK Web UI exposes the app name `social_media_mesh` cleanly without `src` naming collisions.
   - `PROJECT_ROOT` in `src/social_media_mesh/settings.py` is `Path(__file__).resolve().parent.parent.parent`.
   - Always launch ADK against `src`: `adk web src` or `adk run src/social_media_mesh`.
3. **Thin Container Constraint (<150 MB RAM, No GPU):**
   - **FORBIDDEN in v0.1/v1.0:** Playwright, Puppeteer, Chromium, `mermaid-cli`, PyTorch, or local video diffusion pipelines.
   - Code cards use pure Python **`Pygments` (`ImageFormatter`) + `Pillow`**.
   - Mermaid diagrams use **`httpx` -> `mermaid.ink` / Kroki** with automatic `.mmd` fallback when offline.
4. **Google ADK `output_schema` vs `tools` Invariant:**
   - **NEVER combine `output_schema` and `tools` on the same `LlmAgent`.**
   - Deterministic steps (`RepoIngestorAgent`, `MediaProductionAgent`, `DeterministicSecurityAgent`) MUST remain `BaseAgent` subclasses (0 LLM tokens).
5. **Hot-Reload Policy (`load_runtime_config()`):**
   - Reads `config/runtime_config.yaml` fresh from disk on every run/turn with zero caching.
   - `InstructionProvider` callables (`prompts.py`) and `make_runtime_model_callback(role)` (`before_model_callback`) dynamically refresh `content_language`, `brand_voice`, `models`, `thinking_levels`, `char_limits`, `custom_sensitive_terms`, `auto_approval`, and `publisher_mode` without restart.
6. **Security & HITL Locks:**
   - `approve_and_exit_loop()` in `qa_tools.py` refuses escalation unless `state["security_scan_report"]["passed"]` is `True`.
   - `publish_campaign()` executes strictly sequentially (**LinkedIn -> X -> Instagram**) and pauses via `tool_context.request_confirmation()` whenever `auto_approval` is `false`.

---

## 2. 6-Stage ADK Topology & `session.state` Contract

```text
SocialMediaPipeline (SequentialAgent -> root_agent)
 ├── 1. RepoIngestorAgent      (BaseAgent -> writes repo_source, project_name, repo_context)
 ├── 2. TechWriterAgent        (LlmAgent, thinking_level="high", output_schema=MasterArticleSchema -> master_article)
 ├── 3. ContentAdaptationStage (ParallelAgent)
 │     ├── LinkedInEditor      (LlmAgent, thinking_level="low", output_schema=LinkedInPostSchema -> linkedin_draft)
 │     ├── XThreadEditor       (LlmAgent, thinking_level="low", output_schema=XThreadSchema -> x_draft)
 │     └── IGDirector          (LlmAgent, thinking_level="low", output_schema=IGReelScriptSchema -> ig_script)
 ├── 4. MediaProductionAgent   (BaseAgent -> writes media_bundle: MediaBundleSchema)
 ├── 5. QARefinementLoop       (LoopAgent, max_iterations=3)
 │     ├── DeterministicSecurityAgent (BaseAgent -> writes security_scan_report: SecurityScanReport)
 │     ├── FinalIronerAuditor         (LlmAgent, tools=[approve_and_exit_loop, record_qa_feedback])
 │     └── RevisionAgent              (LlmAgent, tools=[update_linkedin_draft, update_x_draft, update_ig_script])
 └── 6. PublishingHouse        (LlmAgent, tools=[publish_campaign] -> publish_result)
```

---

## 3. Repository Module Map

```text
social-media-agent-mesh/
├── pyproject.toml                       # Package metadata (version 0.1.0), where=["src"], pytest pythonpath=["src"]
├── Dockerfile                           # python:3.12-slim + git + fonts-dejavu-core, non-root appuser, `adk web ... /app/src`
├── docker-compose.yml                   # Local container definition (mounts ./config:ro & ./outputs:rw)
├── .github/workflows/ci.yml             # Verify (secret hygiene, pytest, AgentLoader) + linux/amd64 GHCR publish
├── config/runtime_config.example.yaml   # Hot-reloaded runtime config template
├── docs/
│   ├── architecture.md                  # C4 diagrams, ADK invariant matrix, state contracts & security flows
│   ├── deployment.md                    # Dual-repo GitOps, SOPS+age, sync-config & GHCR hardening
│   └── architectural_decisions.md       # ADR-001..004
├── src/social_media_mesh/
│   ├── __init__.py                      # Exports `agent` for ADK discovery
│   ├── agent.py                         # Exposes `root_agent` (`SocialMediaPipeline`)
│   ├── settings.py                      # `EnvSettings` (.env) + `load_runtime_config()` (fresh YAML read)
│   ├── schemas.py                       # 8 Pydantic v2 contracts + `CampaignBundle`
│   ├── prompts.py                       # `InstructionProvider` builders + `make_runtime_model_callback()`
│   ├── sub_agents/
│   │   ├── repo_ingestor_agent.py
│   │   ├── writer.py
│   │   ├── editors.py
│   │   ├── media_agent.py
│   │   ├── qa_loop.py
│   │   └── publisher.py
│   └── tools/
│       ├── repo_packer.py               # Shallow git clone / local walker with strict exclusions & char budget
│       ├── x_asset_renderer.py          # Pygments + Pillow code cards & mermaid.ink/Kroki HTTP renderer
│       ├── media_engine.py              # `MediaEngineInterface` + v1.0 `ComfyStubEngine`
│       ├── security_scanner.py          # RFC1918 IPs, token prefixes, .env leaks, entropy, emails, char limits
│       ├── qa_tools.py                  # `approve_and_exit_loop`, `record_qa_feedback`, schema-checked updaters
│       └── publisher_engine.py          # `PublisherInterface`, `DryRunPublisher`, `PostizPublisher`, `publish_campaign`
└── tests/                               # 18 deterministic offline tests (zero LLM API cost)
```

---

## 4. Verified Google ADK SDK Notes

- Tested locally with `google-adk` `2.15.0` and `google-genai` `2.34.0` on Python `3.14.6` (Docker targets `python:3.12-slim`).
- Callable `instruction(ctx: ReadonlyContext) -> str` bypasses ADK `{var}` state-substitution automatically (`canonical_instruction` returns `(text, True)`).
- `make_runtime_model_callback()` preserves existing `llm_request.config` (so ADK's `response_schema` from `output_schema` is never wiped) and mutates `llm_request.config.thinking_config` in place.
- `LoopAgent._run_async_impl` breaks out of the sub-agent loop immediately when `event.actions.escalate` is `True` (preventing `RevisionAgent` from running after approval).

---

## 5. Verification Commands

```bash
cd social-media-agent-mesh
.venv/bin/pytest -v
.venv/bin/python -c "from google.adk.cli.utils.agent_loader import AgentLoader; a = AgentLoader('src').load_agent('social_media_mesh'); print(a.name, [s.name for s in a.sub_agents])"
```

---

## 6. Current Milestone & Next Backlog

- **Completed (`v1.1.1`):**
  - Added deterministic `sanitize_social_autolinks()` in `tools/publisher_engine.py` applied in `PostizPublisher.publish_linkedin()` and `publish_x()`, inserting Zero-Width Space (`\u200B`) after dots in bare `identifier.tld` tokens so LinkedIn (`lnkd.in`) and X (`t.co`) do not convert code methods/filenames (e.g., `AbstractGatewayFilterFactory.name()`, `thermal_engine.py`) into shortlinks while preserving explicit `http(s)://` URLs and inline Markdown backticks.
  - `37/37` deterministic offline tests passing (`pytest -v`).
- **Completed (`v1.1.0`):**
  - Autonomous AI story mode selection (`default_story_mode: "auto"`): `TechWriterAgent` picks the best narrative mode (`selected_story_mode` + `story_mode_rationale`) from the catalog when omitted and propagates it consistently to all downstream agents.
  - Brief-aware smart repository packing (`repo_packer.py`): prioritizes `src/` code over `docs/`, `AGENTS.md`, and `tests/`, boosts Turkish + English keyword matches from `user_brief`, and raises `max_repo_chars` default to `360000`.
  - Clean multi-turn state isolation in `RepoIngestorAgent` (`story_mode`, `user_brief`, `target_channels` reset on fresh repo URL requests).
  - `35/35` deterministic offline tests passing (`pytest -v`).
- **Completed (`v1.0.0`):** Core pipeline, tools, ADK topology, `src/` layout refactor, Postiz draft integration, Method A link standard, Mermaid edge sanitization & `.mmd` skip logic, live LXC container deployment.
- **Next Steps:**
  1. **Scheduled Publishing:** When ready for timed auto-publishing, configure `post_type: "schedule"` + `scheduled_date` in `social-media-agent-mesh-ops/stacks/social-media-mesh/runtime_config.yaml` and run `just sync-config`.
  2. **Public Readiness Check:** Verify GHCR container package visibility remains **`Private`** (*"Inherit access from repository"* disabled) before switching `social-media-agent-mesh` to `Public`.
  3. **Phase 2 Video Engine:** Implement `RemoteComfyEngine(MediaEngineInterface)` in `tools/media_engine.py` for serverless GPU ComfyUI rendering.
