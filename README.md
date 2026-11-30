# prior-auth-assistant

Prior-auth assistant prototype for community oncology practices. It checks cancer drug orders against each insurer's real public policies and PA (prior authorization) lists, and returns grounded answers with citations. It's built to show AI-assisted engineering with Claude Code, RAG, and production-readiness thinking.

CoverMyMeds/FastAuth already handles PA submission at US Oncology. This agent does the work around submission and hands off to CoverMyMeds; it doesn't rebuild submission.

## Project status

**Current phase:** `03-build`, starting 2026-11-29. Setup is done and verified. Claude builds while Maitri reviews asynchronously. **Next:** `04-testing`, after Maitri approves the build.

**How the build is delivered:** as a **stack of feature PRs**, `feat/00-guardrails` → `main`, then `feat/01-skeleton` → `feat/00-…`, and so on.
- Each PR is opened by Claude Code on Maitri's behalf, with tests written first, the `reviewer` subagent's findings, and CI results.
- **Only Maitri merges**, bottom-up, using "Create a merge commit".
- Anything needing her review or a decision is listed in [docs/REVIEW_QUEUE.md](docs/REVIEW_QUEUE.md).

| Phase | Status | Output |
|---|---|---|
| 00 — Idea | Done | [docs/00-idea.md](docs/00-idea.md) |
| 01 — PRD | **Approved 2026-11-29** | [docs/01-prd.md](docs/01-prd.md) |
| 02 — Design | **Approved 2026-11-29** | [docs/02-design.md](docs/02-design.md) |
| 03 — Build | **In progress** | `docs/03-tasks.md`, feature PRs, [review queue](docs/REVIEW_QUEUE.md) |
| 04 — Testing | Not started | `docs/04-test-report.md` |

Each phase ends at a gate. Maitri approves it before the next phase starts. See [CLAUDE.md](CLAUDE.md) for how we work.

## Key decisions so far

**Product (PRD):**
- **User:** the PA coordinator. The care team only receives notifications in v1.
- **Scope:** lung (NSCLC) and colorectal cancer; pembrolizumab and bevacizumab; UHC and Aetna commercial, plus one traditional Medicare "no PA required" case.
- **Real public sources** for policies and PA lists. NCCN is replaced by FDA labels, and the coordinator must confirm the NCCN listing before approving.
- **PA is decided per drug, per plan.** **Human approval** is required for every handoff and every outgoing message.

**Design:**
- **Stack:** Python + FastAPI, Postgres + pgvector in Docker, React + TypeScript + Vite + Tailwind + shadcn/ui.
- **Workflow, not an autonomous agent:** **LangGraph** orchestrates the steps, and the business logic is plain typed Python.
- **Free open-source AI models:** NVIDIA NIM (primary), OpenRouter (backup), Ollama on the laptop (fallback), all through one interface. Embeddings come from a local open-source model.
- **Policy rules** come from a **reviewed checklist** (`data/criteria/`), with RAG used only to show and verify exact policy quotes. **Citations are checked strictly by code.**
- **Synthetic patients** from Synthea's free 100-patient FHIR sample, plus a scripted overlay per case.
- **Test-driven development:** each build task lists its test cases and edge cases first, and tests are written before code. A **Playwright** browser test covers the demo path end to end. **GitHub Actions CI** checks every PR.
- **Safety while Claude works unattended:** CLAUDE.md has git and guardrail rules, and `.claude/settings.json` blocks pushing to `main`, force-pushing, merging or commenting on PRs, editing settings or hooks, and reading `.env`.
- **Demo switch for unreviewed criteria:** `DEMO_ALLOW_UNREVIEWED_CRITERIA` is off by default. When on, a red "DEMO ONLY" banner shows and handoff is blocked. The normal path is Maitri reviewing the criteria (PR 4).

Full details: [PRD](docs/01-prd.md) · [Design](docs/02-design.md) · [Sources](data/sources.md).

## Open items

See [docs/REVIEW_QUEUE.md](docs/REVIEW_QUEUE.md) for the live list.

## Setup (do this before the build phase)

✅ **Done and verified on Maitri's laptop on 2026-11-29:**
- uv 0.13.10 + Python 3.12.16
- Docker 29.9 (WSL 2, 4 GB cap)
- Ollama 0.40 with `qwen3:4b`
- NIM and OpenRouter keys working
- gh 2.106

The steps below are kept for collaborators setting up a new machine. They are for Windows 11. They take about 30–45 minutes. **Never paste API keys into chat or commit them.** They go only in your local `.env` file.

### 1. Python (via uv)

1. Open **PowerShell** (normal, not admin) and install **uv**, a Python installer and package manager:
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
2. Close and reopen PowerShell, then install Python 3.12:
   ```powershell
   uv python install 3.12
   ```
3. Check that both work:
   ```powershell
   uv --version
   uv python list
   ```

### 2. WSL2 and Docker Desktop (for Postgres)

