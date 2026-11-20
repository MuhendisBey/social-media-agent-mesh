# Deployment & GitOps Architecture (`socialMedia-agent-mesh` v1.0)

> [!IMPORTANT]
> **Strict Secret Hygiene:** This public-ready repository NEVER stores real LAN IP addresses, `.env` files, `config/runtime_config.yaml`, SSH keys, or `age` keys. All network examples below use RFC 5737 documentation IP addresses (`192.0.2.x`) and placeholder owner names (`<owner>`).

---

## 1. Dual-Repository GitOps Separation Model

To keep application source code open-source (**MIT**) while isolating private operational topology, runtime policy, and encrypted API credentials, deployment uses two **independent sibling Git repositories** inside a non-Git umbrella directory:

| Repository | License & Visibility | Contents & Responsibility |
|---|---|---|
| **`<owner>/social-media-agent-mesh`** *(this repo)* | MIT · Public-ready | ADK agent pipeline (`src/social_media_mesh/`), unit tests (`tests/`), `Dockerfile`, `.dockerignore`, example configs, and CI/CD workflow ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)). |
| **`<owner>/social-media-agent-mesh-ops`** *(sibling repo)* | Proprietary · **Private Only** | Production `compose.yaml`, pinned `version.env`, real `runtime_config.yaml`, **SOPS + age** encrypted credentials (`secrets.env.sops`), `deploy.local.env.example`, and `justfile` deployment recipes. |

### Why Sibling Repos Instead of Git Submodules?
- **Zero history leakage:** Application code starts clean with zero real IPs or operational configs, allowing `Public` release without `git filter-repo`.
- **No submodule friction:** Independent repos avoid `detached HEAD` states and `.gitmodules` references leaking the private ops repository URL.

---

## 2. End-to-End CI/CD & Push-GitOps Topology

```mermaid
flowchart LR
    Dev["Workstation<br/>(social-media-agent-mesh + private -ops)"]
    GHCode["GitHub App Repo<br/>(social-media-agent-mesh)"]
    CI["GitHub Actions CI<br/>1. Secret hygiene + pytest + AgentLoader check<br/>2. Build linux/amd64 image"]
    GHCR["GitHub Container Registry<br/>ghcr.io/<owner>/social-media-agent-mesh<br/>(PRIVATE Package)"]
    GHOps["Private Ops Repo<br/>(social-media-agent-mesh-ops)"]
    Host["Homelab Docker Host<br/>/opt/stacks/social-media-mesh<br/>Non-root appuser · 512m mem_limit"]

    Dev -->|"git push main / v1.0.0"| GHCode
    GHCode --> CI
    CI -->|"GITHUB_TOKEN (packages:write)"| GHCR
    Dev -->|"git push"| GHOps
    Dev -->|"just deploy<br/>rsync manifests + sops -d -> SSH .env (0600)"| Host
    Host -->|"docker compose pull (read:packages PAT)"| GHCR
```

---

## 3. Declarative Private Ops Layout & Workflows

Inside the sibling private ops repository (`social-media-agent-mesh-ops/`):

```text
social-media-agent-mesh-ops/
├── LICENSE                         # Proprietary — All Rights Reserved
├── .gitignore                      # Blocks .env, deploy.local.env, *.decrypted, keys, outputs/
├── .sops.yaml                      # Maps stacks/.*\.env\.sops$ to operator age public key
├── deploy.local.env.example        # Template for real SSH target (gitignored deploy.local.env)
├── justfile                        # Operational CLI (deploy, sync-config, rollback, edit-secrets)
└── stacks/
    └── social-media-mesh/
        ├── compose.yaml            # Pulls pinned GHCR tag, mounts runtime_config.yaml (:ro), outputs/, & data/
        ├── version.env             # Pinned IMAGE_TAG, APP_PORT, GHCR_OWNER
        ├── runtime_config.yaml     # Live hot-reloaded agent, publisher, and storage retention policy
        └── secrets.env.sops        # SOPS + age encrypted GEMINI_API_KEY & Postiz credentials
```

