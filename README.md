# prior-auth-assistant

Prior-auth assistant prototype for community oncology practices. It checks cancer drug orders against each insurer's real public policies and PA (prior authorization) lists, and returns grounded answers with citations. It's built to show AI-assisted engineering with Claude Code, RAG, and production-readiness thinking.

CoverMyMeds/FastAuth already handles PA submission at US Oncology. This agent does the work around submission and hands off to CoverMyMeds; it doesn't rebuild submission.

## Project status

**Current phase:** all five phases are done. Maitri approved `04-testing` on 2026-12-01. `main` has the whole build, Tasks 1–17, 19 and 21–36; Tasks 18 and 20 are on hold. Tasks added during testing at Maitri's request: 17 (progress panel), 19 (speed cascade), 21–24 (plain-language case screen, Order & chart tab, header shows only blockers, no developer IDs outside developer tabs), and 25–36 (review-queue follow-ups and the code-structure cleanup). Latest checks: backend 1688, frontend 387, end-to-end 8/8; the last live NIM golden run passed every metric (path 15/15, 0 invented, mean 71 s); the final numbers are in the [test report](docs/04-test-report.md#2026-12-01--final-results-at-phase-04-approval). **Next:** none planned; the open review-queue items are confirmations of Claude's proposals ([docs/REVIEW_QUEUE.md](docs/REVIEW_QUEUE.md)). Since Task 31, editing `regimens:` in `config/payers.yaml` needs an API restart.

**How the build is delivered:** one feature PR per task, each branched from `main`. Tasks 1–15 were first delivered as a stack of PRs.
- Each PR is opened by Claude Code on Maitri's behalf, with tests written first, the `reviewer` subagent's findings, and CI results.
- **Only Maitri merges**, bottom-up, using "Create a merge commit".
- Anything needing her review or a decision is listed in [docs/REVIEW_QUEUE.md](docs/REVIEW_QUEUE.md).

| Phase | Status | Output |
|---|---|---|
| 00 — Idea | Done | [docs/00-idea.md](docs/00-idea.md) |
| 01 — PRD | **Approved 2026-11-29** | [docs/01-prd.md](docs/01-prd.md) |
| 02 — Design | **Approved 2026-11-29** | [docs/02-design.md](docs/02-design.md) |
| 03 — Build | **Approved 2026-11-30** (Tasks 1–15; Tasks 17, 19 and 21–36 added during testing, all merged; 18 and 20 on hold) | [docs/03-tasks.md](docs/03-tasks.md), feature PRs, [build journal](docs/BUILD_JOURNAL.md), [review queue](docs/REVIEW_QUEUE.md), [demo script](docs/demo-script.md) |
| 04 — Testing | **Approved 2026-12-01** | [docs/04-test-report.md](docs/04-test-report.md) |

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
- **Demo switch for unreviewed criteria:** `DEMO_ALLOW_UNREVIEWED_CRITERIA` is off by default. When on, a red "DEMO ONLY" banner shows and handoff is blocked. Maitri signed off all six criteria files on 2026-11-30, so the switch isn't needed.

**Build (decided by Maitri during the review, 2026-11-30):**
- **Keytruda Qlex** (J9277) is its own drug, with its own criteria files citing the Qlex sections.
- **Aetna's preferred biosimilars** (Mvasi, Alymsys) come from the Aetna Commercial Clinical Program Summary.
- **A policy citation names 1–3 consecutive policy chunks**, chosen by code, preferring the criterion's own section; the quote must be in them. The section label shown comes from the reviewed criteria file (PDF headings are unreliable).
- Her answers to every review-queue item (2026-12-01) are in the [review queue](docs/REVIEW_QUEUE.md) under Resolved.

Full details: [PRD](docs/01-prd.md) · [Design](docs/02-design.md) · [Sources](data/sources.md).

## Open items

See [docs/REVIEW_QUEUE.md](docs/REVIEW_QUEUE.md) for the live list.

## Setup (one time, on a new machine)

