# Architectural Roadmap & Next-Generation Capabilities (`v1.1+`)
*Autonomous Multi-Agent Social Media Mesh (`social-media-agent-mesh`)*

> [!IMPORTANT]
> **Public-Safe Specification:** All endpoint references, configuration examples, and schedules use RFC 5737 documentation networks (`192.0.2.x`, `198.51.100.x`), placeholder credentials (`YOUR_API_KEY_HERE`), and generic repository names.

---

## Executive Summary & Vision

In its initial release (`v1.0.0`), `social-media-agent-mesh` operates as a high-fidelity **unidirectional broadcast engine**: it ingests code, synthesizes a Master Article, adapts multi-platform drafts, renders code and architecture assets deterministically, audits safety, and dispatches campaigns via Postiz or dry-run previews.

This roadmap outlines the evolution of the mesh from a static broadcaster into an **adaptive, closed-loop technical advocacy system**. It formalizes three architectural pillars for upcoming versions (`v1.1.0+`):

1. **Performance Feedback Loop (Adaptive Editorial Synthesis):** Real-time analytics ingestion to guide `LinkedInEditor` and `XThreadEditor` using historical engagement patterns.
2. **Slot-Aware Smart Scheduling (Queue Saturation Control):** Automated anti-flooding and calendar prime-time dispatch for high-frequency multi-repository releases.
3. **Reverse Feedback Loop (`CommunityListenerAgent`):** Automated extraction and triage of public community comments/critiques directly into project backlogs (`COMMUNITY_FEEDBACK.md`).

```mermaid
flowchart TD
    subgraph CoreLoop["1. Synthesis & Publishing (v1.0)"]
        Repo["Target Git Repository"] --> Ingest["RepoIngestorAgent"]
        Ingest --> Writer["TechWriterAgent"]
        Writer --> Editors["ContentAdaptationStage<br/>(LinkedIn & X Editors)"]
        Editors --> QA["QARefinementLoop"]
        QA --> Pub["PublishingHouse"]
    end

    subgraph FeedbackLoop["2. Analytics Feedback Loop (v1.1 - Pillar 1)"]
        Postiz["Postiz Social Gateway"] -->|"Historic Impressions, Likes, Reposts"| Analytics["AnalyticsIngestorAgent<br/>(MCP or REST)"]
        Analytics -->|"Editorial Success Patterns"| Editors
    end

    subgraph SchedulingLoop["3. Smart Scheduling (v1.1 - Pillar 2)"]
        Pub -->|"Target Platform Drafts"| Scheduler["SlotAwareScheduler"]
        Scheduler -->|"Calendar Spacing & Prime-Time Slots"| Postiz
    end

    subgraph ReverseLoop["4. Reverse Community Sensor (v1.2 - Pillar 3)"]
        Postiz -->|"Public Post Comments & Inquiries"| Listener["CommunityListenerAgent"]
        Listener -->|"Classified Feedback & Bug Triage"| Backlog["Target Project<br/>COMMUNITY_FEEDBACK.md"]
    end
```

---

## Pillar 1: Performance Feedback Loop & Adaptive Editorial Synthesis

### 1.1 Problem & Scenario
Technical audiences react differently across platforms:
- On LinkedIn, specific hooks (e.g., architectural post-mortems, benchmark charts) may outperform high-level summaries.
- On X, varying thread lengths, code snippet formats, or diagram-first openings can dramatically shift repost vs. bookmark ratios.

Without historical awareness, editors generate content in an open-loop vacuum, failing to capitalize on what has proven engaging for the specific engineer's audience.

### 1.2 Architectural Trade-Off Analysis: MCP vs. Deterministic REST Client