1. Open **PowerShell as Administrator** (right-click → Run as administrator) and run:
   ```powershell
   wsl --install
   ```
   Restart your computer when asked.
2. Download and install **Docker Desktop** from https://www.docker.com/products/docker-desktop/. Keep the default "Use WSL 2" option.
3. Cap Docker's memory so your 12 GB laptop stays responsive. Create a file named `.wslconfig` in your user folder (`C:\Users\<your-name>\.wslconfig`) containing:
   ```ini
   [wsl2]
   memory=4GB
   processors=4
   swap=4GB
   ```
   Then run `wsl --shutdown` in PowerShell and start Docker Desktop again.
4. Check that it works:
   ```powershell
   docker run --rm hello-world
   docker compose version
   ```

### 3. Ollama (local fallback model)

1. Download and install Ollama for Windows from https://ollama.com/download.
2. Check that it works: `ollama --version`.
3. You don't need to download a model yet. We choose the model in the first build task, and I'll give you the exact `ollama pull …` command then.

### 4. NVIDIA NIM account (primary model provider, free)

1. Go to https://build.nvidia.com and sign in or create a free NVIDIA account. Join the NVIDIA Developer Program if prompted.
2. Open any model page and choose **Get API Key**. Copy the key (it starts with `nvapi-`).

### 5. OpenRouter account (backup model provider, free)

1. Go to https://openrouter.ai and sign up.
2. Open **Keys** and **Create key**. Copy it (it starts with `sk-or-`).
3. Optional: a one-time $10 credit purchase raises the free-model limit from 50 to 1,000 requests a day, and the $10 stays in your account. You can skip this.

### 6. Your local `.env` file

In the project folder, run:
```powershell
Copy-Item .env.example .env
notepad .env
```
Paste your two keys after `NVIDIA_API_KEY=` and `OPENROUTER_API_KEY=`, save, and close. `.env` is gitignored, so it won't be committed.

### 7. Node.js and the frontend-design plugin

1. Node.js is already installed. Check with `node --version` (v24 is fine).
2. Install the **frontend-design** plugin in Claude Code using the `/plugin` command.

### 8. Tell Claude "setup done"

I'll then verify each piece (versions, Docker, Ollama, and that both API keys work, without printing them) before starting the build.

## Repo guide

- [docs/](docs/): phase docs, the [build journal](docs/BUILD_JOURNAL.md) (who decided and built what), and [production readiness](docs/05-production-readiness.md)
- [data/sources.md](data/sources.md): every public source with its URL, retrieval date and hash. The files are in `data/policies/` (gitignored).
- [.claude/agents/](.claude/agents/): the `reviewer`, `policy-analyst` and `evaluator` subagents

## Running the app

Built so far: Tasks 1–14, covering the backend, the workflow and worker, the API, drift detection, the UI, the golden-set evals and the Playwright smoke test. The final docs arrive in Task 15.

```powershell
docker compose up -d db                      # Postgres + pgvector, 127.0.0.1 only
cd backend
uv sync                                      # install pinned dependencies
uv run alembic upgrade head                  # create/upgrade the schema
uv run python ../scripts/sync_registry.py     # load payers/drugs/documents; checks each policy file's hash
uv run python ../scripts/ingest_policies.py   # chunk + embed policies locally (~80 s); add --search "J9271" to try it
uv run python ../scripts/seed_demo.py         # seeded approvals for the drift demo (case 5, G6)
uv run uvicorn app.main:app --host 127.0.0.1 --reload   # API on http://127.0.0.1:8000 (try /health)
uv run python -m app.worker                  # in a second terminal: runs the case workflow
cd ../frontend
npm install
npm run dev                                  # UI on http://127.0.0.1:5173 (calls the API via /api)
```

In the UI, use **Simulate EHR order** in the header to send a demo case. The criteria files are signed off, so cases run end to end.

## Testing

```powershell
cd backend
uv run pytest -q                              # unit + integration tests (Docker Postgres must be up)
uv run ruff check . ; uv run mypy app evals   # lint and types
uv run python -m evals.run --provider nim     # golden set G01–G15 against a live model (uses your API key)
cd ../frontend
npm test ; npm run lint ; npm run typecheck   # UI unit tests, lint, types
npx playwright install chromium               # first time only
npm run e2e                                   # demo smoke test: fresh separate DB, own API (8100), worker, UI (5190), recorded model
```

The policy files themselves live in `data/policies/` (gitignored). Download them from the URLs in [data/sources.md](data/sources.md). The sync refuses any file whose hash doesn't match.

**Checks (run before every commit; CI runs the same):** `powershell -File scripts/check.ps1` on Windows, or `bash scripts/check.sh`. They run ruff, mypy and pytest for the backend, then ESLint, `tsc`, Vitest and a production build for the frontend. Integration tests use a separate `priorauth_test` database and need `docker compose up -d db`.

**Config:** behaviour lives in [config/settings.yaml](config/settings.yaml); secrets and the demo switch go in your local `.env` (see `.env.example`).