These steps are for Windows 11 and take about 30–45 minutes. **Never paste API keys into chat or commit them.** They go only in your local `.env` file.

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
3. Optional, on a laptop with little memory: cap Docker's memory so the machine stays responsive. Create a file named `.wslconfig` in your user folder (`C:\Users\<your-name>\.wslconfig`) containing:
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
3. Optional (it's only the last fallback, after NIM and OpenRouter): download the local model with `ollama pull qwen3:4b`.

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

### 7. Node.js (for the UI)

1. Install **Node.js 24 LTS** from https://nodejs.org (the Windows installer, default options).
2. Close and reopen PowerShell, then check: `node --version` (v24.x) and `npm --version`.

That's all. Continue with "Running the app" below.

## Repo guide

- [docs/](docs/): phase docs, the [build journal](docs/BUILD_JOURNAL.md) (who decided and built what), and [production readiness](docs/05-production-readiness.md)
- [architecture-diagrams/](architecture-diagrams/): the architecture diagrams, one SVG each. Pink is an AI model call, grey is code, green is a person, blue is stored data, and each diagram has its own legend.
  - [01-system-architecture.svg](architecture-diagrams/01-system-architecture.svg): the processes, the LangGraph workflow, the ports and adapters, and which parts are AI
  - [02-user-journey.svg](architecture-diagrams/02-user-journey.svg): the PA coordinator's path from the oncologist's order to the insurer's decision, including drift
  - [03-model-proposes-code-decides.svg](architecture-diagrams/03-model-proposes-code-decides.svg): how one rule's AI answer is checked by code before it is believed
  - [04-policy-knowledge-pipeline.svg](architecture-diagrams/04-policy-knowledge-pipeline.svg): how policies become signed-off rules and searchable text, and what is used when a case runs
- [data/sources.md](data/sources.md): every public source with its URL, retrieval date and hash. The files are in `data/policies/` (gitignored).
- [.claude/agents/](.claude/agents/): the subagents: `test-author` (writes failing tests first), `reviewer` (reviews each task), `tech-lead` (quality gate), `policy-analyst` (extracts criteria), `criteria-checker` (prepares Maitri's criteria review) and `evaluator` (test report, phase 04)
- [evals/golden/](evals/golden/): the golden cases G01–G15 and their expected outcomes; results of live runs are in [evals/results/](evals/results/)
- [docs/demo-script.md](docs/demo-script.md): how to present the 5 demo cases
- [docs/beginners-guide.md](docs/beginners-guide.md): running, debugging and changing the project without AI, for a newcomer to Python, React, RAG and LLMs

## Running the app

Built: Tasks 1–17, 19 and 21–36: backend, workflow and worker, API, drift detection, UI, golden-set evals, Playwright smoke test, docs and the testing-phase additions.

**PowerShell tip:** if `npm` or `npx` says *"running scripts is disabled on this system"*, type `npm.cmd` and `npx.cmd` instead (see the top of the [beginner's guide](docs/beginners-guide.md)).

**Before the first run:** download the public policy files into `data/policies/` (gitignored) from the URLs in [data/sources.md](data/sources.md), saving each under the file name listed there. The registry sync refuses any file that's missing or whose hash or text fingerprint doesn't match.
- Web pages (`.html`) are checked by a fingerprint of their readable text, so scripts that change on every download don't matter (see the note in [data/sources.md](data/sources.md)).
- You don't need `aetna-cpb-0890-pembrolizumab.pdf`. It's an image-only print kept for provenance, and the app doesn't read it.

**One-time setup** (and after pulling changes to the policies, criteria or migrations), in PowerShell:

```powershell
docker compose up -d --wait db               # Postgres + pgvector, 127.0.0.1 only; waits until it's ready
cd backend
uv sync                                      # install pinned dependencies
uv run alembic upgrade head                  # create/upgrade the schema
uv run python ../scripts/sync_registry.py     # load payers/drugs/documents; checks each policy file's hash
uv run python ../scripts/ingest_policies.py   # chunk + embed policies locally (about 2 min; the first run also downloads the embedding model)
uv run python ../scripts/seed_demo.py         # seeded approvals for the drift demo (case 5, G6)
cd ../frontend
npm install
```

**Then open three separate terminals.** Each command below keeps running until you stop it, so give each one its own PowerShell window. `<project folder>` is where you cloned the repo. The [beginner's guide](docs/beginners-guide.md) (section 4) shows what each one prints when it's ready.

Terminal 1, the API on http://127.0.0.1:8000 (try `/health`):

```powershell
cd <project folder>\backend
uv run uvicorn app.main:app --host 127.0.0.1 --reload
```

Terminal 2, the worker that runs the case workflow:

```powershell
cd <project folder>\backend
uv run python -m app.worker
```

Terminal 3, the UI on http://127.0.0.1:5173:

```powershell
cd <project folder>\frontend
npm run dev
```

**Stopping and restarting:** press Ctrl+C in each terminal. If starting the API fails with `WinError 10013`, or the UI says `Found another Vite dev process`, an old copy is still running, often in a window you left open. Close that window, or find the old copy's process ID with `Get-NetTCPConnection -LocalPort 8000 -State Listen` (use `5173` for the UI) and stop it with `Stop-Process -Id <id>`.

In the UI, use **Simulate EHR order** in the header to send a demo case. The criteria files are signed off, so cases run end to end. The [demo script](docs/demo-script.md) walks through all 5 demo cases.

**If `alembic upgrade head` fails, or your database ran migrations 0004/0005 before your latest pull:** those two were edited during the build (before they reached `main`), so reset the database once. This deletes the local demo cases and the `priorauth_test` / `priorauth_e2e` databases, which the tests rebuild on their own:

```powershell
docker compose down -v                       # -v also removes the database volume
docker compose up -d --wait db               # a fresh database takes a few seconds to set up; --wait holds until it's ready
cd backend
uv run alembic upgrade head
uv run python ../scripts/sync_registry.py
uv run python ../scripts/ingest_policies.py
uv run python ../scripts/seed_demo.py
```

## Testing

```powershell
cd backend
uv run pytest -q                              # unit + integration tests (Docker Postgres must be up)
uv run ruff check . ; uv run mypy app evals   # lint and types
uv run python -m evals.run --provider nim     # golden set G01–G15 against a live model (uses your API key)
uv run python -m evals.run --provider nim --cascade  # the same with the speed cascade on (Task 19)
cd ../frontend
npm test ; npm run lint ; npm run typecheck   # UI unit tests, lint, types
npx playwright install chromium               # first time only
npm run e2e                                   # demo smoke test: fresh separate DB, own API (8100), worker, UI (5190), recorded model
```


**Checks (run before every commit; CI runs the same):** `powershell -File scripts/check.ps1` on Windows, or `bash scripts/check.sh`. They run ruff, mypy and pytest for the backend, then ESLint, `tsc`, Vitest and a production build for the frontend. Integration tests use a separate `priorauth_test` database and need `docker compose up -d db`.

**Config:** behaviour lives in [config/settings.yaml](config/settings.yaml); secrets and the demo switch go in your local `.env` (see `.env.example`).