| Factor | Option A: In-Agent MCP Tool Calling | Option B: Deterministic `AnalyticsIngestorAgent` (Recommended) |
| :--- | :--- | :--- |
| **ADK Rule Compliance** | Conflicts with strict `output_schema` enforcement on `LlmAgent`s (ADR-004). | Fully compliant: non-LLM `BaseAgent` fetches data before LLM runs. |
| **Token Cost & Latency** | High: LLMs repeatedly call MCP tools on every generation turn. | Zero extra LLM calls: deterministic batch fetch during ingestion. |
| **Network & Offline Resilience** | Fragile: pipeline blocks if Postiz MCP server is unreachable. | Robust: falls back to local cached metrics (`analytics_cache.json`) gracefully. |
| **Editorial Guidance** | Unstructured: LLM receives raw JSON and must infer patterns. | Structured: analytics are pre-computed into clear heuristic guidelines. |

### 1.3 Topology & State Flow

A lightweight `AnalyticsIngestorAgent` runs immediately after `RepoIngestorAgent` (or within Stage 1) to populate `state["performance_context"]`:

```mermaid
flowchart LR
    Start(["Pipeline Run"]) --> RepoIngest["RepoIngestorAgent"]
    RepoIngest --> AnalyticsIngest["AnalyticsIngestorAgent<br/>(BaseAgent)"]
    AnalyticsIngest -->|"Query Postiz (MCP / REST) or Cache"| PostizAnalytics[("Postiz Analytics Store")]
    AnalyticsIngest -->|"state['performance_insights']"| TechWriter["TechWriterAgent"]
    TechWriter --> LinkedInEd["LinkedInEditor"]
    TechWriter --> XThreadEd["XThreadEditor"]
```

### 1.4 State Schema Additions

```python
class PostPerformanceMetrics(BaseModel):
    post_id: str
    platform: Literal["linkedin", "twitter", "instagram"]
    impressions: int
    engagements: int
    engagement_rate: float
    hook_style: str  # e.g., "problem_solution", "benchmark_reveal", "adverse_failure"
    char_count: int
    has_code_card: bool
    has_architecture_diagram: bool

class EditorialSuccessPatterns(BaseModel):
    recommended_linkedin_tone: str
    recommended_x_thread_length: int
    top_performing_hook_styles: list[str]
    best_media_format: Literal["code_card", "diagram", "carousel"]
    sample_high_engagement_posts: list[str]
```

### 1.5 Prompt Injection Strategy
The dynamic `InstructionProvider` for `LinkedInEditor` and `XThreadEditor` injects these patterns into the model system instructions:

```text
HISTORICAL PERFORMANCE GUIDANCE:
- Top performing LinkedIn tone: Direct engineering post-mortem with quantifiable metrics.
- Recommended X thread length: 5-7 tweets; posts featuring a Kroki architecture diagram in Tweet #1 achieve +48% bookmark rates.
- Emulate the structural pacing of previous top-performing campaign: "{sample_hook_text}"
```

---

## Pillar 2: Slot-Aware Smart Scheduling & Queue Saturation Control

### 2.1 Problem & Scenario
When an engineer ships features or updates across multiple repositories over a single weekend (e.g., updating both an agent framework and a launcher app), triggering the pipeline sequentially would publish 3-4 intensive technical threads on the same Sunday afternoon. This causes:
- **Audience Fatigue:** Followers are overwhelmed by multiple deep-dive technical threads in succession.
- **Feed Cannibalization:** Social network algorithms penalize accounts publishing multiple long-form threads within hours.

### 2.2 Scheduling Architecture

The `SlotAwareScheduler` serves as an intelligent pacing barrier integrated into `Stage 6: PublishingHouse`:

```mermaid
flowchart TD
    Pub["PublishingHouse<br/>(Final Campaign Ready)"] --> Scheduler["SlotAwareScheduler Engine"]

    Scheduler --> CheckCal{"Query Postiz Queue<br/>GET /api/v1/posts/scheduled"}
    CheckCal --> QuerySlots["Read Configured Prime-Time Slots<br/>runtime_config.yaml"]

    QuerySlots --> ConflictCheck{"Is Target Slot Occupied<br/>or < Min Interval?"}
    ConflictCheck -->|"Yes (Collision / Saturation)"| AdvanceSlot["Calculate Next Prime-Time Slot<br/>(e.g., +24h to +48h Window)"]
    AdvanceSlot --> ConflictCheck
    ConflictCheck -->|"No (Slot Clear)"| AssignSlot["Set scheduled_at Timestamp"]

    AssignSlot --> Dispatch["PostizClient.schedule_post(...)"]
```

