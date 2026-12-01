# Beginner's guide: running, debugging and changing the project without AI

This guide is for someone who is new to Python, React, RAG and LLMs, and who has no AI assistant to ask. It explains what each piece is, how to start and stop everything, how to find out why something went wrong, and how to make small changes safely. Commands are for **PowerShell on Windows**. Run them from the folder named in each step.

If a word is new, look it up in the [glossary](#13-glossary) at the end.

> **First, one PowerShell setting.** On a new Windows machine, PowerShell may refuse to run `npm`, `npx` and `.\scripts\check.ps1` with the error *"running scripts is disabled on this system"*. You have two options; the project recommends the first (Maitri's choice, 2026-12-01):
> - **Recommended, change nothing:** type `npm.cmd` instead of `npm`, `npx.cmd` instead of `npx`, and run the checks with `powershell -ExecutionPolicy Bypass -File .\scripts\check.ps1`.
> - **Allow local scripts for your user only:** `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. This lets scripts on your own disk run, while scripts downloaded from the internet still need a signature. It doesn't affect other users. Undo it with `Set-ExecutionPolicy -Scope CurrentUser Undefined`.

---

## 1. What the project does, in one minute

An oncologist orders a cancer treatment. Before the treatment, the patient's insurer must approve it: that approval is a **prior authorization (PA)**. A **PA coordinator** normally checks the insurer's policy against the patient's chart by hand.

This project does that research automatically:
1. It receives the order (an **EHR event**).
2. For each drug, it decides whether this patient's plan needs PA, citing the insurer's PA list.
3. For drugs that need PA, it asks an AI model (an **LLM**) to check each rule (a **criterion**) against the chart. Then **code** checks every quote the model gives, word for word. Anything that can't be checked becomes **Unknown**.
4. It puts the case in the right queue state (Ready for review, Needs documents, Criteria not met, No PA needed, Needs human review) and drafts any message.
5. A person approves before anything is "sent" (sending is mocked).

Everything uses **synthetic (fake) patients**. There is no real patient data anywhere.

---

## 2. The pieces and how they talk

```
 Browser (UI)  ──►  Vite dev server :5173  ──►  API (FastAPI) :8000  ──►  Postgres (Docker) :5432
   React app         forwards /api/* calls        reads and writes          cases, results, audit,
                                                  cases                     policy chunks
                                                       ▲
 Worker (Python) ─────────────────────────────────────┘ picks up new cases, runs the workflow,
                                                        calls the LLM (NIM → OpenRouter → Ollama)
```

- **Postgres** is the database. It runs inside **Docker** (a tool that runs programs in isolated "containers").
- The **API** is a Python web server (FastAPI). The UI talks only to the API.
- The **worker** is a second Python program. It takes queued cases one at a time and runs the case **workflow** (the steps in section 1).
- The **UI** is a React web app, served by **Vite** while you develop.
- The **LLM** is reached over the internet (free NVIDIA NIM first, then OpenRouter), or locally (Ollama) as the last fallback.

So a working demo needs **four things running**: the database, the API, the worker and the UI.

---

## 3. Where things live

| Folder | What's in it |
|---|---|
| `backend/app/` | All Python application code |
| `backend/app/domain/` | The business rules, as plain functions: citations, confidence, routing, drift, the state machine. **Start here to understand decisions.** |
| `backend/app/workflow/` | The case workflow: `graph.py` (the steps in order), `evaluate.py` (asking the LLM and checking its answers) |
| `backend/app/api/` | The API endpoints the UI calls |
| `backend/app/adapters/` | Connections to outside things: the LLM, policy search, and the `Mock*` stand-ins for the EHR chart, eligibility, CoverMyMeds and notifications |
| `backend/app/db/` | Database tables and all the SQL: reading and writing cases (`case_store.py`, `actions.py`), approvals for drift (`approvals.py`), reviewed criteria and PA lists (`registry_state.py`). A test keeps raw SQL in this folder. |
| `backend/app/worker/` | The worker loop |
| `backend/migrations/` | Database schema changes (Alembic) |
| `backend/tests/` | The automated tests (pytest) |
| `backend/evals/` | The golden-set evaluation runner |
| `evals/golden/`, `evals/results/` (project folder, not `backend/`) | The 15 golden cases with their expected answers, and the saved results of live runs |
| `frontend/src/` | The React UI. `features/` holds the screens (queue, case, coverage, and the shell: header and dialogs) |
| `frontend/e2e/` | The browser test (Playwright) |
| `config/` | Settings (`settings.yaml`) and the payer/drug catalog (`payers.yaml`) |
| `data/criteria/` | The policy rules, as reviewed YAML files |
| `data/pa-requirements/` | Each plan's "which drugs need PA" list |
| `data/patients/` | The synthetic patients |
| `prompts/` | The text sent to the LLM, one versioned file per prompt |
| `scripts/` | One-off tools (load the registry, ingest policies, seed demo data, build the e2e database) |
| `docs/` | The PRD, design, task list, build journal, review queue and this guide |

---

## 4. Starting everything (every day)

You did the one-time setup from the README already. Below, `<project folder>` means the folder you cloned the project into. Each day:

1. **Start Docker Desktop** (from the Start menu). Wait until it says it is running.
2. **Start the database.** In the project folder:
   ```powershell
   cd <project folder>
   docker compose up -d --wait db
   ```
   You should see a line ending in `Healthy` for the `db` container. `--wait` holds until the database is ready to accept connections.
3. **Terminal 1, the API.** Open a new PowerShell window:
   ```powershell
   cd <project folder>\backend
   uv run uvicorn app.main:app --host 127.0.0.1 --reload
   ```
   Wait for `Uvicorn running on http://127.0.0.1:8000`. Leave this window open. Check http://127.0.0.1:8000/health in a browser: look for `"db":"up"`. If it says `"db":"down"`, Docker or the database isn't running.
4. **Terminal 2, the worker.** A new window, same `backend` folder:
   ```powershell
   cd <project folder>\backend
   uv run python -m app.worker
   ```
   You should see a JSON line containing `worker_started`. Leave it open.
5. **Terminal 3, the UI.** A new window:
   ```powershell
   cd <project folder>\frontend
   npm run dev
   ```
   Open http://127.0.0.1:5173.

**To stop:** press **Ctrl+C** in each of the three windows, then `docker compose stop` in the project folder.

**After you pull new code** (new commits), before starting, from the project folder:
```powershell
cd <project folder>\backend
uv sync                                     # new Python packages, if any
uv run alembic upgrade head                 # new database changes, if any (if this fails, see section 8)
uv run python ../scripts/sync_registry.py    # reload criteria and PA lists
uv run python ../scripts/ingest_policies.py  # only if the policy files changed (~80 s)
uv run python ../scripts/seed_demo.py        # safe to run again; adds the demo approvals if missing
cd ..\frontend
npm install                                 # new UI packages, if any
```

---

## 5. Using the app

1. Top right, **Acting as**: pick yourself. Every action is recorded under that name.
2. **Simulate EHR order**, then a demo card, then **Send order**. A case appears in the queue as *New*, then *Checking*, with a progress panel listing each step. With the speed cascade on (the default), most cases finish in seconds; one with re-checks can take a few minutes on the free model.
3. Click the case. You'll see each drug, whether it needs PA, each rule with a plain verdict (the citations are under **Show proof**), and a **Next step** panel with the action that fits the case's state.
4. The tabs under the case:
   - **Outbox:** drafted messages; nothing is sent until you click **Send (simulated)**.
   - **Sent packet:** what was handed off to CoverMyMeds (mocked), after a person approved it.
   - **Audit trail:** every step the system took and who did what; the model, prompt version and raw output are under **Technical details**.
   - **Order & chart:** the simulated EHR order and the synthetic patient's chart (a developer view).
   - **Logs:** the technical log lines for this case (a developer view).

The [demo script](demo-script.md) walks through all 5 demo cases. **Demo case 5 (drift) runs only once per database:** after the regimen change, the approval is retired, and only a database reset (section 8) brings it back.

---

## 6. Running the checks (tests, lint, types)

**Tests** are small programs that check the code does what it should. Run them before every commit.

| What | Where | Command | Pass looks like |
|---|---|---|---|
| Backend tests | `backend/` | `uv run pytest -q` | `N passed` with no `failed` or `error` (needs the database running) |
| Backend lint (style and common mistakes) | `backend/` | `uv run ruff check .` | `All checks passed!` |
| Backend formatting | `backend/` | `uv run ruff format --check .` | `... files already formatted` |
| Backend types | `backend/` | `uv run mypy app` (add `evals` to also check the eval runner) | `Success: no issues found` |
| UI tests | `frontend/` | `npm test` | `Tests  N passed`, none failed |
| UI lint / types | `frontend/` | `npm run lint` then `npm run typecheck` | no output means OK |
| Everything at once | project folder | `.\scripts\check.ps1` | ends with `All checks passed.` |
| Browser demo test | `frontend/` | `npm run e2e` (first time: `npx playwright install chromium`) | `8 passed` (about 1 minute) |

**Run one test file or one test:**
```powershell
uv run pytest -q tests/domain/test_citations.py
uv run pytest -q tests/domain/test_citations.py -k "met_without_chart_citation"
```
If the output says only `deselected` and nothing `passed`, your `-k` filter matched no test: check the name.

**Reading a failing test:** pytest prints the test name, the line, and an `E` line showing what was expected and what it got, e.g. `E  assert 'NEEDS_HUMAN_REVIEW' == 'READY_FOR_REVIEW'`. Usually the left side is what the code produced. Open the test file at that line to see what it checks, then the code it calls.

**The golden set** (`uv run python -m evals.run --provider nim`, in `backend/`) runs 15 known cases against the real model and prints a scorecard. It uses your API key and takes a while (one recorded run averaged about a minute per case). Run it after you change a prompt, the criteria or the retrieval. Results are saved in `evals/results/` in the project folder.

---

## 7. Debugging: finding out why

Work from the outside in: **what does the screen say → what does the audit trail say → what do the logs say → what does the database hold → which code made the decision.**

### 7.1 The audit trail (start here)
On the case page, open **Audit trail**. Each agent step shows what it did. Expand **Technical details** on a step to see exactly what went in and came out, including the model's raw answer. For "why is this rule Unknown?", look at the rule on the case page: **Why not verified** gives the plain reason (for example "the quoted policy text wasn't found in the policy"), and hovering over it shows the raw note. The golden-set results files also save each Unknown's reason (`unknown_reasons`).

### 7.2 The logs
- **In the UI:** the case's **Logs** tab.
- **In the API:** http://127.0.0.1:8000/logs?case_id=CASE-ID (also `level=warning`).
- **The file:** `logs/app.jsonl` in the project folder (older lines roll over to `app.jsonl.1` to `.3`). One JSON object per line. Search it in PowerShell, from the project folder:
  ```powershell
  Select-String -Path logs\app.jsonl* -Pattern "case-1234567890ab" | Select-Object -Last 20
  Select-String -Path logs\app.jsonl* -Pattern '"level": "error"' | Select-Object -Last 20
  ```
- Logs never contain patient names, only IDs and statuses.

### 7.3 The database
Open a database prompt:
```powershell
docker compose exec db psql -U priorauth -d priorauth
```
Useful queries (type `\q` to leave):
```sql
SELECT id, status, created_at FROM cases ORDER BY created_at DESC LIMIT 10;
SELECT case_id, from_status, to_status, actor, reason FROM case_transitions WHERE case_id = 'CASE-ID' ORDER BY id;
SELECT id, case_id, status, attempts, last_error FROM jobs ORDER BY id DESC LIMIT 10;
SELECT criterion_id, status, verified, verification_note FROM criterion_results ORDER BY id DESC LIMIT 20;
```
The database stores states in capitals (`NEEDS_HUMAN_REVIEW`, `READY_FOR_REVIEW`, `NOT_MET`, `NO_PA_REQUIRED`); the UI shows them as labels (Needs human review, Ready for review, Criteria not met, No PA needed).

### 7.4 The API by hand
http://127.0.0.1:8000/docs is an interactive page listing every endpoint. You can call one with **Try it out**. Write endpoints need the `X-Acting-User` header (e.g. `maitri`).

### 7.5 Reading the code that made a decision
Follow a case through these files, in order:
1. `backend/app/api/events.py`: the order arrives and a case and a job are created.
2. `backend/app/worker/loop.py`: the worker picks up the job.
3. `backend/app/workflow/graph.py`: the steps in order.
4. `backend/app/domain/pa_requirements.py`: "PA needed?" per drug.
5. `backend/app/workflow/evaluate.py`: the LLM call and its checks.
6. `backend/app/domain/citations.py`: the word-for-word quote checks.
7. `backend/app/domain/routing.py`: which queue state the case lands in.

To see a value while debugging, add a temporary `print(...)`. Output from workflow code shows in the worker window (Terminal 2); output from API code shows in Terminal 1. The API reloads itself when you save; the worker doesn't, so stop it (Ctrl+C) and start it again. Remove the `print` before committing.

---

## 8. Troubleshooting: common problems and fixes

| Symptom | Likely cause | Fix |
|---|---|---|
| `docker: command not found`, or "cannot connect to the Docker daemon" | Docker Desktop isn't running | Start Docker Desktop, wait, retry |
| Tests or the API hang for minutes when connecting to the database | `.env` has `localhost` in `DATABASE_URL` (Windows tries IPv6 first) | Change it to `127.0.0.1` in `.env` |
| A case stays in *Checking* for more than 3 minutes | The worker isn't running, or it crashed | Look at Terminal 2. Restart it with `uv run python -m app.worker` |
| A case goes to *Needs human review* with every criterion Unknown and "the assistant couldn't reach the AI model" | The free model timed out, or the API key is wrong | In Audit trail, open the `evaluate_criteria` step's "Inputs and output" and look for a timeout or provider error. Check the keys in `.env`. Then, in **Next step**, choose **Re-check the case**, type a reason, and click **Resolve** |
| `sync_registry.py` says a document is `missing` or `hash_mismatch` | A policy file isn't in `data/policies/`, or it's a different version | Download it from the URL in `data/sources.md` |
| Criteria show `refused_...` after the sync | A criteria file's quote isn't word-for-word in its policy, or it isn't signed off | Run `uv run python ../scripts/check_criteria.py` (in `backend/`); it names the quote |
| `alembic upgrade head` fails, or "column ... does not exist" | Your database ran an older version of a migration | Reset it with the README's reset block. **This deletes all local demo cases** (and the test databases, which rebuild themselves) |
| Demo case 5 shows no **Simulate regimen change**, or no drift | It already ran once on this database | Reset the database (row above, deletes local cases), then run `seed_demo.py` |
| `npm` / `npx` / `check.ps1`: "running scripts is disabled on this system" | PowerShell's script setting | See the note at the top of this guide |
| Playwright: "Executable doesn't exist" | The test browser isn't downloaded | `npx playwright install chromium` (in `frontend/`) |
| The UI shows "Couldn't load …" | The API isn't running, or it's on a different port | Look at Terminal 1; check http://127.0.0.1:8000/health |
| The UI is blank | A JavaScript error | Press F12 in the browser, open **Console**, and read the red error |
| `npm run e2e` fails on the drift test | It reused a database where drift already ran | `npm run e2e` rebuilds it each time; if you ran Playwright directly, run `npm run e2e` instead |
| A test in `tests/llm/test_e2e_recordings.py` fails | A prompt, the criteria or a chart changed, so the recorded answers are stale | In `backend/`: `uv run python ../scripts/record_e2e_llm.py`, then commit the new `data/recorded-llm/e2e.json` |
| `uv` or `npm` not found | The tool isn't installed, or PowerShell was opened before it was installed | Reopen PowerShell; see README setup |

---

## 9. Making changes safely

**General rule:** make one change, run the checks (section 6), then commit. If a test fails, fix the code, not the test.

- **A setting** (thresholds, timeouts, model names): edit `config/settings.yaml`, restart the API and the worker. Changes to `.env` (keys, database URL) also need a restart; `.env` is never committed.
- **A policy rule** (criteria YAML in `data/criteria/`): **nothing detects an edit to a signed-off file**, so whoever edits it must have it re-reviewed, and the reviewer updates `reviewed_by` / `reviewed_on`. After editing, run `uv run python ../scripts/check_criteria.py`, then `sync_registry.py`, then `record_e2e_llm.py` (section 8).
- **A prompt:** never edit an existing file in `prompts/`. Copy it to the next version (e.g. `criterion_eval.v4.md`), change `PROMPT_VERSION` in `backend/app/workflow/evaluate.py`, rerun `record_e2e_llm.py` (or a test fails), and rerun the golden set.
- **The database schema:** add a new migration (`uv run alembic revision -m "what changed"`), never edit an existing one.
- **The UI:** edit files in `frontend/src/features/`. Vite reloads the browser automatically. Run `npm test` after.

---

## 10. Git basics for this project

- **See what changed:** `git status`, `git diff`.
- **Save a change:** `git add <files>`, then `git commit -m "what and why"`.
- **Branches:** work happens on `feat/NN-name` branches, never directly on `main`. Switch with `git checkout <branch>`.
- **The PR stack:** each feature branch builds on the previous one. Merge pull requests on GitHub bottom-up (oldest first) with **Create a merge commit**. The order is in the README.
- **The activity log** (`docs/journal/activity.jsonl`) is written automatically and isn't in git. Before switching to an old branch, check it doesn't track that file: `git ls-tree -r --name-only <branch> docs/journal/`. If it lists `activity.jsonl`, switching would overwrite your log: copy `docs/journal/activity.jsonl` somewhere safe first, and copy it back after switching.

---

## 11. How the AI parts work (RAG and LLMs, plainly)

- An **LLM** is a model that reads text and writes text. Here it reads the criteria and the chart and answers, for each criterion: met, not met, missing evidence or unknown, with quotes.
- We **never trust its answer as is.** Code checks that each quote really is in the policy and in the chart. If not, the criterion becomes Unknown.
- **RAG** (retrieval-augmented generation) means looking up the right passages of a document to ground an answer. The policies are split into **chunks** (short passages), each stored with an **embedding** (a list of numbers representing its meaning) so similar text can be searched. In this project, the citation for each criterion is the chunk(s) that contain the reviewed criterion text, chosen by code.
- **FakeLlm** and **recorded mode** replace the real model in tests, so tests are free and give the same answer every time.

---

## 12. Where to read more (official docs)

- Python: https://docs.python.org/3/tutorial/
- uv: https://docs.astral.sh/uv/
- FastAPI: https://fastapi.tiangolo.com/tutorial/
- pytest: https://docs.pytest.org/en/stable/getting-started.html
- PostgreSQL: https://www.postgresql.org/docs/current/tutorial.html
- Docker Compose: https://docs.docker.com/compose/
- React: https://react.dev/learn
- Vite: https://vite.dev/guide/
- Playwright: https://playwright.dev/docs/intro
- Project documents: [PRD](01-prd.md), [design](02-design.md), [task list](03-tasks.md), [production readiness](05-production-readiness.md), [build journal](BUILD_JOURNAL.md), [review queue](REVIEW_QUEUE.md)

---

## 13. Glossary

**Technical**
- **API:** the server the UI talks to (here: FastAPI, at `:8000`).
- **Adapter / port:** a port is an interface for an outside system; an adapter is one implementation of it. `Mock*` adapters are stand-ins for the demo.
- **Alembic / migration:** a versioned script that changes the database's structure.
- **CI:** GitHub Actions runs the checks on every pull request.
- **Docker / container:** runs a program (here Postgres) in an isolated box.
- **EHR (electronic health record):** the clinic's system holding the patient's chart and the doctor's orders.
- **Embedding:** numbers that represent a text's meaning, for similarity search.
- **FHIR:** the standard format for health records; the synthetic charts use it.
- **LLM:** large language model (the AI model).
- **Lint:** an automatic check for style and common mistakes.
- **npm / Node.js:** the JavaScript package tool and runtime used by the UI.
- **pgvector:** the Postgres extension that stores embeddings.
- **Prompt:** the text sent to the LLM.
- **pytest:** the Python test runner.
- **RAG:** look up the relevant document passages, then use them to answer.
- **uv:** installs Python and the project's Python packages.
- **Vite:** the tool that serves the React app while you develop.
- **Worker:** the background program that runs case workflows.

**Domain**
- **PA (prior authorization):** the insurer's approval *before* treatment. A **claim** is the bill *after* treatment.
- **Criterion:** one rule in an insurer's policy (e.g. "stage IV").
- **HCPCS (Healthcare Common Procedure Coding System) code:** the billing code for a drug (e.g. J9271 for Keytruda).
- **NCCN (National Comprehensive Cancer Network):** publishes the cancer-treatment guideline insurers rely on; not public, so the FDA label stands in.
- **FDA:** the US drug regulator; its drug label lists approved uses.
- **Biologic:** a drug made from living cells (e.g. antibodies like Keytruda, Avastin). **Biosimilar:** a near-copy of a biologic (Mvasi for Avastin).
- **PRD:** product requirements document (`docs/01-prd.md`).
- **Drift:** a change to an approved regimen that the approval doesn't cover.
- **CoverMyMeds:** the service that actually submits PA requests (mocked here).

More domain terms are in the [demo script](demo-script.md#words-used-below).