### Initial Deployment (`just deploy`)

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator / justfile
    participant SOPS as Local SOPS + age key
    participant Host as Target Host (SSH deploy@192.0.2.10)
    participant GHCR as Private GHCR

    Op->>Op: Optionally update IMAGE_TAG in version.env
    Op->>Host: rsync compose.yaml, runtime_config.yaml, version.env -> /opt/stacks/social-media-mesh/
    Op->>SOPS: sops -d stacks/social-media-mesh/secrets.env.sops
    SOPS-->>Host: Stream decrypted .env over SSH ("umask 077; cat > .env")
    Note over Op,Host: Plaintext .env never lands in Git or ops workstation files
    Op->>Host: docker compose --env-file version.env pull
    Host->>GHCR: Pull pinned linux/amd64 image
    Op->>Host: docker compose --env-file version.env up -d --remove-orphans
    Op->>Host: Poll http://127.0.0.1:8000/ until healthy
```

### Zero-Restart Config Hot-Reload (`just sync-config`)
Because `load_runtime_config()` reads `/app/config/runtime_config.yaml` fresh on every run, toggling `auto_approval: false -> true`, `publisher_mode: dry_run -> postiz`, or `content_language` requires **no container restart**:

```bash
cd social-media-agent-mesh-ops
# Edit stacks/social-media-mesh/runtime_config.yaml, then sync:
just sync-config
```

### Immutable Release Rollback (`just rollback <tag>`)
`version.env` pins immutable tags (`v1.0.0` or `sha-<7char>`). Rolling back to a known-good image requires one command:

```bash
just rollback v1.0.0
```

---

## 4. Container, Network & GHCR Hardening

1. **Non-Root Container, Persistent State & Zero Docker Socket:**
   - [`Dockerfile`](../Dockerfile) builds on `python:3.12-slim` with `git` and `fonts-dejavu-core`, runs as UID `1000` (`appuser`), and binds `adk web --host 0.0.0.0 --port 8000 --session_service_uri sqlite:////app/data/sessions.db --artifact_service_uri file:///app/data/artifacts /app/src`.
   - Persistent `/app/data` (ADK SQLite sessions & `FileArtifactService` previews) and `/app/outputs` are automatically bounded by hot-reloadable `storage:` retention limits (`max_campaigns`, `max_age_days`, `max_total_mb`, `max_adk_sessions`, `adk_session_max_age_days`, `cleanup_on_reject`).
   - The compose stack does **not** mount `/var/run/docker.sock`, mounts `runtime_config.yaml` read-only (`:ro`), and keeps `.env` at `0600` permissions on the host.
2. **LAN IP Isolation via `deploy.local.env`:**
   - Real SSH hosts (`DEPLOY_HOST`), stack directories (`DEPLOY_DIR`), and SSH key paths (`SSH_KEY`) live in gitignored `deploy.local.env` copied from `deploy.local.env.example` (`deploy@192.0.2.10` doc placeholder), keeping even private LAN IPs out of Git history.
3. **Unauthenticated `adk web` Exposure Warning:**
   - ADK's built-in `adk web` server has **no built-in authentication**. Never expose port `8000` directly to the public internet.
   - Restrict access via a trusted VPN/Tailscale interface, an authenticating reverse proxy (Authelia/Caddy/Traefik), or `iptables` `DOCKER-USER` rules allowing only trusted management subnets (e.g., `192.0.2.0/24` documentation CIDR) and dropping external ingress.
4. **CI Image Hygiene Verification:**
   - [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) verifies `git ls-files` contains no `.env`, `runtime_config.yaml`, or database files, builds `linux/amd64` images via Buildx, and inspects the pushed image to confirm `/app/.env` and `/app/config/runtime_config.yaml` were not baked in.
5. **GHCR Package Visibility Before Open-Sourcing:**
   - Before switching `<owner>/social-media-agent-mesh` from `Private` to `Public`, verify in GitHub Packages that the container image remains **`Private`** and **"Inherit access from repository"** is **disabled**.

---

## 5. Local Development vs. Production Quick Reference

| Task | Local Workstation (`social-media-agent-mesh/`) | Production Host (`social-media-agent-mesh-ops/`) |
|---|---|---|
| **Install / Setup** | `pip install -e ".[dev]"` | `brew install sops age just` + `cp deploy.local.env.example deploy.local.env` |
| **Secrets** | Copy `.env.example` -> `.env` | `just edit-secrets` (`SOPS + age`) |
| **Run / Deploy** | `.venv/bin/adk web src` or `adk run src/social_media_mesh` | `just deploy` |
| **Update Policy** | Edit `config/runtime_config.yaml` | Edit `stacks/social-media-mesh/runtime_config.yaml` + `just sync-config` |
| **Verify** | `.venv/bin/pytest -v` | `just ps && just logs && just health` |