### 2.3 Configuration Specification (`runtime_config.yaml`)

```yaml
scheduling:
  enabled: true
  mode: "smart_slot" # Options: immediate, smart_slot, manual_queue
  min_interval_hours: 24 # Minimum spacing between any two campaigns
  platforms:
    linkedin:
      prime_time_slots_utc:
        - day: "Tuesday"
          time: "07:30"
        - day: "Thursday"
          time: "13:00"
    twitter:
      prime_time_slots_utc:
        - day: "Monday"
          time: "14:00"
        - day: "Wednesday"
          time: "15:30"
        - day: "Friday"
          time: "11:00"
    instagram:
      prime_time_slots_utc:
        - day: "Sunday"
          time: "18:00"
        - day: "Wednesday"
          time: "19:30"
```

### 2.4 Smart Collision Resolution Algorithm
1. **Queue Inspection:** Fetch all active scheduled items from Postiz via REST or MCP (`get_scheduled_posts`).
2. **Buffer Enforcement:** If another campaign is scheduled within `min_interval_hours` (e.g., 24 hours), mark that time window as `LOCKED`.
3. **Prime-Time Mapping:** Iterate through configured `prime_time_slots_utc` starting from `now()`.
4. **First Available Slot:** Assign the earliest valid, non-locked prime-time slot to the campaign draft.
5. **Operator Visibility:** The HITL approval preview displays exact scheduled dates/times per platform:
   ```text
   [SCHEDULED DISPATCH PREVIEW]
   - LinkedIn: 2026-11-24 07:30 UTC (Tuesday Prime Time)
   - X Thread: 2026-11-25 15:30 UTC (Wednesday Prime Time)
   - Reason: Spaced 24h apart to prevent weekend feed saturation.
   ```

---

## Pillar 3: Reverse Feedback Loop (`CommunityListenerAgent`)

### 3.1 Problem & Scenario
Technical social media campaigns generate valuable developer interactions:
- Bug reports ("Fails on Python 3.12 with error X...")
- Configuration friction ("Docker compose fails when port 8080 is bound...")
- Feature ideas ("Does this support Kroki offline rendering?")

Currently, these insights remain trapped in social media comment threads. The project aims to turn social media from a promotional loudspeaker into an **automated bidirectional telemetry sensor** for the underlying software repository.

### 3.2 Operational Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Cron as GitOps Cron / CLI Trigger
    participant CLA as CommunityListenerAgent
    participant Postiz as Postiz Gateway (MCP / REST)
    participant Gemini as Gemini 2.5 Flash
    participant Repo as Target Project Repository

    Cron->>CLA: Run periodic check (e.g., daily / on-demand)
    CLA->>Postiz: Fetch recent comments for project campaigns
    Postiz-->>CLA: Return raw comment threads & user handles
    CLA->>Gemini: Filter noise, categorize & extract technical actionable items
    Gemini-->>CLA: Structured Triage (Bugs, Enhancements, Setup Issues)
    CLA->>Repo: Read / Update COMMUNITY_FEEDBACK.md
    Note over Repo: Synthesizes new feedback into active backlog items
```

### 3.3 Triage Classification Schema

Every fetched comment is evaluated through a strict classification taxonomy:

```python
class FeedbackCategory(str, Enum):
    BUG_REPORT = "BUG_REPORT"
    SETUP_FRICTION = "SETUP_FRICTION"
    FEATURE_REQUEST = "FEATURE_REQUEST"
    ARCHITECTURE_CRITIQUE = "ARCHITECTURE_CRITIQUE"
    GENERAL_INQUIRY = "GENERAL_INQUIRY"
    NOISE_OR_SPAM = "NOISE_OR_SPAM"

class CommunityFeedbackItem(BaseModel):
    category: FeedbackCategory
    source_platform: Literal["linkedin", "twitter"]
    author_handle: str
    original_comment: str
    reproducibility_notes: Optional[str]
    suggested_action: str
    sentiment: Literal["constructive", "frustrated", "positive", "critical"]
