# Outwall

> *Beyond the job-board walls.* High-signal job discovery, regional salary-parity filtering, AI fit & dealbreaker scoring, Dossier-grounded resume tailoring, and application tracking — built API-first for Web (PWA), macOS, and iOS.

## Domain Glossary

| Term | Meaning |
| --- | --- |
| **Expedition** | A manual or scheduled fetch + deterministic filter run across enabled company ATS portals, tracking funnel telemetry (`Fetched → Unseen → Territory Match → Pre-Filtered`). |
| **Territory** | A target region/metro paired with a local currency and tax/cost-of-living minimum base salary floor. |
| **Flare** | Triage verdict for a role:<br>🟢 **Green Flare** — High landing odds (Apply Now)<br>🟡 **Amber Flare** — Stretch / worth reviewing<br>🔴 **Red Flare** — Dealbreaker or mismatch (Skip) |
| **Dossier** | Structured candidate profile (role archetypes, verified skills, work authorization, and explicit non-experience guardrails). |

## Architecture Overview

- **Backend API (`backend/`):** Python 3.12+ **FastAPI**, SQLAlchemy 2.0 + Alembic, Pydantic v2, OpenAPI 3.1 contract. SQLite by default for local Day-1 use; Postgres-ready schema cleanly separating **Shared Ingestion** (`companies`, `jobs`, `expeditions`) from **User-Scoped State** (`users`, `territories`, `dossiers`, `evaluations`, `applications`, `tailored resumes`).
- **Phase 1 Client (`web/`):** Responsive React + TypeScript + Vite + Tailwind **PWA** (installable in browser, macOS Dock, and iOS Home Screen) with a dark-first Slate UI and Emerald/Amber/Crimson flare badges.
- **Phase 2 Client (`apple/`):** Shared **SwiftUI** macOS + iOS native app wired to the same OpenAPI 3.1 spec.

## Spec-Driven Development (OpenSpec) Roadmap

1. **`01-core-api-ingestion`** *(Complete)*: FastAPI core, multi-tenant-ready DB schema, 7 public ATS connectors, deterministic territory/title/keyword/salary-floor engine, and REST endpoints.
2. **`02-flare-scoring-engine`** *(Complete)*: Pluggable LLM scorer (Gemini / OpenAI / Anthropic / local / manual batch) enforcing Dossier guardrails and Green/Amber/Red flare verdicts.
3. **`03-scout-hq-web-pwa`** *(Complete)*: Keyboard-driven PWA triage dashboard (`j`/`k` navigation, flare filters, JD + gap inspector, application tracker).
4. **`04-resume-tailoring-studio`** *(Complete)*: Dossier-grounded resume tailoring studio for target roles (0–5 gap check, truthful bullet & keyword tailoring honoring `non_experience_guardrails`, 1-page Typst PDF compilation, and interview talking points).
5. **`05-scheduled-expeditions`** *(Complete)*: DB-backed async scoring queue (RPM pacing, `Retry-After` cooldowns, fallback chain), recurring cron/IANA expeditions, deduplicated digest alerts, Settings panel, and single-origin Docker deployment.
6. **`06-apple-native-swiftui`** *(Complete)*: Shared macOS + iOS SwiftUI app generated from frozen `docs/openapi.json` (configurable localhost/Tailscale/VPS server, full Scout HQ tabs, Tailor Studio PDF preview, macOS keyboard shortcuts & menu bar, iOS swipe triage, and Green Flare alerts).

## Self-Hosted Quick Start (Docker / macOS)

Outwall serves both the FastAPI backend and the built Scout HQ Web PWA from a single origin on port `8000`, with an in-process background scoring worker and recurring expedition scheduler.

### 1. Configure `.env`

```bash
cp .env.example .env
```

Edit `.env` to set at least one LLM provider key (for example `GEMINI_API_KEY`) and, optionally, digest notification settings (`OUTWALL_NOTIFY_NTFY_URL`, `OUTWALL_NOTIFY_WEBHOOK_URL`, or `OUTWALL_NOTIFY_SMTP_*`).

To query employers whose direct portals block automated collection (AMD, Meta, GitHub, Keysight, Molex, and Siemens), set `OUTWALL_SERPAPI_API_KEY` in `.env` (never stored in SQLite or `connector_config_json`). Those 6 `serpapi_google_jobs` seed entries are enabled by default (`enabled: true`, consistent with all other companies) with `max_pages: 1` and `min_refresh_hours: 24` to protect SerpApi's 250 searches/month free tier (`6 × 1/day × 30 = 180` searches/month); if `OUTWALL_SERPAPI_API_KEY` is unset, they fail fast with an actionable error (`0` outbound requests, isolating other companies) until configured or toggled off on the Expeditions page.

### 2. macOS Container Runtime Setup (Homebrew + Colima)

Homebrew's `docker` formula installs the CLI without a Linux daemon, and `docker-compose` is installed as a standalone binary. Install and start Colima (or use Docker Desktop / OrbStack):

```bash
brew install docker docker-compose colima
colima start
```

*(Optional)* To also enable the `docker compose` (space-separated) CLI plugin subcommand:

```bash
mkdir -p ~/.docker/cli-plugins
ln -sfn "$(brew --prefix)/opt/docker-compose/bin/docker-compose" ~/.docker/cli-plugins/docker-compose
```

### 3. Build & Run

**SQLite (default — persists in the `outwall_data` Docker volume on native Linux FS for SQLite WAL safety):**

```bash
docker-compose up --build -d
```