```

### 3.4 Target Project Artifact (`COMMUNITY_FEEDBACK.md`)

When actionable feedback is parsed, `CommunityListenerAgent` creates or appends to `COMMUNITY_FEEDBACK.md` located directly in the root of the audited repository:

```markdown
# Community Feedback & Field Telemetry

*Automated aggregation from social media releases via `CommunityListenerAgent`.*
*Last updated: 2026-11-22*

---

## 🚨 Potential Bugs & Setup Friction
- **Issue:** Container startup fails if `POSTIZ_URL` lacks trailing slash.
  - **Source:** X Thread (by `@dev_engineer`)
  - **Comment:** *"Failed with 404 when configuring local postiz instance, missing slash."*
  - **Action:** Add URL trailing-slash normalization in `postiz_client.py`.

## 💡 Feature Requests & Architectural Inquiries
- **Request:** Support for local Ollama fallback when Gemini API quotas are exhausted.
  - **Source:** LinkedIn (by `TechLead_User`)
  - **Action:** Evaluate `LiteLLM` or local model abstraction in `BaseAgent`.

---
*Note: Run `just sync-feedback` to refresh or mark resolved items.*
```

---

## Implementation Roadmap & Release Phasing

```mermaid
flowchart LR
    v1_0["v1.0.0 (Current)<br/>Unidirectional Pipeline<br/>Master Article + Visual Assets<br/>Dry-Run & Basic Postiz"]
    v1_1["v1.1.0 (Q1)<br/>Pillar 1: Analytics Feedback<br/>Pillar 2: Slot-Aware Scheduling<br/>Local Analytics Cache"]
    v1_2["v1.2.0 (Q2)<br/>Pillar 3: CommunityListenerAgent<br/>COMMUNITY_FEEDBACK.md Sensor<br/>Optional GitHub Issue Sync"]

    v1_0 --> v1_1
    v1_1 --> v1_2
```

### Milestone Matrix

| Version | Scope / Deliverable | Core Agents Involved | Invariants & Security |
| :--- | :--- | :--- | :--- |
| **`v1.0.0`** | Base Pipeline (Ingestion, Synthesis, Code Cards, Diagrams, Safety, Publishing/Dry-Run) | `RepoIngestor`, `TechWriter`, `LinkedInEditor`, `XThreadEditor`, `MediaProduction`, `Security`, `PublishingHouse` | Zero secrets, zero LAN IPs, RFC 5737, deterministic rendering. |
| **`v1.1.0`** | **Pillars 1 & 2:** `AnalyticsIngestorAgent`, `SlotAwareScheduler`, `runtime_config.yaml` scheduling section, Postiz analytics caching. | `AnalyticsIngestorAgent`, `SlotAwareScheduler`, updated `PublishingHouse` | Offline fallback on metrics failure; `output_schema` isolated from tool execution. |
| **`v1.2.0`** | **Pillar 3:** `CommunityListenerAgent`, feedback classification schema, automatic `COMMUNITY_FEEDBACK.md` generation. | Standalone `CommunityListenerAgent` (subagent / standalone workflow) | PII filtering (strip user emails/IPs before writing feedback to repo). |

---

## Architectural Invariants Maintained

All three roadmap pillars strictly adhere to the project's established design decisions:
1. **ADR-001 (Standard `src/` Layout):** All new agent modules reside under `src/social_media_mesh/sub_agents/` and expose discoverable entrypoints.
2. **ADR-002 (Dual Sibling Repositories):** Production schedules, actual Postiz tokens, and target host URLs remain isolated in `social-media-agent-mesh-ops`.
3. **ADR-003 (Thin Container Footprint):** Scheduling and feedback parsing use pure Python / lightweight HTTP clients without headless browser dependencies.
4. **ADR-004 (Schema vs. Tool Isolation):** Analytics collection and comment fetching are performed by deterministic agents or dedicated single-purpose tools, preventing conflicting constraints on LLM generation schemas.