*(Note: `docker-compose.yml` intentionally uses a named Docker volume `outwall_data` rather than a macOS `./data` `virtiofs` bind mount because SQLite WAL shared-memory locking can corrupt across macOS VM file-sharing mounts. If you already have a local `./data/outwall.db`, checkpoint it first with `sqlite3 data/outwall.db "PRAGMA wal_checkpoint(TRUNCATE);"` and copy it into `/app/data/outwall.db` via `docker-compose cp`.)*

**PostgreSQL (optional `postgres` profile):**

```bash
DATABASE_URL="postgresql+psycopg://outwall:outwall@postgres:5432/outwall" \
  docker-compose --profile postgres up --build -d
```

Open **http://localhost:8000** (API docs at `http://localhost:8000/docs`, health check at `http://localhost:8000/health`).

```bash
# Inspect logs or stop the stack
docker-compose logs -f outwall
docker-compose down
```

### 4. Local Database Backups

Outwall takes periodic validated snapshots of the SQLite database using the SQLite online backup API. Each snapshot includes committed WAL writes, passes `PRAGMA integrity_check`, and is published atomically as a single file named `outwall-YYYYMMDD-HHMMSS.db` (UTC).

| Setting | Default | Meaning |
| --- | --- | --- |
| `OUTWALL_BACKUP_ENABLED` | `true` | Turn periodic snapshots on or off |
| `OUTWALL_BACKUP_DIR` | `data/backups` | Snapshot folder for local runs; host folder mapped to `/app/backups` in Docker |
| `OUTWALL_BACKUP_INTERVAL_HOURS` | `24` | Hours between snapshots |
| `OUTWALL_BACKUP_KEEP` | `7` | Number of recent worker snapshots to keep |
| `OUTWALL_BACKUP_POLL_SECONDS` | `60` | How often the worker checks whether a snapshot is due |

`docker-compose.yml` maps host `${OUTWALL_BACKUP_DIR:-./data/backups}` to `/app/backups` and sets `OUTWALL_BACKUP_DIR=/app/backups` inside the container. Snapshots therefore live outside the `outwall_data` database volume and survive container recreation or volume loss. Retention only deletes files that match the worker pattern, so manual backups such as `outwall-docker-*.db` stay in place. The worker only runs for file-backed SQLite databases; PostgreSQL setups are skipped.

#### Use an iCloud Drive synced folder

You can point `OUTWALL_BACKUP_DIR` at an iCloud Drive folder (or any synced or mounted folder).

1. Create the folder first, for example `Outwall Backups` in iCloud Drive.
2. Set its full absolute path in `.env`. Quote the value because the iCloud path contains spaces:

   ```env
   OUTWALL_BACKUP_DIR="/Users/<your-mac-user>/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups"
   ```

3. Restart the stack with `docker-compose up -d`.

Docker Compose does not expand `~`, so use a full absolute path in `.env` for Docker. A local (non-Docker) server can use a leading `~`, for example `OUTWALL_BACKUP_DIR=~/Library/Mobile Documents/com~apple~CloudDocs/Outwall Backups`; the app expands it with your home directory.

Create the host folder before starting Docker so the mount uses your folder. If the snapshot folder stays empty or the logs show a permission error, grant Docker Desktop, Colima, or OrbStack access to iCloud Drive in macOS System Settings (Files & Folders or Full Disk Access), or use the default `./data/backups` folder and copy it manually.

Outwall does not upload backups to a cloud service. iCloud Drive syncs the folder asynchronously after snapshots are written. The worker writes a hidden temporary file, verifies it, then renames it to the final `.db` file; a failed write leaves no snapshot and retries on later polls. Retention deletes old worker snapshots in the configured folder, and iCloud Drive syncs the deletion; manual files such as `outwall-docker-*.db` and `outwall-local-*.db` stay. Sync delays and conflicts are handled by iCloud Drive, not Outwall. Backups cover the SQLite database only; `data/resumes/`, `data/resumes/local-default_header.json`, and `.env` need a separate copy.

#### Restore a snapshot (Docker/SQLite)

```bash
# 1. Stop the app so no process holds the old database or WAL files
docker-compose stop outwall

# 2. Replace the database in the outwall_data volume with the chosen snapshot.
# /app/backups is the host backup folder mapped by docker-compose.yml
# (default ./data/backups, or your iCloud Drive folder).
docker-compose run --rm --no-deps \
  --entrypoint sh outwall -c \
  'rm -f /app/data/outwall.db /app/data/outwall.db-wal /app/data/outwall.db-shm && \
   cp /app/backups/outwall-YYYYMMDD-HHMMSS.db /app/data/outwall.db'

# 3. Start the app again
docker-compose start outwall
```

For a local (non-Docker) server, stop the server, remove `data/outwall.db-wal` and `data/outwall.db-shm`, copy the chosen snapshot from `OUTWALL_BACKUP_DIR` (or `data/backups` by default) over `data/outwall.db`, and start the server again.

## Development & Testing

```bash
# Set up virtualenv & dev dependencies
make install

# Install Web PWA dependencies
make web-install

# Run all backend CI checks locally (ruff, offline pytest, Alembic check, OpenAPI drift)
make check

# Run all Web PWA CI checks locally (types, lint, typecheck, Vitest, build, Playwright)
make web-check

# Start local FastAPI server (Swagger UI at http://localhost:8000/docs)
make dev

# Start Vite dev server for web/ on port 5173
make web-dev

# Optional live ATS smoke test against a running local server
make smoke-live
```

## OpenSpec Workflow

```bash
# Inspect status & validate specs
openspec status --change <change-name>
openspec validate --all

# In Antigravity / your coding agent:
# 1. Review & refine proposal/specs/design/tasks
# 2. /openspec-apply-change <change-name>
# 3. /openspec-archive-change <change-name>
```

*(Never commit personal resumes, PII, `.env` secrets, or local `.db` files to this repository.)*
