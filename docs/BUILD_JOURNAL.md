# Build Journal

Append-only. Each entry records what Maitri asked or decided and what Claude did. Format is defined in [CLAUDE.md](../CLAUDE.md).

---

### 2026-11-29 13:02 — 01-prd — PRD interview, source check, PRD draft

**Maitri asked/decided:**
- Asked for a PRD interview in small batches, then a ~10-bullet summary to approve, then the PRD draft. Created branch `phase-1-prd`.
- **Users:** the PA coordinator is the primary persona. The care team only receives notifications. A review screen for the oncologist or nurse is a later phase. Confirmed Claude's description of today's workflow.
- **Scope:** UHC and Aetna **commercial** only, plus one traditional Medicare "no PA required" patient. Medicare Advantage is out (it needs its own policies). Stretch: the CMS Coverage API. Asked Claude to check which drug × insurer combinations the PDFs actually cover before locking scope.
- **Regimen:** split the full regimen and show "No PA needed" for backbone drugs. After seeing the PA lists, she refined this: decide per drug from each plan's real list, showing the contrast between Aetna (no PA for the backbone) and UHC (PA for every drug, bundled into one regimen request).
- Asked whether public documents could make the demo closer to real, and whether a brain-tumour use case would help. Accepted Claude's recommendation:
  - keep lung/colorectal, pembrolizumab/bevacizumab, UHC/Aetna
  - add the real PA lists and Aetna's bevacizumab policy
  - Cigna/Anthem as a backup
- **NCCN gap:** use public FDA labels as the stand-in and mark the NCCN criterion "needs human verification".
- **Patients:** Synthea in FHIR format with a scripted per-case overlay in the repo. Time-boxed to ~2 h, with hand-written FHIR JSON as the fallback, to be noted in the journal.
- **No brain metastases.** Keep the lung case simple.
- **CoverMyMeds:** mock handoff plus a "simulate insurer decision" button, clearly labelled as a simulation.
- **UI:** outbox and audit trail become tabs inside case detail instead of separate views. The UI should be **polished** (this changes 00-idea, which had polish out of scope). Remind her to install the frontend-design plugin before the build phase.
- **Metrics:** golden set of **10–15 cases** with edge cases (policy silent, conflicting chart, unsupported insurer or drug), plus a metric for correctly answering "unknown".
- **Priorities:**
  - Must: the 4 core cases, citations, "unknown" behaviour, human approval, golden set
  - Should: polished UI, drift case, Synthea
  - Could: CMS API, Cigna backup, Aetna preferred-biosimilar rule
- Document requests: the agent drafts them and picks the recipient; the coordinator reviews and sends. Confidence: High/Medium/Low with reasons, numeric score in the audit trail, thresholds in config. Site of care is out of scope. Record every source URL with its retrieval date.
- **Drift case:** move to UHC (FOLFOX + Mvasi approved → FOLFIRI + Mvasi), citing UHC's new-authorization rule. Keep Aetna Keytruda → Keytruda Qlex as a golden-set edge case. Show the policy version and "as of" date on every citation. Policy-change monitoring is production work. Add the plan-in-program flag and the "confirm against the member's benefit document" note.
- **Approved the summary with three PRD changes:**
  1. a "What already exists" section that frames the gaps as hypotheses to validate
  2. seed the drift case's existing approval as test data
  3. expand the production work list and use it to seed 05-production-readiness

**Claude did:**
- Ran the interview in 5 batches (18 questions), with plain-language explanations per CLAUDE.local.md.
- **Coverage check of `data/policies/`:**
  - The UHC PDF (policy 2026D0030AR, effective 09/01/2026) covers both drugs. Its clinical criteria defer to the NCCN Compendium. Its only explicit criterion for these drugs is the preferred-product rule (Mvasi preferred over Avastin and the other biosimilars).
  - The Aetna PDF is CPB 0890, **pembrolizumab only**, confirming Maitri's hunch. It is a 161-page "Microsoft Print to PDF" file with no text layer. Claude OCR'd it in the scratchpad with Windows' built-in PDF and OCR APIs; no repo files were changed.
- **Web search and reading** of public UHC and Aetna pages (with Maitri's OK), using a `web-fetch` subagent and local text extraction of the Aetna precert PDF. Findings:
  - UHC requires PA for all injectable chemo (J9000–J9999, Q codes, leucovorin J0640), reviewed per regimen.
  - UHC states the drift rule ("adding a new injectable chemotherapy drug… will require new authorization").
  - Aetna's precert list (updated 12/01/2026) requires PA for Keytruda, Keytruda Qlex, Avastin and the biosimilars, but not for generic carboplatin, pemetrexed, oxaliplatin, fluorouracil or leucovorin.
  - Aetna CPB 0685 covers bevacizumab for CRC and non-squamous NSCLC.
- Wrote `docs/01-prd.md`, seeded `docs/05-production-readiness.md`, and started this journal.
- Saved a Claude memory to remind Maitri about the frontend-design plugin before the build phase.

**Claude proposed, Maitri changed/rejected:**
- Claude proposed a lung case with brain metastases. Maitri rejected it ("keep the lung case simple").
- Claude proposed six separate views. Maitri changed outbox and audit trail into tabs inside case detail, and moved the UI from unpolished to polished.
- Claude proposed the 5 demo cases as the golden set. Maitri expanded it to 10–15 cases with edge cases and added the "correct unknown" metric.
- Claude first proposed an Aetna drift case (Keytruda → Keytruda Qlex). Maitri asked for UHC's drift rule to be cited, so Claude proposed moving drift to UHC. Maitri accepted and kept the Aetna case as a golden-set edge case.
- Claude first proposed a `MockCompendium` for the NCCN gap. After reading that UHC's policy itself falls back to FDA labelling, Claude proposed FDA labels as the stand-in, and Maitri accepted.
- Correction by data, not by either party: Claude's early assumption that backbone chemo needs no PA held only for Aetna. The UHC PA page showed every injectable chemo drug needs PA, and Maitri updated the decision.

**Verification:** No code, so no tests. The source facts were checked against the documents: UHC PDF text, Aetna CPB 0890 via OCR, the UHC PA page and Aetna CPB 0685 via web fetch, and the Aetna precert list via text extraction. Not yet verified:
- whether the UHC PDF URL serves the same version as the in-repo file
- the scrambled UHC pembrolizumab table, left for the `policy-analyst` subagent
- the CPB 0685 dates, which came from a model summary rather than verbatim text

**Production note:** All payer documents are public. NCCN is replaced by an FDA-label stand-in. EHR, eligibility, CoverMyMeds and notifications will be `Mock*` adapters. Production needs are listed in `docs/05-production-readiness.md`. Open questions are in PRD §13.

### 2026-11-29 13:18 — 01-prd — Phase gate: PRD approved, sources downloaded

**Maitri asked/decided:**
- **"Approved"** Phase 1.
- Chose Claude's proposal for the NCCN gap: a "Met (FDA-label stand-in)" result with a required coordinator checkbox confirming NCCN before approval, recorded in the audit trail.
- Assigned two items to the design phase: finding the CMS source for "no PA required", and confirming the UHC URL by matching the policy number and effective date to her file.
- Approved golden-set cases G7–G15 as written.
- Asked Claude to download the Aetna bevacizumab policy, the Aetna PA list and UHC's PA page into `data/policies` and record their retrieval dates.
- Asked Claude to commit, push and open a PR into `main`. She will review and merge it.

**Claude did:**
- Downloaded three public documents (all HTTP 200) on 2026-11-29:
  - `aetna-cpb-0685-bevacizumab.html`
  - `aetna-2026-precert-list.pdf`
  - `uhc-oncology-injectable-chemo-pa.html`
- Checked each file contains the expected content:
  - CPB 0685 has its "Requires Precertification" note
  - the precert list is "Updated December 1, 2026" and lists Keytruda (J9271)
  - the UHC page has its "new authorization" and "NCCN regimens" text
- Confirmed the CPB 0685 dates verbatim (effective 05/14/2004, last review 04/07/2026, next review 01/28/2027). The earlier entry had flagged these as coming from a model summary.
- Updated `docs/01-prd.md`:
  - marked the phase approved
  - added FR-4a and the "Met (FDA-label stand-in)" result
  - FR-13 now records the checkbox in the audit trail
  - marked G7–G15 approved
  - turned §12 into a source register with local file, retrieval date and SHA-256 hash
  - marked §13 items as resolved or assigned to design
- Committed the Phase 1 docs to `phase-1-prd` and pushed.

**Claude proposed, Maitri changed/rejected:** None this step. Maitri adopted the FDA-label stand-in + checkbox proposal as written.

**Verification:** No code. Downloaded files were checked by grepping for key phrases and hashed with SHA-256. `data/policies/` is gitignored (an existing `.gitignore` rule), so the policy files are **not** in the commit. The PRD's source register is the record of where they came from. The GitHub CLI (`gh`) isn't installed on this machine, so Claude couldn't open the PR from the CLI.

**Production note:** Policy files are fetched by hand and recorded with a hash. Production needs scheduled re-fetching, version comparison and alerts on change (policy-change monitoring, in `05-production-readiness.md`).

### 2026-11-29 13:27 — 01-prd — README kept current at every phase gate

**Maitri asked/decided:** "keep the readme updated after every phase as well so if I am collaborating I know whats happening, add that as a rule to claude.md"

**Claude did:**
- Added a rule to `CLAUDE.md` under "How we work": at every phase gate, before asking for "approved", update `README.md` with:
  - the current phase and status
  - what each phase produced, with links
  - key decisions so far
  - what's next
  - open items
- Rewrote `README.md` with a project-status table, the key PRD decisions, open items, a repo guide, and a setup placeholder.

**Claude proposed, Maitri changed/rejected:** None.

**Verification:** Docs only. Links point to files that exist.

**Production note:** None.

### 2026-11-29 14:18 — 02-design — Design interview and design doc draft

**Maitri asked/decided:**
- Started Phase 2 on branch `phase-2-design`.
- Assigned items closed:
  - the UHC URL is confirmed (identical SHA-256)
  - the CMS source for "no PA required" is found
- **Patients:** asked "Can we not use this?" about the Synthea downloads page. Decided to use the 100-patient FHIR R4 sample, commit only about 15 trimmed patients plus the overlay script, and keep the 36 MB download out of git.
- **Stack:** **Option B** (Python + FastAPI + Postgres/pgvector in Docker), "with just 1 change": no Java. Asked why Docker rather than native Postgres, then chose Docker.
- **Agent shape:** a workflow. **Policy knowledge:** the checked list plus RAG for quotes.
- **Models:** asked for free alternatives to the paid Anthropic API, explored Hugging Face, the Azure free credit, then Groq, Cerebras, OpenRouter and NVIDIA NIM. Decided: **NIM primary, OpenRouter backup, Ollama fallback**.
- Embeddings: local open-source model. UI: React + TS + Vite + Tailwind + shadcn/ui.
- Asked for the LangGraph vs plain Python trade-offs in detail ("leaning towards langraph"), then decided: **"Go with LangGraph used your way"**.
- Postgres job table; YAML criteria with `reviewed_by`; "Acting as" picker; strict citation checks.
- Will do all installs and sign-ups herself, and asked for step-by-step instructions before the build.

**Claude did:**
- Verified the UHC URL by download and hash. Found and saved the CMS PA initiatives page and the CMS outpatient PA list to `data/policies/`.
- Checked this machine: Node 24 and git only. No Python, Java or Docker. 12 GB RAM, 4-core CPU, integrated GPU.
- Researched the free model options from provider sources:
  - Azure credits can't pay for Claude on Foundry
  - Hugging Face's free tier is about $0.10/month
  - Cerebras is now a $5 trial
  - OpenRouter allows 50 free requests/day (1,000 after $10)
  - NIM is free and rate-limited, for prototyping
  - Groq's limits are too tight for our prompt sizes
- Read the Synthea downloads page and its licence.
- Wrote:
  - `docs/02-design.md`
  - `data/sources.md` (the source register moves here from PRD §12)
  - `.claude/agents/`: `reviewer.md`, `policy-analyst.md`, `evaluator.md` (CLAUDE.md referenced them but they didn't exist)
  - `.env.example`
  - the README status and setup instructions
  - updates to `docs/05-production-readiness.md`
- Changed:
  - CLAUDE.md: `policy-analyst` now writes to `data/criteria/`, since `data/policies/` is gitignored (approved with design Q3)
  - `.gitignore`: added `data/patients/raw/`

**Claude proposed, Maitri changed/rejected:**
- Claude recommended Option A (all TypeScript, SQLite). Maitri chose Option B.
- Claude recommended plain Python over LangGraph. Maitri chose LangGraph, with Claude's guardrails.
- Claude's first model recommendation was Claude Opus 5.5 (paid). Maitri asked for free options, and the free provider chain replaced it. No Claude adapter is planned (she chose option a, without the Claude comparison).
- Claude's first patient plan was running Synthea locally with a portable Java. Maitri pointed to the downloadable sample, which needs no Java.
- Design details labelled "Proposal" in 02-design.md are still to be approved:
  - repo layout
  - routing priority rule
  - confidence rules
  - provider failover
  - API and table details
  - build-plan outline

**Verification:** Docs and config only, no application code. Source files hashed. The UHC URL was verified by identical SHA-256.

**Production note:** Free LLM tiers are for synthetic data only. Production needs a BAA-covered or self-hosted model. See `docs/05-production-readiness.md`.

### 2026-11-29 15:23 — 02-design — Actioned Maitri's PR #3 review comments

**Maitri asked/decided:** "check PR #3". She left 7 inline review comments on PR #3. Claude read them through the public GitHub API, acted only on comments from `maytreecodes`, and replied in chat, not on GitHub, per her earlier choice.
1. `evaluator.md`: "Can we change the development process to be TDD? … This should cover edge cases for each task."
2. `policy-analyst.md` (`reviewed_by: null`): "What does this mean?"
3. `02-design.md` (`build_packet`): "Wouldn't this use LLM?"
4. `02-design.md` (persistence): "Should we add insurers and drugs table for scalability … maybe replicating sources.md in the database layer?"
5. `02-design.md` (logging): "Should we add an api endpoint through which we can see the logs?"
6. `02-design.md` (testing): "We need playwright smoke test."
7. `02-design.md` (build plan): "We need simulation button to trigger EHR order and that should automatically simulate a patient from synthea? How would that work?"

**Claude did:**
- **Synced the branch.** Fast-forwarded `phase-2-design` to Maitri's commit `8f1c94b` (activity log). Checked that her committed log lines were an exact prefix of the local file before restoring the newer local lines, so nothing in the hook log was lost or edited.
- **(1) TDD:**
  - CLAUDE.md now has a red/green/refactor rule. Each task in 03-tasks lists its test cases and edge cases first, and the failing run is recorded in the journal. The minimum edge-case list is in CLAUDE.md.
  - 02-design §15 and §19 updated.
  - The `reviewer` now checks the listed cases and the red run.
- **(2)** Reworded `policy-analyst.md` rule 6 and the design's YAML comment to explain that `reviewed_by`/`reviewed_on` are the human sign-off. No change in behaviour.
- **(3)** `build_packet` stays deterministic. The design now says why: no LLM after the citation check, so nothing unverified reaches the insurer. Claude offered an optional LLM-drafted clinical summary as a follow-up question; it is not added.
- **(4)** Added a **coverage registry** to 02-design §11 (Proposal):
  - tables: `payers`, `plans`, `drugs`, `drug_codes`, `policy_documents` (sources.md in the database), `policy_coverage`, `criteria_sets`, `pa_requirement_rules`
  - `sync_registry.py` loads them from the reviewed files in git, which stay the source of truth in the prototype
  - a `GET /registry/coverage` endpoint and a Coverage page
- **(5)** Added `GET /logs` (dev only, behind `expose_logs_api`, off in production), a rotating `logs/app.jsonl` file, and a Logs tab in case detail. Explained logs vs audit trail. Added `logs/` to `.gitignore`.
- **(6)** Playwright end-to-end smoke test is now **required** (was a stretch goal). It runs deterministically against `FakeLlm`/recorded responses. Added as build task 14.
- **(7)** Added design §13.1:
  - patients are prepared ahead of time; Synthea doesn't run on click
  - "Simulate EHR order" opens a dialog with demo-scenario cards and a custom/randomise order
  - it posts a real event to `/events/ehr-order`
  - plus "Simulate regimen change" (drift) and "Resend last event" (idempotency)
  - new endpoints `GET /simulation/scenarios` and `POST /simulation/ehr-order`
- Updated README key decisions (TDD and Playwright).

**Claude proposed, Maitri changed/rejected:** The Playwright smoke test was a stretch goal in Claude's draft; Maitri made it required. The development process changed to TDD at her request. The coverage registry and the logs endpoint were her suggestions; their details are labelled Proposal.

**Verification:** Docs and config only. Checked that every edit landed (grep for "PR #3" in 02-design.md).

**Production note:** In production the registry is written by an admin review workflow, and logs go to a central platform with access control. The logs API is off in production.

### 2026-11-29 15:25 — 02-design — Clinical summary added as a Could

**Maitri asked/decided:** "Yes, add the clinical summary as a Could". This answers the follow-up question from PR #3 comment 3 (`build_packet`).

**Claude did:**
- Added **FR-20** to the PRD's Could list, marked as Maitri's 2026-11-29 decision. It's an AI-drafted clinical summary that uses only verified facts, is reviewed and edited by the coordinator, and is attached only on approval.
- Added a `draft_clinical_summary` node to 02-design §7. Every sentence must cite verified result IDs, and code drops any sentence without a valid citation.
- Added build task 16, listing the Could items in priority order: FR-20, FR-17, FR-19, FR-18.

**Claude proposed, Maitri changed/rejected:** Claude proposed the summary in the PR #3 reply. Maitri accepted it as a Could. The priority order of the Could items is Claude's proposal.

**Verification:** Docs only.

**Production note:** Production would use the payer-specific letter-of-medical-necessity templates CoverMyMeds supports, with the same verified-facts-only rule.

### 2026-11-29 15:31 — 02-design — Phase gate: design approved

**Maitri asked/decided:** **"approved"** for Phase 2. This includes every item labelled "Proposal" in 02-design.md:
- repo layout
- routing priority
- rule-based confidence
- provider failover
- table and API details
- coverage registry, logs API and simulation-flow details
- build-plan outline and the order of the Could items

**Claude did:**
- Marked 02-design.md approved.
- Filled in CLAUDE.md "Stack and commands" with the stack and the **planned** commands. Build task 1 creates them, and the section is updated if any change.
- Replaced the design's `make check` with a single check script, since Windows has no `make`.
- Updated the README status (phase table, open items).

**Claude proposed, Maitri changed/rejected:** None at the gate.

**Verification:** Docs only.

**Production note:** No change. See `docs/05-production-readiness.md`.

### 2026-11-29 16:42 — 03-build — Setup verified, downloads, guardrails and the PR process before the unattended build

**Maitri asked/decided:**
- **Setup:** did all of it herself (uv + Python, WSL2 + Docker Desktop with the 4 GB `.wslconfig` cap, Ollama, NVIDIA NIM and OpenRouter keys in `.env`). No restart was needed after `wsl --install`.
- Asked how the build could run while she's away, with updates and urgent reviews from her phone. Turned on **Remote Control**.
- Asked what she could do herself to make the setup run smoothly, then "Continue the downloads".
- **PRs:** asked Claude to push branches and open PRs broken down by features. Installed and logged in to `gh` with the `workflow` scope. Accepted that PRs show under her account, labelled "Opened by Claude Code on Maitri's behalf". Said yes to CI and yes to the permission settings.
- Asked Claude to "make sure claude.md has all the safety checks in place so claude doesnt go rouge".
- **Answers:**
  - **1b**: a demo switch for unreviewed criteria
  - **2 ok**: about 3 live golden-set runs
  - **3 yes**: push notifications
  - **4 no**: no claude.ai status page
- Asked for the journal and repo to be updated with everything finalized, whether the frontend-design plugin is needed, and which open apps to close.

**Claude did:**
- **Verified setup** without printing secrets:
  - tool versions: uv 0.13.10, Python 3.12.16, Node 24.18, Docker 29.9.3 (4 GB / 4 CPU cap confirmed, hello-world ran), Ollama 0.40.19, gh 2.106 (`maytreecodes`, scopes include `workflow`)
  - `.env` is present and gitignored; both keys are set (checked by length and prefix only)
  - a NIM chat request returned HTTP 200; OpenRouter's key endpoint returned `is_free_tier=true`
  - PRs #3 and #4 are merged
- **Downloads** (Maitri's OK):
  - `pgvector/pgvector:pg17`
  - the Synthea 100-patient FHIR R4 sample (114 files, gitignored, SHA-256 in `data/sources.md`)
  - the fastembed `BAAI/bge-small-en-v1.5` model (tested: 384 dimensions)
  - Playwright 1.65.1 + Chromium
  - Ollama `qwen3:4b` (tested: about 28 s for one word, and it leaks reasoning)
  - the main Python packages into the uv cache (versions pinned in 02-design §15)
- Recorded that NIM's `nemotron-3.5-lightning` returns reasoning inside the reply, so the adapter must strip it.
- **CLAUDE.md** (Maitri asked; the later edits were approved through permission prompts):
  - a new **"Git and pull requests"** section: stacked `feat/*` PRs; Claude never pushes to main, force-pushes, merges, approves, comments or deletes branches
  - a new **"Guardrails for unattended work"** section: scope, never-without-approval actions, secrets and data, live-AI limits, when-stuck procedure, trail per task
  - the **demo-switch exception**
  - the CI line in "Stack and commands"
- **`.claude/settings.json`**: allow / ask / deny permission rules added, with the existing journal hooks kept. Tested: a `git push origin main --dry-run` was **denied**. Because of the deny rules, settings and hooks can now only be changed by Maitri.
- Updated:
  - `docs/02-design.md`: D13 (stacked PRs + CI) and D14 (demo switch), observed model behaviour, pinned versions, CI, build task 0
  - `README.md`: status, delivery process, safety, setup done
  - `docs/05-production-readiness.md`: demo switch must be removed; CI row
  - `data/sources.md`: the Synthea dataset
  - `.env.example`: `DEMO_ALLOW_UNREVIEWED_CRITERIA=false`
- New: `docs/REVIEW_QUEUE.md`.
- Updated Claude memory: Claude now pushes `feat/*` and opens PRs; only Maitri merges.
- **Laptop:** listed open apps by memory (about 2 GB free of 11.7 GB) and suggested closing Chrome (about 1.9 GB), GitHub Desktop, Snipping Tool and Settings, while keeping VS Code, Docker Desktop and Claude.
- **frontend-design plugin:** advised it isn't required (shadcn/ui plus Playwright screenshots for visual checks). It stays an optional item in the review queue.

**Claude proposed, Maitri changed/rejected:**
- Claude recommended keeping the strict criteria rule (1a). **Maitri chose the demo switch (1b).** Claude added two safeguards to the switch as **Proposals**: it is off by default, and handoff is blocked for any case that used unreviewed criteria.
- Claude offered a claude.ai status page. Maitri declined (4 no).
- Claude's initial plan was local commits only. Maitri asked for pushed, feature-by-feature PRs.

**Verification:** Settings JSON validated (39 allow, 8 ask, 38 deny rules). The deny rule on pushing to main was confirmed by a blocked dry run. Docs only; no application code yet.

**Production note:** Free LLM tiers and the demo switch are prototype-only. See `docs/05-production-readiness.md`.

### 2026-11-29 17:08 — 03-build — Task list + Task 1: project skeleton and CI
**Maitri asked/decided:** "go" (start the unattended build as stacked feature PRs).
**Claude did:**
- `docs/03-tasks.md`: tasks 1–16 from design §19, each with its test cases and edge cases listed first, one PR per task.
- Task 1 on `feat/01-skeleton`:
  - `backend/` uv project, versions pinned (`pyproject.toml`, `uv.lock`). Added beyond the pinned list: `uvicorn`, `pyyaml`, `httpx` (test client), `types-pyyaml` — needed to run the planned commands and read `config/*.yaml`.
  - `app/config.py`: typed settings from `config/settings.yaml` + env/.env. Demo switch and `auto_submit` default false and are strict booleans; unknown keys rejected; secrets are `SecretStr` and never in `repr`/dumps.
  - `app/logging_setup.py`: JSON lines with `case_id`; PHI-like keys redacted (substring, any depth); exceptions logged as type + frames only.
  - `app/logs_reader.py` + `GET /logs` (case/level/since/limit, off via `expose_logs_api`), `GET /health` (DB up/down, demo switch state).
  - Alembic (`0001` enables pgvector, offline `--sql` mode), `docker-compose.yml` (pgvector/pg17, localhost-only port).
  - `scripts/check.sh` / `scripts/check.ps1`, `.github/workflows/ci.yml` (Postgres service, no secrets), `.gitattributes`.
**Claude proposed, Maitri changed/rejected:** none yet. Proposal: `app.main:app` is created lazily (module `__getattr__`) so the planned `uvicorn app.main:app` command is unchanged and importing the module in tests doesn't read a developer's `.env`.
**Verification:**
- Red: `uv run pytest` → `ModuleNotFoundError: No module named 'app'` before any app code. Second red after review: the new reviewer-driven tests failed (offline migration hung trying to connect; exception text leaked into the log file via the stdlib formatter; malformed DB URL test failed).
- Green: 58 passed (incl. 4 integration tests on Docker Postgres), ruff + `mypy --strict` clean, both check scripts pass. Live: `uvicorn app.main:app` → `/health` `{"db":"up","demo_allow_unreviewed_criteria":false}`.
- `reviewer` subagent: 8 findings, all fixed — (must) naive `since` caused 500 → read as UTC; (must) test fixture could drop any DB → refuses names not ending `_test`; redaction gaps (nested/substring/exceptions/pre-config); Postgres exposed on all interfaces; settings read at import; YAML errors/unknown keys/loose bools; DB URL with password in tracebacks; no offline migrations.
**Production note:** `GET /logs` is a demo convenience (off in production; logs go to a central platform). Local Postgres password is a throwaway dev value; production uses a secrets vault.

### 2026-11-29 17:39 — 03-build — Task 2: LLM adapter, failover, FakeLlm, model choice
**Maitri asked/decided:** (continuing the unattended build; NIM → OpenRouter → Ollama was her design decision D6.)
**Claude did:** on `feat/02-llm-adapter`:
- `app/ports/llm.py`: `ChatBackend` / `LlmClient` port; `LlmSuccess` / `LlmFailure` results (a structured call never raises).
- `app/adapters/llm/`: `OpenAICompatibleChat` (official `openai` client, which uses `httpx2`), `ProviderChain` failover, `RateLimiter`, `parsing` (strips `<think>` reasoning, fences, prose; picks the top-level object that passes the schema), `StructuredLlm` (one retry with the error, then fail safe), `FakeLlm`, `factory`.
- `app/prompts.py` + `prompts/llm_smoke.v1.md`: versioned prompt files, single-pass `{{var}}` rendering, refuses values containing the template's data-delimiter tags.
- `config/settings.yaml` `llm:` section; `scripts/llm_smoke.py`.
- Switched committed DB URLs to `127.0.0.1` (Docker now binds IPv4 localhost only; `localhost` tried IPv6 first and hung the integration tests).
**Claude proposed, Maitri changed/rejected:** Proposals: 408 counts as a retryable timeout; a 429 backs off once on the same provider before failing over; OpenRouter uses the free Nemotron Lightning model (same model family as NIM — chosen because it was the only free model that answered; a different family would be better for diversity once rate limits allow).
**Verification:**
- Red: every new test module failed with `ModuleNotFoundError: No module named 'app.adapters'`. Second red after review: 10 new tests failed before the fixes.
- Green: 131 passed, ruff + `mypy --strict` clean.
- `reviewer`: 10 findings, all fixed — (must) nested JSON object could be returned instead of its container, turning a *not met* into *met*; (must) `complete()` could still raise (deep nesting `RecursionError`, unmapped `openai` errors, raising fakes) → now a last-resort `LlmFailure`; data-delimiter injection in prompt values; missing tests (provider-unavailable kind, missing field, per-prompt scripts); 408/409 handling; rate-limiter lock; unknown provider name; duplicated key list; model kept on failure.
- **Live smoke test** (3 synthetic cases: met / missing evidence / not met; share parsed · correct · quotes verbatim · avg seconds):
  - NIM `nvidia/nemotron-3.5-lightning-30b-a3b`: 100% · 100% · 100% · 13.8 s → **primary**
  - NIM `mistralai/mistral-large-4-1t-a52b`: 67% · 67% · 67% · 63.7 s
  - NIM `z-ai/glm-5.3-flash`: 0% (timed out at 90 s)
  - OpenRouter `google/gemma-4-31b-it:free`: 0% — every call HTTP 429 (free-tier upstream limit, not a quality result)
  - OpenRouter `nvidia/nemotron-3.5-lightning:free`: 100% · 100% · 100% · 14.8 s → **backup**
  - Ollama `qwen3:4b`: first run 0% (every call timed out at 90 s while the model "thought"); added a per-provider `reasoning_effort` setting (`none` for Ollama, tested first), rerun: 100% parsed · 67% correct · 33% verbatim · 16.5 s → **last-resort fallback only**; the strict citation check (Task 7) turns its non-verbatim quotes into Unknown → human review.
**Production note:** free tiers must never receive PHI; production needs a BAA-covered or self-hosted model. Model choice is re-checked by the golden set (Task 13).

### 2026-11-29 18:07 — 03-build — Task 3: coverage registry, policy ingestion, hybrid retrieval
**Maitri asked/decided:** (continuing the unattended build; registry tables were her PR #3 comment; D4/D7 are her design decisions.)
**Claude did:** on `feat/03-registry-rag`:
- Downloaded the two planned sources and registered them in `data/sources.md` with hashes: Aetna CPB 0890 **HTML** (same version as Maitri's PDF, last review 10/27/2026 — now the text source of record) and DailyMed FDA labels for KEYTRUDA (SPL v229, 2026-10-16) and AVASTIN (SPL v39, 2025-01-06).
- `config/payers.yaml`: 3 payers/plans, 10 drugs with HCPCS codes copied from the policies' own code lists (incl. Jobevne Q5160, Pemfexy J9304), 9 documents, 4 coverage rows.
- `app/registry/` (catalog validation, `sources.md` parser, `sync_registry`), `app/ingest/` (HTML/PDF/FDA-SPL parsers, chunking with stable IDs, ingest), `LocalEmbedder` (fastembed bge-small, CPU) + `HashEmbedder`, `PgPolicyRetriever` (pgvector + full-text, reciprocal-rank fusion), migration `0002`, `scripts/sync_registry.py`, `scripts/ingest_policies.py`. CI caches the embedding model; check scripts now lint `scripts/` too.
**Claude proposed, Maitri changed/rejected:** Proposals: FDA labels ingest section 1 (Indications) only; Aetna CPB "Background"/"References" sections are excluded; `min_similarity: 0.65`; retired catalog entries are switched off rather than deleted (audit trail).
**Verification:**
- Red: new modules failed with `ModuleNotFoundError` (`app.registry`, `app.ingest`, `app.adapters.embeddings`). Second red after review: 15 new tests failed before the fixes.
- Green: 210 passed (incl. 33 integration on Docker Postgres + the real local embedder), ruff + `mypy --strict` clean.
- Real documents: all 9 `current` (hashes match), **348 chunks** in ≈80 s on the CPU. Spot checks: "J9271" → Aetna 0890 code list (keyword hit); MSI-H colorectal → 0890 initial-approval criteria; "Mvasi preferred" → UHC Coverage Rationale; the drift sentence → UHC PA page.
- **Threshold calibration on the real corpus (bge-small):** off-topic queries top out ≈ 0.54; in-domain but unrelated (hip replacement, radiation) ≈ 0.69–0.71 because the Aetna precert list mentions everything; real hits ≈ 0.74–0.79. So an empty search can't by itself mean "not in the policy" (G7): the workflow will search only the covering policy and rely on the reviewed criteria list (Task 8 test).
- `reviewer`: 10 findings, all fixed — (must) HTML parser dropped list lead-ins ("Cervical cancer - for the treatment of … settings:"; 44 in CPB 0890); (must) PDF header removal could delete repeated criteria lines → now only page-edge lines in 3+ page docs; (must) chunks of tampered/missing docs stayed searchable → ingest re-hashes, sync drops them, retriever joins on `status='current'`; criteria for non-current docs; malformed/duplicate criteria files and duplicate catalog IDs crashed the sync; the changed paraphrase test was **weakened** (it agreed) → replaced with "cancer grew while receiving a previous anti-PD-1 antibody" (little word overlap; thin margin 0.695 vs 0.678, recorded); threshold calibration; missing tests (low vector score on code queries, MSI-H, empty-doc warning, row-level idempotency); stale rows retired; embedding size checked.
**Production note:** production needs policy-change monitoring (re-download, re-hash, re-ingest, re-review) and probably a stronger embedding model or a reranker — bge-small separates lay paraphrases poorly.

### 2026-11-29 18:29 — 03-build — Task 4: criteria extraction (for Maitri's review) and the criteria gate
**Maitri asked/decided:** checked criteria list + RAG (D4), one YAML per policy refused until reviewed (D5), the demo switch (D14).
**Claude did:** on `feat/04-criteria`:
- `app/domain/criteria.py`: the criteria schema (indications with `applies_when`, exclusions, preferred-product rules, continuation, `fda_label_ref` for the NCCN stand-in), `select_indication` (most specific match; none or a tie is an explicit error, never a guess), `quote_found` (verbatim check after normalising case, whitespace, unicode dashes/quotes, invisible characters, PDF line-break hyphens; "…" fragments must appear in order, ≤1,500 chars apart, one ≥20 chars), `review_state` (one rule for the store and the sync).
- `app/adapters/criteria/file_store.py`: `FileCriteriaStore.load(document, drug)`; refuses unreviewed files unless the demo switch is on (then tagged `unreviewed`); a half or blank review is refused even with the switch; optional `approved_hashes` so runtime only uses the exact file the sync verified (wired up in Task 8).
- Registry sync: criteria are now refused unless schema-valid **and** every quote (including FDA-label quotes) is verbatim in the hash-verified source — even with the demo switch on. Criteria sets are keyed `<document>--<drug>` because one UHC policy covers both drugs.
- `scripts/dump_policy_text.py`, `scripts/check_criteria.py`.
- **`policy-analyst` subagent** wrote the four `data/criteria/*.yaml` files (Aetna 0890 pembrolizumab, Aetna 0685 bevacizumab, UHC bevacizumab, UHC pembrolizumab), all with `reviewed_by: null`. Claude then changed only metadata in three of them: "or" lists in `evidence_needed` became `a|b` alternatives (no quote text changed).
**Claude proposed, Maitri changed/rejected:** Proposals awaiting Maitri: file naming `<document>--<drug>.yaml` (differs from the agent file's `<payer>-<policy-id>.yaml`); `evidence_needed` alternatives syntax.
**Verification:**
- Red: `ModuleNotFoundError` (`app.domain`, `app.adapters.criteria`); the document+drug key change then failed 28 tests before the code; after review 13 new tests failed first.
- Green: 273 passed, ruff + `mypy --strict` clean. `check_criteria.py`: all four files OK. Real sync: all four `refused_unreviewed` (correct until Maitri signs off).
- Analyst counts: Aetna 0890 — NSCLC combo 3 criteria, CRC 1, 1 exclusion, 1 continuation; Aetna 0685 — CRC 1 (no line of therapy, for G7), NSCLC 1, 3 exclusions, 2 continuation; UHC bevacizumab — CRC 1 + NSCLC 1 (NCCN → AVASTIN label 1.1/1.2), 2 preferred-product rules (Mvasi preferred); UHC pembrolizumab — NSCLC 1 + CRC 1 (→ KEYTRUDA label 1.2/1.9). ~20 open questions recorded in the files.
- `reviewer`: no invented content found; demo cases 1–3 and G7/G11/G12/G14 select the right indications. 9 findings fixed — (must) a blank `reviewed_by` passed the runtime gate; quote fragments could be stitched from far apart (gap cap; raised from 600 to 1,500 after measuring the real list lead-in + item quotes at up to 1,383 chars); "or" evidence would have been read as "all" (would have sent demo case 3 to Needs docs instead of Not met); runtime store didn't check the file was the synced one; no FDA-quote gate test (my first version of that test silently didn't insert the FDA reference — caught by a failing assertion and fixed); single-agent matching documented for antineoplastic-only regimens; unicode normalisation; frozen regimen set. Known limit (not fixed): quotes are verified against the whole document, not the cited section — the same driver-mutation sentence appears in four places in CPB 0890.
**Production note:** production needs a criteria review UI with versioning, re-extraction on policy change, and per-section quote verification (needs reliable section labels from the source).

### 2026-11-29 19:12 — 03-build — Task 5: PA requirement lists and the per-drug "PA needed?" decision
**Maitri asked/decided:** per-drug PA from each plan's real public list, showing the Aetna vs UHC contrast (PRD FR-2, §5 step 3); traditional Medicare "No PA required" (design §6.4, Medium confidence).
**Claude did:** on `feat/05-pa-requirements`:
- `data/pa-requirements/`: `aetna-commercial.yaml` (Keytruda/Qlex, Avastin + 5 biosimilars, Pemfexy, each quoting its precert-list line and page; everything else "not on the list"), `uhc-commercial.yaml` (J9000–J9999 range, the Q-code rule, the miscellaneous-code rule and all 38 codes the page names — generated from the page's own lines; `bundle: regimen`), `medicare-traditional.yaml` (no rules; cites the CMS list of current PA initiatives — a citation of absence).
- `app/domain/pa_requirements.py`: rules by specificity (named code > range > prefix > default), effective dates (`decide(..., on=order date)`), per-rule confidence, `interpretation` for rules that are our reading (always Medium), `codes_missing_from_quotes`. `app/ports/pa_requirements.py` + `FilePaRequirements` (refuses a plan the sync didn't approve).
- Registry sync: a list is `active` only if its plan is known and supported, its document is current, every quote is verbatim, and every named code appears in its own quote. Migration `0003` (`pa_requirement_sets`, `pa_requirement_rules`).
**Claude proposed, Maitri changed/rejected:** Proposals: UHC's "drugs that have a Q code" read as any Q code (Medium); J3490/J3590 for UHC's miscellaneous-code rule (Medium); Aetna "not listed" is Medium (the list says newly approved drugs may need review).
**Verification:**
- Red: `ModuleNotFoundError: No module named 'app.adapters.pa_requirements'`; PA sync tests errored (tables missing); after review the rewritten tests failed before the fixes.
- Green: 340 passed, ruff + `mypy --strict` clean. Real sync: all three lists `active`. The gate caught one of my generated UHC quotes ("J0897 Denosumab", too short to be unambiguous) — fixed by anchoring short lines to their list heading.
- `reviewer`: 10 findings, all fixed — (must) **my test pinned a wrong answer**: J0641 levoleucovorin "no PA" at UHC, but the page lists it (now every named code is encoded); Q-prefix rule over-claimed High; miscellaneous codes unmodelled; effective dates (Pemfexy 07/01/2026, Jobevne 10/01/2026); codes not checked against their quote; missing port + runtime ignored refused lists; Medicare quote didn't show the program list; Aetna default confidence; unsupported plans and more sync tests.
**Production note:** production gets PA requirements from payer APIs (Da Vinci CRD) or a clearinghouse, with change monitoring; the member's benefit document still overrides (FR-12 note).

### 2026-11-29 18:51 — 03-build — Task 6: synthetic patients (Synthea + scripted overlays)
**Maitri asked/decided:** Synthea FHIR patients plus a scripted overlay per case, kept in the repo, ~2-hour time box (FR-16, D11: ~15 trimmed patients committed, raw download gitignored).
**Claude did:** on `feat/06-patients` (time box started 18:40, finished in ~70 minutes — no fallback to hand-written FHIR needed):
- `app/patients/select.py`: candidates from the zip (adults, alive, no cancer history; sorted by id, ages fixed to 2026-11-29 so the selection never drifts); trims each to the Patient (no contact details) + up to 4 active non-sensitive disorders.
- `app/patients/build.py`: overlay schema and FHIR R4 mapping — Coverage (plan, member id, plan-in-program and plan-type extensions), Condition (ICD-10-CM, stage, mCODE histology extension), biomarker Observations, notes as DocumentReference (base64 text), prior-therapy MedicationStatement, treatment-plan MedicationRequests with HCPCS; every resource tagged `synthetic`; shape validation; deterministic build that removes orphans and rejects duplicate cases/patients.
- `app/ports/chart.py`, `MockChart` (path-safe), `MockEligibility` (refuses coverage it can't read rather than guessing).
- `scripts/build_patients.py` (`--select` from the zip; plain run rebuilds from committed files). 15 overlays: demo 1–5, G6–G12, G14, G15, one spare. Committed: `data/patients/base/` (128 KB) and `data/patients/build/` (248 KB).
**Claude proposed, Maitri changed/rejected:** Proposals: synthetic clinical content (notes, biomarker wording) written by Claude for each scenario; social findings and sensitive Synthea histories (abuse, sepsis) dropped from the kept comorbidities.
**Verification:**
- Red: `ModuleNotFoundError` (`app.patients`, `app.adapters.chart`); after review 10 new tests failed first.
- Green: 395 passed, ruff + `mypy --strict` clean. 15 of 81 eligible Synthea patients selected in ~6 s; a CI test rebuilds from the committed inputs and compares byte-for-byte; scenario-fidelity tests pin the evidence each case needs.
- `reviewer`: no must-fix; ICD-10/HCPCS codes all valid for their sites; build deterministic. Fixed: Coverage without a plan-type flag defaulted to "commercial" (now refused); orphaned bundles and duplicate cases; G6 note said "maintenance" (criteria file has no maintenance indication) — reworded to the induction regimen; G7 prior FOLFOX `completed` → `stopped`; sensitive comorbidities; ID check (`fullmatch`, case-insensitive "index"); ICD-10 codes with letters after the dot; coding systems.
- **Correction, owned:** the reviewer flagged that I edited a past entry's timestamp. I had written the Task 5 heading as 19:12 before checking the clock (the commit was at ~18:39) and the Task 4 heading as 18:51 (actually ~18:29; that edit went in with the Task 5 commit). I reverted the Task 5 edit; the Task 4 one is already pushed. From now on I take the time from `date` before writing a heading.
**Production note:** production reads charts from the EHR's FHIR R4 API (mCODE profiles) and eligibility via X12 270/271; no synthetic tag would exist, so PHI handling (BAA, access control, no free-tier LLMs) applies.

### 2026-11-29 19:01 — 03-build — Task 7: domain logic (citations, confidence, conflicts, routing, state machine)
**Maitri asked/decided:** strict citation checks (D10), rule-based High/Medium/Low with a numeric score and config thresholds (her answer 12–15), the case state machine and the human-approval rules (CLAUDE.md, design §8), FR-4a stand-in checkbox, document requests to the right party (FR-10).
**Claude did:** on `feat/07-domain`, plain typed functions in `app/domain/`:
- `citations.py`: chart citations must name an existing resource and field; **structured (allow-listed) fields must be quoted whole**, free text needs ≥15 characters on word boundaries; policy quotes must be real quotes of the reviewed criterion text; a Met needs a verified Observation for **every biomarker group**; exclusions may be cleared by absence ("not found in the chart"); everything else that fails → Unknown with the reason.
- `confidence.py`: weighted score (structured 1.0, note 0.8, stand-in 0.85, unresolved 0) minus penalties; Low for parse retry / conflicting evidence / model self-rated low; Medium for notes, stand-ins, absence; thresholds from `config/settings.yaml` cap the level; the model's rating only lowers.
- `conflicts.py` (G8), `routing.py` (per-drug outcome + case priority), `state_machine.py` (§8 table; every move into SUBMITTED, incl. resubmitting a PENDED case, needs a person, all NCCN boxes ticked and no unreviewed criteria; resolving Needs-human-review / marking docs received are a person's actions), `doc_requests.py` (recipient by rule, the note the missing result cites first).
**Claude proposed, Maitri changed/rejected:** Proposals: fail-safe signals (parse failure, conflicting evidence, unsupported payer/drug) are checked **before** "Not met" so an untrustworthy result is never shown as a confident denial (reviewer agreed it's sound); conflicts limited to the biomarkers a drug's criteria use; exclusions cleared by absence; multiple chart citations per result.
**Verification:**
- Red: `ModuleNotFoundError` (`app.domain.citations`, `confidence`, `doc_requests`); after review the rewritten tests failed (import of the new multi-citation types) before the code.
- Green: 489 passed, ruff + `mypy --strict` clean. Includes G8 end-to-end on the committed patient, every routing combination (itertools), thresholds from config.
- `reviewer`: (must) a chart quote of just "detected" or "EGFR" verified as structured evidence — the model could have turned G11 (EGFR exon 19 positive) into High-confidence Ready for review; (must) a policy quote of "the" verified; (must) PENDED → SUBMITTED had no guard (an agent could resubmit to the payer); plus: blank/"system" actors counted as people, deny-list for "structured", missing-evidence policy quotes unchecked, mixed biomarker values ("detected; T790M not detected"), recipient chosen from any note in the chart, missing G8 end-to-end and exhaustive routing tests. All fixed.
**Production note:** conflict detection only reads coded Observations, not free-text notes; production needs a richer biomarker model (e.g. mCODE GenomicVariant) and a clinical reviewer for ambiguous results.

### 2026-11-29 19:27 — 03-build — Task 8: LangGraph case workflow, worker, jobs and idempotency
**Maitri asked/decided:** workflow, not an autonomous agent (D2); LangGraph for orchestration only, LangSmith off, case tables are the record (D3); Postgres job table + one worker (D8); human approval for every handoff.
**Claude did:** on `feat/08-workflow` (LangGraph 1.2.24 added):
- `app/workflow/`: graph `load_chart → eligibility → split_regimen → pa_requirements → evaluate_criteria → drafts → finalize`, any data problem halts to NEEDS_HUMAN_REVIEW with the reason; `evaluate.py` (one LLM call per drug for all its criteria; ids normalised; invented ids dropped, noted and logged; stand-ins → "Met (FDA-label stand-in)"; preferred product met by rule with a verified code citation; strict verification; conflicts; confidence; routing); `drafts.py` (document request / care-team note, recipient by rule, template fallback); `chart_view.py` (chart rendered one field per line so quotes are verifiable); `factory.py` (runtime trusts only sync-approved criteria hashes and active PA lists).
- `app/db/case_store.py` (idempotent `accept_event`, audit recorder, results saved in one transaction with the final status), `app/worker/` (`python -m app.worker`; `SKIP LOCKED`; retries; stale jobs reclaimed; interrupted jobs re-queued; after `max_attempts` → NEEDS_HUMAN_REVIEW). Migration `0004`. Prompts `criterion_eval.v1`/`v2`, `doc_request.v1`, `care_team_note.v1`.
**Claude proposed, Maitri changed/rejected:** Proposals: **no LangGraph checkpointer** (case tables are the record; a crashed job re-runs) — design §2/§11/§15 still mention it, see review queue; one call per drug; UHC backbone drugs decided with the regimen's target drug; exclusions and preferred-product rules cleared by absence.
**Verification:**
- Red: workflow and case-flow tests failed (`app.workflow` missing; then 7 new tests after review).
- Green: 523 passed, ruff + `mypy --strict` clean. FakeLlm cases: demo 1–4 reach Ready / Needs docs / Not met / No PA; G7, G8, G9, G10, G11, G12, G14, G15; G13 one case per event (incl. 5 racing threads); two workers never take the same job; parse failure, unreviewed criteria, hostile `</chart>` text all fail safe.
- **Live (NIM, test harness with the unreviewed criteria, no DB):** first run, every criterion came back Unknown — the model echoed "[II.U.1-stage]" with brackets (fixed: ids normalised) and, on G11, wrote resource "Condition" with no id (fixed: prompt v2 adds a worked example). After the fixes: demo-1 **READY_FOR_REVIEW**, demo-2 **NEEDS_DOCS**, G11 **NOT_MET** — all correct. **~75–88 s per case, over the PRD's ~60 s target** (the model's latency).
- `reviewer`: (must) the final status was committed before the results, so a failed save could leave a "Ready" case with no evidence; (must) a killed worker left its job `running` and the case stuck in CHECKING; plus hostile `</chart>` took 3 retries to fail safe, a crash mid-run duplicated drafts, the preferred-product citation wasn't verified, a human-review case could report High confidence, member id in the audit inputs, invented ids not logged. All fixed with tests.
**Production note:** per-case latency on free models is ~80 s; production needs a faster model or parallel per-drug calls, and a real queue at volume.

### 2026-11-29 19:33 — 03-build — Task 9: REST API and audit trail
**Maitri asked/decided:** the API of design §12 (incl. the simulation flow §13.1, coverage registry and logs endpoints from her PR #3 comments), "Acting as" picker with demo users (D9).
**Claude did:** on `feat/09-api`: `app/api/` — `POST /events/ehr-order` (202 new / 200 duplicate with the same case, G13), `GET /cases` (queue, status filter), `GET /cases/{id}` (+ the FR-12 plan note), `/cases/{id}/audit` (transitions + agent steps with provider/model/prompt version; human actions arrive in Task 10), `/cases/{id}/outbox`, `GET /simulation/scenarios` (demo cases first), `POST /simulation/ehr-order` (scenario or custom order → a real event with a fresh id through the same intake), `GET /registry/coverage`, `GET /users`; acting-user dependency (401 missing, 403 unknown). `demo_users` in `config/settings.yaml`.
**Claude proposed, Maitri changed/rejected:** Proposals: simulated scenarios keep their scripted order date (effective-dated PA rules then match the golden set); custom orders use today (UTC); CORS will be avoided with a Vite `/api` proxy in Task 12.
**Verification:**
- Red: all API tests errored (config rejected the new `demo_users` key, then the routes didn't exist); after review 5 new tests failed first.
- Green: 557 passed, ruff + `mypy --strict` clean.
- `reviewer`: (must) an empty or over-long custom HCPCS code returned 500 (now 422 at the boundary); scenario order date vs effective-dated rules; malformed chart orders crashed; GETs are unauthenticated and the audit returns raw model output (recorded in `docs/05-production-readiness.md`); CORS for Task 12; simulation not logged; dead import; missing tests. All fixed or recorded.
**Production note:** reads need RBAC too, and raw model output should be visible only to privileged roles.

### 2026-11-29 19:45 — 03-build — Task 10: coordinator actions (NCCN box, handoff, simulated decision, outbox)
**Maitri asked/decided:** human approval for every handoff and every outgoing message; the NCCN confirmation checkbox recorded in the audit trail (FR-4a); a clearly labelled simulated insurer decision (FR-9); document requests reviewed and sent by the coordinator (FR-10).
**Claude did:** on `feat/10-actions`: `app/db/actions.py` + `app/api/actions.py` — `POST /cases/{id}/nccn-confirmations`, `/approve-handoff`, `/simulate-decision`, `/docs-received`, `/resolve`, `POST /outbox/{id}/send`; each in one transaction with the case row locked, through the state machine, writing a `human_actions` row. `app/domain/packet.py` (pure): the CoverMyMeds packet from verified results, with only the diagnoses the evidence cites; `handoff_problems` refuses handoff unless every PA-required drug's criteria are met and verified. Ports `PaSubmission` / `Notifier` with `MockCoverMyMeds` / `MockNotifier` on the app state. Migration `0005` (`human_actions`, `submissions`, `approvals`). Test harness gets a temp copy of the criteria marked reviewed **in tmp only** (committed criteria stay unreviewed).
**Claude proposed, Maitri changed/rejected:** Proposals: a coordinator's "resolve to Ready" does not override verification — handoff still needs every result met and verified; a draft is sendable only while its case is still in the state that produced it; approvals record the whole regimen's codes (for drift, Task 11).
**Verification:**
- Red: 15 action tests failed (no routes/tables); after review 3 more failed first.
- Green: 579 passed, ruff + `mypy --strict` clean. Incl. NCCN box blocks handoff until ticked (G14), unreviewed criteria block it (D14), double clicks and 4 simultaneous approvals submit once, pended → resubmitted by a person, approvals recorded, drafts sent once via the port, docs received → re-run settles without duplicate drafts.
- `reviewer`: (must) resolve-to-Ready then handoff sent a packet without the unverified results (G9 would have sent an empty packet) → refused now; packet bypassed the chart port and copied every diagnosis; packet not a domain function; send_draft didn't lock/check the case; mocks built inside routes; missing tests. All fixed; the in-transaction submission is recorded in `docs/05-production-readiness.md`.
**Production note:** the real CoverMyMeds handoff needs an idempotency key and an outbox pattern; decisions come from its status feed, not a button.

### 2026-11-29 19:49 — 03-build — Task 11: drift detection and seeded approvals
**Maitri asked/decided:** drift moved to UHC (FOLFOX + Mvasi → FOLFIRI + Mvasi), citing UHC's new-authorization rule, with a seeded approval so it runs on its own; Keytruda → Keytruda Qlex kept as golden case G6 (PRD FR-14, demo case 5).
**Claude did:** on `feat/11-drift`: `app/domain/drift.py` (pure: added code that needs PA under the plan → drift; removed only / same regimen → not); UHC's sentence "Adding a new injectable chemotherapy drug … to a regimen will require new authorization." added as `drift_rule` to `data/pa-requirements/uhc-commercial.yaml` (verified verbatim by the sync — the real sync still reports the list `active`); `app/workflow/drift_check.py` (regimen-change events: plan changed since the approval → drift; covered changes and mismatched `replaces_case_id` stop the new case in review; audited step); `data/seeds/approvals.yaml` + `app/db/seeds.py` + `scripts/seed_demo.py` (seeded APPROVED cases marked actor/source "seed"); `POST /simulation/regimen-change` (presets bound to their scenario, or a code list).
**Claude proposed, Maitri changed/rejected:** Proposals (in the review queue): stopping a drug is not drift; a regimen change that the approval still covers stops in Needs human review with "covered by existing approval" (never a second hand-off-able request); a plan change since the approval is drift.
**Verification:**
- Red: `ModuleNotFoundError` (`app.domain.drift`, `app.db.seeds`); after review 6 new tests failed first.
- Green: 598 passed, ruff + `mypy --strict` clean. Demo case 5: approved case → DRIFT_DETECTED with UHC's quote, coordinator alert, new FOLFIRI + Mvasi case evaluated → Ready for review; G6 J9271 → J9277 drift with the new case still meeting criteria; seed idempotent.
- `reviewer`: (must) an unchanged regimen produced a second hand-off-able case; (must) drift judged against the approval's plan, not the patient's current plan; mismatched `replaces_case_id` silently ignored; no audit step for the drift check; seeds asserted PA for generic drugs; preset usable on any case; missing tests. All fixed with tests.
- Correction, owned: my Task 10 heading says 19:45; the commit was at 19:42 (I wrote the heading before reading the clock again). Not edited, per the journal rule.
**Production note:** production drift needs the payer's actual authorization (units, dates, sites) from the CoverMyMeds status feed, not just codes; and policy-specific rules per payer.

### 2026-11-29 22:11 — 03-build — Task 12: UI (queue, case detail, actions, simulation, coverage)
**Maitri asked/decided:** "go": continue the stacked build. The stack (React + TS + Vite + Tailwind + shadcn/ui + TanStack Query) and the screens come from design §13 and PRD §8.
**Claude did:** on `feat/12-ui`:
- **Frontend:** `frontend/`, scaffolded by hand with exact pinned versions. TypeScript is 5.9 rather than 7, because typescript-eslint supports at most 6.0.
- **shadcn/ui components:** generated by the shadcn CLI, which wrote them into a literal `./@` folder and installed an unrelated npm package `cn`. I removed `cn`, moved the files and fixed the imports.
- **Screens:**
  - work queue (polls while any case is working)
  - case detail: per-drug "PA needed?" with the PA-list citation; criteria with policy section, version, as-of date and chart evidence; NCCN boxes on FDA-label stand-ins; the plan-in-program flag and note; actions by status
  - Outbox, Audit trail and Logs tabs
  - "Acting as" picker
  - Simulate EHR order dialog (demo scenarios, custom order, Resend last event)
  - Simulate regimen change and simulated insurer decision, each labelled "Simulation"
  - Coverage page
  - red demo-switch banner
- **Vite `/api` proxy** to 127.0.0.1:8000, so no CORS is needed.
- **Backend:**
  - `/simulation/scenarios` now says which scenarios have a prepared regimen change (`regimen_change`).
  - `backend/tests/integration/test_ui_contract.py` records the UI fixtures from the real API (with `RECORD_UI_FIXTURES=1`) and otherwise fails if a response's shape drifts from them.
- **Checks:** the check scripts also run the frontend build. CI already runs the frontend once `package-lock.json` exists.
- **Screenshots:** in `docs/screenshots/task-12/`, taken from the real API on the dev DB (synthetic patients). The browser was Playwright run from the scratchpad; no repo dependency was added.

**Claude proposed, Maitri changed/rejected:** these are Proposals, listed in REVIEW_QUEUE item 10:
- custom order without a payer choice
- no "expected path" on scenario cards yet
- PENDED shows a note instead of a resubmit button
- a hash route instead of a router library

**Verification:**
- **Red:** Vitest failed with "Failed to resolve import @/App". After review, 11 new tests failed first, plus 1 backend test (KeyError `regimen_change`).
- **Green:** backend 601 passed; frontend 39 passed; ESLint, `tsc` and `vite build` clean.
- **Live run:** seeded approvals, then demo-1 and demo-2 sent through the UI's API path. The worker ran them with no LLM calls, and both stopped in *Needs human review*, because the criteria files are unreviewed and the demo switch is off. The fail-safe works as designed.
- **`reviewer` findings, all fixed with tests:**
  - (must) PENDED showed decision buttons that the backend always refuses
  - (must) the FR-12 plan-in-program flag wasn't shown
  - the CoverMyMeds reference disappeared after the hand-off; it now comes from the audit trail
  - the Approve button didn't mirror `handoff_problems`
  - the regimen-change preset was guessed from any matching patient
  - tabs didn't refresh when a case settled
  - the "Simulation" label test filtered instead of asserting
  - unused Tooltip
  - a stale remembered user broke writes
  - raw outcome enums were shown
  - coverage links weren't checked to be `http(s)`
  - the test overrode the recorded plan note
  - the contract test's limits weren't documented
- **Recorded as gaps rather than fixed:**
  - payer names and regimens are hard-coded in the UI
  - the contract test imports private helpers from other test modules

**Production note:** "Acting as" stands in for SSO and role-based access. The Logs tab relies on `expose_logs_api`, which is off in production. The UI never calls a real EHR, payer or email system; every outside action goes through the mocked ports.

### 2026-11-30 01:04 — 03-build — Task 4 round 2: Maitri's criteria decisions applied (AC7–AC11)
**Maitri asked/decided:** filled "Your decision" in `docs/criteria-review.md` for all 25 questions. Where she differed from the recommendation, she decided in chat: Keytruda Qlex gets its own criteria (option b), keyed as a **new catalog drug `pembrolizumab-qlex`**; add the **Aetna Commercial Clinical Program Summary** as a source, built **now in PR #9** (FR-19 pulled forward from Task 16); add the optional criterion fields **`human_review_if`** and **`caution`**; Aetna's preferred-product rules cite the summary through a per-criterion **`document`** field.
**Claude did:** on `feat/04-criteria`:
- Found the summary (October 2026, 25 pages, "covered under the Aetna commercial medical benefit") and the Keytruda Qlex DailyMed label (SPL v19). Registered both in `data/sources.md` with hashes.
- Docs: Task 4 scope + AC7–AC11 in `docs/03-tasks.md` (Task 16.3 marked moved); PRD FR-19 note; design §6.3 "Added 2026-11-30" (one file per product family, the three fields, who may be cited, citation metadata from the cited document); `docs/05-production-readiness.md` "Criteria coverage gaps".
- Code: `Criterion.document` / `human_review_if` / `caution`; `QuoteCheck` + `quote_checks()`; `unverified_quotes(criteria, text_for)` is now the one check used by the sync and `scripts/check_criteria.py`; `Catalog.citable_by()`; sync status `refused_invalid_citation`; doc_type `preferred_drug_list`. `config/payers.yaml`: drug `pembrolizumab-qlex` (J9277), two documents, two coverage rows.
- **`policy-analyst`** wrote `aetna-cpb-0890--pembrolizumab-qlex.yaml` and `uhc-oncology-medication--pembrolizumab-qlex.yaml`, removed J9277 from the two `--pembrolizumab` files, added `human_review_if` to both Aetna driver-mutation criteria, the `caution` (wording by Claude) to UHC's two preferred-product rules, and four Aetna bevacizumab rules `CPS-avastin/-jobevne/-vegzelma/-zirabev` (preferred Mvasi Q5107, Alymsys Q5126). It found no CPB-stated exception route for Aetna non-preferred bevacizumab, so none was invented. Aetna pembrolizumab: Keytruda IV is **preferred** for metastatic NSCLC; no colorectal row; Keytruda Qlex isn't named in the checkpoint-inhibitor table → no product rules, open question.
- **`criteria-checker`** appended §6 "Round 2" to the packet: 25 questions (18 A, all Confirmed; 6 B; 1 C), read the PDF columns from text coordinates. Nothing wrong in the files. Raised: no caution on the Aetna CPS rules; "may require" with no exception route; Qlex absent from Aetna's list; quote check is whole-document; `as_of` of the bevacizumab file predates the summary.
**Claude proposed, Maitri changed/rejected:** Claude recommended building FR-19 as its own PR after #9; Maitri chose to fold it into PR #9. Her other choices took Claude's recommended options.
**Verification:**
- Red (`test-author`, tests staged): `test_criterion_fields.py` failed at import (`cannot import name 'quote_checks'`); with it excluded, **21 failed, 279 passed** — every failure a new test (AC7 `'pembrolizumab' == 'pembrolizumab-qlex'`, missing Qlex files, J9277 still listed; AC8 `no attribute 'document'`; AC11 empty `product_criteria`; sync tests `refused_invalid` because the strict schema rejected the new keys).
- Green: **330 passed** (incl. integration on Docker Postgres), ruff + `mypy --strict` clean, `check_criteria.py` all 6 files OK. One existing test adapted to the new `unverified_quotes` signature, same assertion.
- `reviewer`: no blockers. Fixed: (required) a criterion's `document` could cite an FDA label as policy or another payer's document → `Catalog.citable_by` + `refused_invalid_citation`, 3 new sync tests; (required) this journal entry; citation metadata must come from the cited document (design note); stale design example and PRD FDA-label row; script now caches parsed text, reports a missing file instead of crashing, and names the failed field (`QuoteCheck.field`). Logged for later tasks: drift and single-agent matching across `pembrolizumab` / `pembrolizumab-qlex` (Tasks 6, 14); Tasks 7/8 must honour `document`, `human_review_if`, `caution`. Not fixed: `human_review_if` is checked against the whole document (also in the round-2 packet).
- `tech-lead` task gate: CHANGES REQUIRED, 3 items, fixed — `check_criteria.py` reported a missing source file or unknown document as many "not verbatim" lines (now one clear line each); stale PR title; PR description too long, missing the `tech-lead` line, overstated what `human_review_if` does today. Advisory items taken: one `Catalog.uncitable_documents` helper for sync and script; the sync logs which quotes or documents failed (IDs only, no PHI); the AC11 test now requires all four non-preferred codes; a test that an unavailable document fails every quote. Logged, not done: check that `fda_label_ref.document` really is an FDA label (REVIEW_QUEUE 2a).
**Production note:** preferred-drug lists change separately from CPBs, so policy monitoring must watch both. Per-section quote verification is still missing.

### 2026-11-30 01:30 — 03-build — Task 4: Maitri signs off all six criteria files
**Maitri asked/decided:** answered all 25 round-2 questions in `docs/criteria-review.md` §6 ("Accept" to each recommendation). Signed off all six criteria files (`reviewed_by: maitri`, `reviewed_on: 2026-11-30`) and changed the AC6 test to require her sign-off, in her own commit `a85b0ce`. Chose "restore round-2 content" for a file that had reverted, and "Claude edits, then she re-confirms" for the cautions added after her first sign-off.
**Claude did:**
- Found that her saved `aetna-cpb-0890--pembrolizumab.yaml` had reverted to its pre-round-2 content (J9277 back, `human_review_if` gone, old open questions), apart from her sign-off. Restored the `b4997fd` content and kept her two sign-off lines unchanged. Her saved copy is backed up in the session scratchpad.
- Added the cautions her "Accept"s called for: on Aetna's four CPS rules ("may require" with no exception route, plus the established-patient check: 6.2 #5 and #6), and on the Aetna Qlex criteria II.B.1.c and II.H ("not named in Aetna's ICI list": 6.4 #4, option b). Added two gaps to `docs/05-production-readiness.md` (no Qlex age check; Aetna's partial checkpoint-inhibitor list).
- Never set or changed `reviewed_by` / `reviewed_on`. Maitri reviewed the edits and committed them with her sign-off.
- Fixed a formatting-only CI failure in her AC6 edit (a missing blank line; `ruff format`, no change to any assertion).
**Claude proposed, Maitri changed/rejected:** none. She accepted each recommendation.
**Verification:** 330 passed; `scripts/check.sh` passes locally. `check_criteria.py`: every quote verbatim, all six files signed off. Real `sync_registry.py`: all documents `current`, and **all six criteria sets `active`**.
**Production note:** sign-off is a YAML field plus a test here. Production needs a criteria review tool with per-version sign-off, reviewer identity from SSO and re-review on any change.

### 2026-11-30 06:55 — 03-build — PRs #9 and #10 merged; stack brought up to date
**Maitri asked/decided:** merged PR #9 (criteria) and PR #10 (PA requirement lists). Accepted the three PA-list readings from PR #10 as built ("1 yes"). Asked Claude to merge `main` into each remaining stack branch one PR at a time ("2 yes"). When a deny rule blocked Claude from restoring the hook-written activity log after a branch switch, she chose to restore it herself with a script Claude wrote.
**Claude did:**
- Checked PR #10 against the Task 4 changes. No code change was needed: PA decisions are keyed by HCPCS code, so J9277 (Keytruda Qlex) was already its own rule, and Task 5's acceptance criteria are unchanged.
- Merged `main` into `feat/05-pa-requirements` (b872b05) and `feat/06-patients` (164cb3d), keeping both sides of every conflict. Removed the activity log from both branches' index.
- Checked Task 6 against the Qlex follow-up: the G6 overlay stores only the original J9271 order, so the follow-up applies to Task 14 only.
- `docs/REVIEW_QUEUE.md`: moved the PR #9 and PR #10 items to Resolved; narrowed the Qlex follow-up to Task 14.
**Claude proposed, Maitri changed/rejected:** Claude recommended doing the merge in the scratchpad worktree, which never touches the real log. Maitri chose to restore the log herself.
**Verification:** `feat/05`: 397 passed; real sync has all three PA lists and all six criteria sets `active`; CI green on PR #10. `feat/06`: 452 passed; ruff and `mypy --strict` clean.
**Production note:** none. This is repository housekeeping.

### 2026-11-30 08:30 — 03-build — Task 7 round 2: chunk citations, policy exceptions, caution (PR #12)
**Maitri asked/decided:** in the PR #12 review she chose option (a) and then (i): a policy citation names 1–3 consecutive chunks of the cited section; a domain helper finds the shortest such run that contains the criterion text; the verifier checks the model's quote against those chunks; a missing or unknown chunk → Unknown; `PolicyCitation.chunk_id` becomes `chunk_ids`; no prompt change. She asked Claude to start #12 after merging #11, and to work on each feature branch in her main folder, not a worktree.
**Claude did:** on `feat/07-domain`:
- Merged `main` (c11f2e6), keeping both journal sides. The activity log stays untracked.
- `docs/03-tasks.md` Task 7: AC1 now points at AC8; new AC8 (chunk citations), AC9 (a reported `human_review_if` exception → Unknown), AC10 (`caution` carried on the result), with test cases.
- `app/domain/citations.py`: `citing_chunks`, `join_chunks` (removes the overlap the chunker repeats, including a double copy and a mid-word split), consecutive / one-section / 1–3 chunk checks, citation `document`, `section` and `page` checked against the chunks and filled from them, `human_review_if` and `caution` handling. `document_chunks` is a required argument. `app/domain/results.py`: `chunk_ids`, `exception_reported`, `caution`. `app/config.py`: `chunk_overlap` must be 0 or at least 20.
- Rebuilt the local dev database (sync and ingest) after running them from a worktree that lacked the gitignored policy sources had emptied it. The Program Summary and Keytruda Qlex label are now ingested.
**Claude proposed, Maitri changed/rejected:** proposals awaiting Maitri: the quote must be in the cited chunks **and** the reviewed criterion text; ties go to the first run in the document; the model reports an exception with a yes/no flag (`exception_reported`). Claude proposed doing the stack merges in a worktree; Maitri rejected it, because a second folder caused confusion and lacked the gitignored data. Merges now happen in her folder after a log-untracking commit.
**Verification:**
- Red (`test-author`, tests staged): `ImportError: cannot import name 'MAX_CITED_CHUNKS'`; with that file excluded, 16 failed and 78 passed (the adapted `test_citations.py` tests, on `chunk_ids` / `document_chunks`). The spec-answer tests (ties, order, no-overlap neighbours) were red at import too. Seven mid-word split tests were added after the code and passed first time; `test-author` corrected one fixture of its own.
- `reviewer`: no must-fix, no weakened tests. 4 should-fix, all fixed. Before the fixes, the new tests were red: **38 failed, 570 passed**. (1) The join mishandled real chunker output: a doubled overlap, and an overlap shortened by normalising; now tested by round trips through the real chunker. (2) Citation section and page weren't checked against the chunks. (3) The config allowed an undetectable overlap. (4) `document_chunks` was optional. Logged, not fixed: PDF line-break hyphens in the chunker (REVIEW_QUEUE, Task 3 code). Nits documented: longest-overlap cut, AC9 skipping citation checks.
- Green: **663 passed**, ruff and `mypy --strict` clean. Real data: all 31 criteria find their chunks (22 in one, 9 across two).
- `tech-lead` task gate: CHANGES REQUIRED, 3 items, fixed, then **APPROVE**. (1) Config imported a domain constant while the domain already imports config, so `MIN_OVERLAP_CHARS` moved into `app/config.py`. (2) Design D10 still said one chunk; it was amended to match Maitri's decision. (3) The PR description had a dangling pointer, missed the tie-break proposal and the search question, and was too long. Claude's first fix also dropped the two round-1 proposals from the PR; Claude caught that and restored them, and they're now in REVIEW_QUEUE 2a. Advisories taken: a comment on the detection limit; Task 8 tells the model to cite the first chunk's page.
**Production note:** chunk-level citations need stable chunk IDs across re-ingests; production should version chunks with the document version, so an old case's citation still resolves.

### 2026-11-30 09:10 — 03-build — Task 7: Maitri accepts the PR #12 proposals
**Maitri asked/decided:** "accept all" to the five open PR #12 proposals: the quote must be in the cited chunks and the criterion text; ties go to the first run; a yes/no exception flag; fail-safe signals above *Not met*; exclusions cleared by absence (Medium).
**Claude did:** moved REVIEW_QUEUE item 2a to Resolved; removed the list from the PR description. No code change.
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** documentation only; 663 tests still pass on this branch (unchanged code).
**Production note:** none.

### 2026-11-30 08:55 — 03-build — Activity log partly lost on a branch switch (Claude's mistake); tech-lead PR rules
**Maitri asked/decided:** at bedtime she asked that PR descriptions say what Claude did, what problems it hit and where to focus her review, and approved updating the `tech-lead` agent to enforce it.
**Claude did:**
- Switched the main folder to the local `main` branch to start this PR. That local `main` was stale (from before #23) and still tracked `docs/journal/activity.jsonl`, so the switch overwrote the log on disk, and the `git pull --ff-only` that followed deleted it. 68 hook lines are lost: 641 just before the switch, 573 in the backup. They run from 06:47:29 to 08:19 UTC, the moment of the overwrite. The hook restarted the log at 08:52 UTC. (The times in today's earlier journal headings were estimated and run ahead of the clock; they are left as written, since the journal is append-only.) Claude didn't rebuild them: writing the log is denied, and rebuilding would be fabrication. The 06:47 backup was copied to `docs/journal/activity.backup-2026-11-30-0647.jsonl` (git-excluded). Logged as urgent in REVIEW_QUEUE. One push notification was sent; it gave the window as 06:47–11:00 UTC, which was wrong (it is 06:47–08:19 UTC). The `tech-lead` caught the wrong times.
- `.claude/agents/tech-lead.md`: the PR-description rule now asks for What I did / Problems I hit / Where to focus your review / Tests and results / Reviews / Needs Maitri's attention, at about 300–400 words.
**Claude proposed, Maitri changed/rejected:** proposal: CLAUDE.md still says "about 250 words" for PR descriptions; Maitri may want to align it (Claude may not edit CLAUDE.md).
**Verification:** documentation and agent text only; no code change.
**Production note:** an evidence log kept only on one developer's disk is fragile. Production audit logs belong in an append-only store with retention, not a working-tree file.

### 2026-11-30 10:40 — 03-build — Task 8 round 2: workflow uses chunk citations; exceptions, cautions, cited documents (PR #13)
**Maitri asked/decided:** "start on #13". When the `main` merge left 18 tests failing (the workflow didn't pass the now-required policy chunks), she chose to commit the merge and the wiring together ("Merge + wiring together"). Two rules, both decided by her: a citation's section label comes from the reviewed criteria file, not from chunk headings ("Use the reviewed label"); when the criterion's own section exists but lacks the text, search the whole document ("Search the whole document"). At bedtime she gave standing instructions for the rest of the build (memory note `overnight-plan-2026-11-30`).
**Claude did:** on `feat/08-workflow`:
- Before checking the branch out, untracked the activity log with a commit made without a checkout (9133fe7), so the log on disk wasn't touched. Merged `main`, re-applying feat/08's rename (`exclusion` → `not_met_by_absence`) onto Task 7's new verifier and keeping both journal and queue sides.
- `docs/03-tasks.md` Task 8 AC8–AC11; design D10 updated.
- Policy port `document_chunks` / `document_info` (`PolicyDocumentInfo`); `MockPolicyRetriever`; `PgPolicyRetriever` implements both and accepts no embedder (the worker never searches). `WorkflowDeps.retriever` required; production wiring in `factory.py`.
- `evaluate.py`: per-drug `_Sources`; code chooses each citation's chunks (`citing_chunks(section=…)`); version, URL and retrieval date from the register row; a criterion's own `document`; prompt v3 with `exception_applies`; `human_review_if` and `caution` passed to the verifier; rules decided by code go through `verify_policy_citation`; a criterion whose text is in no chunk is Unknown, whatever the verdict; `retrieved_chunk_ids` on the audit step.
- `citations.py` (AC11): own-section preference on a heading boundary; the section label is no longer compared or replaced; document checked; page checked only when both are known, and filled when missing. `PolicyCitation.url`. `criterion_results.caution`, added to the unmerged migration 0004.
**Claude proposed, Maitri changed/rejected:** Claude recommended "Unknown" when the own section lacks the text; Maitri chose to search the whole document (fewer Unknowns; a wrong-section citation can't be ruled out in that case).
**Verification:**
- Red (`test-author`, tests staged): collection errors (`app.adapters.rag.mock`, `PolicyDocumentInfo`), 8 domain failures (`section` keyword, AC11 rule), and with stub fixtures 39 workflow and 8 integration failures, all on the missing interface or AC behaviour. Three stale tests assumed unsigned criteria; they were re-pointed at unsigned copies with new switch-on and switch-off tests, with no assertion loosened.
- `reviewer`: 1 must-fix, fixed: an un-ingested policy plus a verdict with no quote could still route to Needs docs. Should-fix: AC11 reverses part of PR #12 (now decided by Maitri, recorded); the fallback (her decision); the migration edit breaks the dev DB (reset steps below); new files untracked (added); integration coverage of the unreviewed flag (added). Nit fixed: rules decided by code get the citation check. Logged in REVIEW_QUEUE: no register-vs-reviewed version check; unescaped quotes in prompt text.
- `tech-lead` task gate: CHANGES REQUIRED, 3 items, fixed: (1) the PR description misstated the live run (NIM fell back to OpenRouter) and the timings (61–196 s); (2) REVIEW_QUEUE still listed the Task 8 follow-up as to-do; (3) no log line when a policy has no chunks or a criterion's text isn't in any chunk. Added `policy_document_has_no_chunks` and `criterion_text_not_in_chunks` warnings (IDs only), tests first. Advisories taken: chunks chosen once per criterion, so the audit step equals the citations; D10 wording fixed; document info filtered to `current`. Logged: a narrower read-only policy port.
- Green: **745 passed** (integration included), ruff and `mypy --strict` clean.
- Live (NIM → OpenRouter fallback, real chunks from the dev DB, signed-off criteria): demo-1 READY_FOR_REVIEW, demo-2 NEEDS_DOCS, G11 NOT_MET, G14 READY_FOR_REVIEW (FDA stand-in, preferred product by rule). Every criterion verified against real chunks. 61–196 s per case.
**Dev DB reset (one time, Maitri's machine):** the local database ran 0004 before the `caution` column was added. From the repo root: `docker compose down`, `docker volume rm prior-auth-assistant_pgdata`, `docker compose up -d db`; then in `backend/`: `uv run alembic upgrade head`, `uv run python ../scripts/sync_registry.py`, `uv run python ../scripts/ingest_policies.py`. This loses only local demo cases, which are regenerated from events.
**Production note:** production migrations are append-only. Editing an unmerged migration is acceptable only because nothing outside this laptop has run it.

### 2026-11-30 09:04 — 03-build — Task 9 round 2: scenario cards, Task 8 fields through the API, stack merge (PR #14)
**Maitri asked/decided:** her standing orders from 2026-11-30: continue the stack one task at a time on the existing PRs, with feature branches checked out in her folder.
**Claude did:** on `feat/09-api`:
- Untracked the activity log with a commit made without a checkout, then checked the branch out and merged `feat/08-workflow` (PR #13 isn't merged yet). Only the journal conflicted (both sides kept). After the merge, 2 API tests were stale (criteria now signed off; prompt v3). The merge and this round's fixes are committed together, so no commit is red.
- Re-checked Task 9 against the current task list. AC5 gap: scenario cards lacked the cancer and the expected path. Added Task 9 AC8 (scenario cards) and AC9 (Task 8 fields reach the API) to `docs/03-tasks.md`.
- `app/patients/build.py`: `Overlay.expected_path` (required for `demo-*`, not blank); `index.json` gains `cancer` (first condition) and `expected_path`; the 5 demo overlays got their expected path from PRD §6; `data/patients/build/index.json` regenerated (bundles byte-identical). `/simulation/scenarios` returns both.
- Proposals logged in REVIEW_QUEUE (2c, 2d): the custom order filters patients by payer instead of choosing one; and a possible `GET /simulation/regimens`.
**Claude proposed, Maitri changed/rejected:** proposals awaiting Maitri: 2c and 2d above.
**Verification:**
- Red (`test-author`, tests staged): 19 failed (unknown `expected_path` field, missing `cancer` / `expected_path` keys, demo overlay without an expected path accepted); later 1 failed (a whitespace-only expected path accepted). The AC9 tests passed at once: the fields already flowed through `SELECT *`.
- `reviewer`: no blockers. Should-fix: the AC7 secret scan only checked prefixes (now plants sentinel keys and scans every read endpoint, including audit and outbox); no API source for the regimen picker (proposal 2d); this journal entry. Nits: a blank expected path (fixed); the import placement (fixed); "first condition is the cancer" is assumed, not enforced (documented).
- Green: **793 passed**, ruff and `mypy --strict` clean.
- `tech-lead` task gate: CHANGES REQUIRED, 1 item, fixed: the PR implied an API change for AC9, but the fields already reached the API and only tests were added. Advisories taken: one `is_demo_case` helper; a comment that overlays list the cancer first; strict index keys in `/simulation/scenarios`; review-queue items reordered.
- **Times:** from this entry on, journal times are UTC, taken from the clock. Today's earlier headings (06:55, 08:30, 09:10, 10:40) were estimates; the Task 8 merge commit is 08:17 UTC. They are left as written because the journal is append-only.
**Production note:** scenario metadata is demo-only; production orders come from the EHR with no expected path.

### 2026-11-30 09:21 UTC — 03-build — Task 10 round 2: resubmit a pended case; stack merge (PR #15)
**Maitri asked/decided:** her standing orders from 2026-11-30 (continue the stack one task at a time).
**Claude did:** on `feat/10-actions`:
- Untracked the activity log on the local branch without a checkout, checked it out, and merged `feat/09-api`. Conflicts were in three test files plus the journal. Task 10's test-only `reviewed_dir` / `reviewed_criteria_copy` (a temporary reviewed copy of the criteria) were dropped, because Maitri signed the committed criteria off; `reviewed=False` tests now use `unsigned_criteria_dir`. Import blocks were unioned. A first attempt took Task 9's whole files, which would have dropped Task 10's fixture move and new cleanup tables; Claude re-created the conflicts and resolved them hunk by hunk.
- Re-checked Task 10 against the task list. AC8 (resubmit a pended case) had no endpoint. Added `POST /cases/{id}/resubmit` (required `additional_information`, 1–2000 characters, spaces stripped) and `db.actions.resubmit_pended`, sharing one `_hand_off` helper with approve-handoff, so the guards are identical. Approve-handoff now refuses a PENDED case (AC2, "any other state → 409"); one existing test changed from 200 to 409 (logged in REVIEW_QUEUE 2e). Free-text `reason` and `additional_information` are refused when blank. (An earlier journal line said "pended → resubmitted by a person" via approve; that path is now `/resubmit`.)
**Claude proposed, Maitri changed/rejected:** proposal (REVIEW_QUEUE 2e): add `/resubmit` and `/resolve` to the design §12 API table.
**Verification:**
- Red (`test-author`, tests staged): 15 AC8 tests failed on the missing route (404); later 3 failed (approve from PENDED allowed; whitespace-only text accepted twice).
- `reviewer`: no blockers. Should-fix: approve-handoff from PENDED bypassed resubmit (fixed); this journal entry. Nits fixed: blank text, docstrings, unused `CASE_TABLES`. Confirmed nothing from either side was lost in the merge, and that the packet still holds verified facts only (the caution is not in the packet, by design: it's an internal note).
- Green: **834 passed**, ruff and `mypy --strict` clean.
**Production note:** a real resubmission goes through CoverMyMeds' own "respond to request for information" flow, with the attachments the insurer asked for, not a new submission.

### 2026-11-30 09:38 UTC — 03-build — Task 11 round 2: product-code change vs new drug, retry-safe drift, stack merge (PR #16)
**Maitri asked/decided:** her standing orders from 2026-11-30 (continue the stack one task at a time).
**Claude did:** on `feat/11-drift`:
- Untracked the activity log on the local branch without a checkout, checked it out, and merged `feat/10-actions`. Conflicts were in REVIEW_QUEUE (kept feat/10's updated speed and live lines plus feat/11's item 9) and the journal (both sides kept). Removed the obsolete `reviewed_criteria_copy` from the drift tests (criteria are signed off).
- G6 (Keytruda → Keytruda Qlex): drift was detected, but the new J9277 case is now evaluated against the Qlex criteria file (`pembrolizumab-qlex`, since PR #9). `test-author` moved the test's scripted answers to the Qlex criterion IDs and added checks (Qlex drug, citations in the Qlex section, one drift alert).
- Reviewer fix 1: `config/payers.yaml` drugs gain an optional `molecule` (Keytruda Qlex → pembrolizumab); `Catalog.molecule_by_code()`. `compare_regimens` tells a **product code change** (same molecule, e.g. J9271 → J9277 or J9035 → Q5107) from a **new drug**. A product change is still drift, but it cites the PA-list rule for the new code; UHC's "Adding a new injectable chemotherapy drug…" is cited only for a different medicine. Logged as a proposal (REVIEW_QUEUE item 9).
- Reviewer fix 2: a retried regimen-change job no longer goes to Needs human review. `approvals.drifted_by_case_id` (added to the unmerged migration 0005) records which case retired an approval, so a retry recognises its own drift and evaluates the new regimen.
**Claude proposed, Maitri changed/rejected:** proposal awaiting Maitri: the product-change citation (REVIEW_QUEUE item 9).
**Verification:**
- Red (`test-author`, tests staged): the drift unit tests failed at import (`Catalog` has no `molecule_by_code`); the retry test failed with the bug itself (`replaces_case_id … is not an active approval`, NEEDS_HUMAN_REVIEW).
- `reviewer`: no blockers. Should-fix: the UHC product-change citation (fixed); retry after drift (fixed); this journal entry. Nits: unused `tmp_path` (removed). Not fixed: the drift-alert outbox row puts codes in `drug_id`; documented here.
- Green: **861 passed**, ruff and `mypy --strict` clean.
- `tech-lead` task gate: CHANGES REQUIRED on the PR description only: it understated the dev-database reset (migration 0005 was edited too, so a database that ran #15's 0005 needs the reset again), and the tech-lead line was a placeholder. Both fixed. Code advisories (the retry step's audit detail, drift log lines, `molecule` validation, a required `molecule_of`, codes in `outbox.drug_id`) are logged in REVIEW_QUEUE item 9.
**Production note:** real authorizations name specific HCPCS codes and units, so a product change needs a new or updated authorization even for the same molecule; payers differ on whether it's a new request or an amendment.

### 2026-11-30 09:55 UTC — 03-build — Task 12 round 2: UI for scenario cards, resubmit and cautions; stack merge (PR #18)
**Maitri asked/decided:** her standing orders from 2026-11-30 (continue the stack one task at a time, up to Task 12).
**Claude did:** on `feat/12-ui`:
- The local branch already untracked the activity log (3bf555e, from before). Checked it out and merged `feat/11-drift`. Conflicts were in `.gitignore` (kept the frontend build lines), REVIEW_QUEUE and the journal (both sides kept).
- After the merge: the UI contract test called the drift test helper with an argument it no longer takes (fixed); the recorded UI fixtures were out of date (re-recorded with `RECORD_UI_FIXTURES=1`, which adds cancer, expected path, caution, chunk IDs, URL, prompt v3 and signed-off criteria). `test-author` adapted 3 stale frontend tests (the unreviewed marker via a derived fixture; version and as-of date read from the fixture; prompt v3), with nothing loosened.
- Added Task 12 AC11–AC13 and their test cases. UI: scenario cards show the cancer and expected path; a Pended case shows a Resubmit form ("Information for the insurer", required, disabled while blank) that posts to `/cases/{id}/resubmit`; the hand-off reference shows the latest submission; reviewer cautions show next to their criterion. REVIEW_QUEUE item 10 rewritten (what's done, what still waits on proposals 2c and 2d).
**Claude proposed, Maitri changed/rejected:** none this round.
**Verification:**
- Red (`test-author`, tests staged): 7 failed (no cancer or expected path on the cards; no textbox "Information for the insurer"; no "Reviewer's note"). After the code, 1 failed (the new reference after a resubmission wasn't shown, because `HandoffReference` read only `approve_handoff`); fixed.
- `reviewer`: no blockers. Should-fix: the test-case list for AC11–AC13 (added); this journal entry; stage every change before the merge commit (done). Nits: synthetic register values in the fixtures (documented in the contract test); show the hand-off blockers ahead of time in the resubmit form (not done; a refusal is shown as an alert).
- Green: frontend **48 passed**, ESLint and `tsc` clean; backend **864 passed**, ruff and `mypy --strict` clean.
- `tech-lead` task gate: CHANGES REQUIRED, 3 items, fixed: a stale test comment ("unreviewed criteria under the demo switch"); the PR didn't name the ACs or say that Claude added AC11–AC13; the tech-lead line was a placeholder (the second time; from now on the line is written before the gate runs). Advisories not taken: show the hand-off blockers in the resubmit form; named constants for the text limits.
- Screenshots not refreshed: the dev database needs Maitri's one-time reset (new columns) before the live app can run this branch.
**Production note:** a real resubmission attaches documents in CoverMyMeds; the prototype sends text only.

### 2026-11-30 10:31 UTC — 03-build — Task 13: golden set G01–G15, scorer and live runner (new PR)
**Maitri asked/decided:** her standing orders from 2026-11-30 (after Task 12, new PRs with the same rules).
**Claude did:** on the new branch `feat/13-evals` (from `feat/12-ui`):
- `test-author` wrote `evals/golden/G01.yaml` to `G15.yaml` (expected path, per-drug PA, per-criterion status, drift and duplicate expectations) from the PRD, the signed-off criteria, the PA lists and the overlays, **before any eval code existed**, plus the red tests. It listed 7 expectations it couldn't pin down; they're in REVIEW_QUEUE 2f for Maitri.
- `backend/evals/`: `golden.py` (schema; a bad file is rejected by name), `scoring.py` (PRD §9 scorecard: path, Met citations, rejected quotes, invented criteria, correct Unknown, PA needed per drug, criteria, timings; a missing outcome fails every metric), `run.py` (`uv run python -m evals.run --provider nim|openrouter|ollama [--only …]`: one provider only, reads the dev DB and never writes it, G13 in a rolled-back transaction, a crashing case is recorded and scored as a failure, results JSON with models, prompt version and commit). `accept_event_in(conn, …)` split out of `accept_event`; `BuiltChain.models`.
**Claude proposed, Maitri changed/rejected:** proposals awaiting Maitri: REVIEW_QUEUE 2f (expectations) and 2g (timeout).
**Verification:**
- Red (`test-author`, tests staged): `ModuleNotFoundError: No module named 'evals'`. After review, 10 failed and 1 collection error, all on the requested changes (per-drug PA, unexpected drugs, rejected quotes, correct Unknown with no invented criteria, the runner functions).
- `reviewer`: 1 blocker (one crashing case aborted the whole run and lost every result), fixed. Should-fix, all fixed: "Met with valid citations" can't fail by construction (now documented, plus a rejected-quotes metric); PA per drug as in the PRD; extra drugs penalised; G07's correct Unknown requires no invented criterion; an empty provider chain refused; model, prompt version and commit recorded; runner tests with FakeLlm. Nits fixed: unknown `--only` id refused, no `assert` for control flow, index read once, per-drug criteria-file check in the golden test.
- `tech-lead` task gate: CHANGES REQUIRED, 2 items, fixed: (1) the runner built its own `WorkflowDeps` and skipped the registry gate (approved criteria hashes, active PA lists); it now reuses `build_deps` with only the provider and recorder replaced. (2) The PR didn't say that the committed results file uses the first scorer's format (PA per case 14/15; no model, prompt or commit fields). Advisories: the rejected-citations label renamed to "rejected or missing"; "9/15 over 60 s" added; reason codes logged in REVIEW_QUEUE 2g.
- Green: **917 passed**, ruff, format and `mypy --strict` (app and evals) clean.
- **Live NIM run** (`evals/results/golden-nim-20261130-102658.json`, scored with the first scorer; re-scored with the final one, which the saved data allows except rejected quotes): path 11/15, criteria 9/15, PA needed 42/45, invented 0, correct Unknown 3/4, mean 62 s, max 90 s. All Keytruda IV cases (G01, G11, G12, G13, G15) were Unknown. A diagnostic run of G01 showed the cause: a provider timeout (the prompt takes about 90 s; the timeout is 90 s); a second try passed in 89.3 s. REVIEW_QUEUE 2g. Live calls this session: 3 runs plus 2 single-case diagnostics.
**Production note:** an eval in production runs on a schedule against a pinned model version, with the timeout and retry policy of the real service, and tracks scores over time.

### 2026-11-30 11:03 UTC — 03-build — Task 14: Playwright demo smoke test with a recorded model (new PR)
**Maitri asked/decided:** her standing orders from 2026-11-30 (new PRs after Task 12, same rules).
**Claude did:** on the new branch `feat/14-e2e` (from `feat/13-evals`):
- Task 14 AC6 (recorded mode) and AC7 (own database) added to `docs/03-tasks.md`. They spell out how design §15's "recorded responses" works.
- `app/adapters/llm/recorded.py` `MockRecordedLlm`: replies keyed by a SHA-256 of the exact prompt; an unrecorded prompt raises a non-retryable provider error, so the case fails safe. It is on only when `PRIOR_AUTH_RECORDED_LLM` is set (`settings.llm.recorded_responses`), and `build_deps` picks it then.
- `scripts/record_e2e_llm.py` builds `data/recorded-llm/e2e.json` (5 prompts: demo-1, demo-2, demo-3, G14, and demo-5's regimen change taken from the seeds file) by running the workflow with `FakeLlm` and the reviewed verdict scripts of the workflow tests. No live calls. `tests/llm/test_e2e_recordings.py` fails in CI when the committed file is stale.
- `scripts/e2e_setup.py` drops and recreates only `priorauth_e2e` (it refuses any other name), then migrates, syncs, ingests and seeds. The dev database is never touched.
- `frontend/playwright.config.ts` starts its own API (8100), worker and Vite (5190) in recorded mode on the e2e database; `npm run e2e` builds the fresh database first. `@playwright/test` is pinned to 1.65.1 (design §15). Chromium was downloaded. The README has a Testing section.
- The first e2e run surfaced a React duplicate-key warning: identical notes ("part of the regimen request…") were used as keys. Fixed in `CasePage.tsx` and `DrugSection.tsx`.
**Claude proposed, Maitri changed/rejected:** none this round.
**Verification:**
- Red (`test-author`, tests staged): backend `ModuleNotFoundError: app.adapters.llm.recorded` (2 files); Playwright 8 failed (no config, no base URL); later the staleness test failed (`build_recordings` missing).
- `reviewer`: no blockers. Should-fix, all fixed: stale recordings not caught by CI (staleness test added; demo-5 codes from the seeds); Playwright was a version range (pinned); setup was a manual step (`npm run e2e` runs it). Nits fixed: an honest guard comment, one shared `E2E_DATABASE_URL`, e2e files type-checked. Not done: a startup warning when recorded mode is on (it can only be set by an environment variable, and it fails safe).
- `tech-lead` task gate: code approved; CHANGES REQUIRED on labelling and the PR text, fixed: AC6–AC7 are now marked as Claude's proposals (REVIEW_QUEUE 2h); the PR's merge order, the dev-database reset and "drafts aren't recorded" are explained. Advisories taken: recordings built with the demo switch off (as in the e2e run); the database URL printed safely. Logged: a startup log line in recorded mode. Not verifiable this time: whether the red-run tests changed after staging, because the final code and tests were staged together; next time they'll be staged separately.
- Green: backend **937 passed**, ruff, format and `mypy --strict` clean; frontend **48 passed**, ESLint and `tsc` clean; **`npm run e2e`: 8/8 passed** (three runs, fresh database each time, about 47 s).
**Production note:** a real smoke test runs against a staging environment with its own seeded test data, on every deploy; recorded responses would be refreshed from the model in use.

### 2026-11-30 11:15 UTC — 03-build — Task 15: README, production readiness and demo script (new PR)
**Maitri asked/decided:** her standing orders from 2026-11-30 (new PRs after Task 12).
**Claude did:** on the new branch `feat/15-docs` (from `feat/14-e2e`):
- `docs/demo-script.md` (new): the 5 demo cases, each with the clicks, what's on screen and the point it makes, plus an opening line, closing points and "if something goes wrong".
- `docs/05-production-readiness.md`: new rows for policy retrieval, the recorded smoke-test model, golden-set evals, citation chunks (PDF headings) and the edited migrations; a "Simplifications" section (resubmit, drift by code, template drafts in recorded mode, free-model speed); risks added during the build (wrong-section citation fallback, string-matched eval metrics, the activity log on one disk).
- `README.md`: the current status (Tasks 1–15 built, the PR merge order), the build decisions Maitri made, the full subagent list, the golden set and the demo script in the repo guide, and the one-time dev-database reset.
**Claude proposed, Maitri changed/rejected:** none.
**Verification:**
- Red (`test-author`, test staged): `tests/test_docs_links.py`: 1 failed: the production-readiness doc didn't name `MockPolicyRetriever` (added). No broken links.
- `reviewer`: no blockers. Should-fix, all fixed: the demo script claimed the screen shows "switch to Mvasi" and "provider_unavailable" (neither is shown; now it describes only what's on screen, plus a spoken line); `npm run e2e` was presented as a way to demo (it isn't); a stale README line; the policy-download step came after the sync (moved before it); no glossary for a domain newcomer (added); the clean-clone gap is now in REVIEW_QUEUE 2i. Nits fixed: reset wording, `docker compose down -v`, PR #24 named, the seeded case ID given. Logged: the care-team note doesn't name the preferred product.
- `tech-lead` task gate: CHANGES REQUIRED, 4 items, fixed: demo case 5 runs only once (the script now warns, and the troubleshooting says to reset the database); the README setup was still Maitri's personal checklist (now a newcomer's: Node 24 LTS install, `ollama pull qwen3:4b` as optional, no Claude-specific steps); the run block was split into one-time setup and three terminals; the production doc named a nonexistent `MockEhr`. Advisories taken: the duplicate download note removed; Case 3's amber Reviewer's note explained; the migrations row moved to Known risks. Not done: a reverse check that each `Mock*` named in the doc exists.
- Green: **951 passed**.
- README checklist: every script it names exists. A clean-clone run wasn't possible here (the policy source files are gitignored and must be downloaded from `data/sources.md`, as the README says).
**Production note:** none (documentation).

### 2026-11-30 11:34 UTC — 03-build — Beginner's guide for running, debugging and changing the project without AI (new PR)
**Maitri asked/decided:** at bedtime on 2026-11-30: "after all your tasks are complete, … a document that explains me how I can use this project if I have no access to AI, explaining me how to debug, how to run code, how to troubleshoot, assuming I am a junior engineer and have no python or react or rag or llms experience."
**Claude did:** on the new branch `feat/16-beginners-guide` (from `feat/15-docs`): `docs/beginners-guide.md` covers what the project does, the pieces and how they talk, a folder map, daily start and stop, using the app, running the checks, debugging (audit trail, logs, database queries, the API's /docs page, the code path a case takes), a troubleshooting table, safe changes (settings, criteria, prompts, migrations, UI), git basics, RAG and LLMs in plain words, official docs links and a glossary. It is linked from the README. Task 16 (the "could" items) was skipped: optional, and the guide was asked for once the tasks were done.
**Claude proposed, Maitri changed/rejected:** none. Pending her decision: the PowerShell script setting (use `npm.cmd`, or allow local scripts for her user), and skipping Task 16.
- `tech-lead`: APPROVE; about 40 commands, labels, paths and names spot-checked against the code, all matching. Advisories taken: one `mypy` form; this field corrected; the PR says the branch number isn't Task 16.
**Verification:**
- `test-author` extended `tests/test_docs_links.py`: the guide's links resolve, and every backend path and script it names exists (18 passed; nothing failed in the guide).
- `reviewer`: 2 must-fix, both fixed: PowerShell blocks `npm` and `check.ps1` on this machine ("running scripts is disabled"; now explained with both options); an example test filter matched nothing (replaced with a real one, verified). Should-fix, all fixed: the reset deletes data (said inline); Re-check needs a reason and Resolve; `print` output and restarts; the full after-pull steps; demo case 5 runs once; no hard-coded pass counts; `All checks passed.`; criteria edits aren't detected automatically; where the prompt version lives; the Playwright browser download; `/health`'s `db` field; `backend/app/db/` in the folder map; the results path; glossary terms (EHR, NCCN, FDA, HCPCS, PRD, biologic). Most nits fixed.
**Production note:** none (documentation).

### 2026-11-30 11:43 UTC — 03-build — End of the unattended session: tech-lead session audit
**Maitri asked/decided:** CLAUDE.md: at the end of every unattended session, run the `tech-lead` session audit and fix or log its required findings.
**Claude did:** ran the audit over `origin/main..feat/16-beginners-guide` (Tasks 8–16 plus the guide) and PR #24. Fixed its 3 required findings, all documentation: (1) REVIEW_QUEUE wrongly said the approved design wasn't edited; it now says D10 was amended in PR #13, and D10's last sentence is marked as Claude's rule (Proposal); (2) four differences from the design (merged graph nodes, the packet built at hand-off, drift as a function, no `reset_demo.py`, an undocumented regimen-change endpoint) are now REVIEW_QUEUE 2j for Maitri; (3) the stack's REVIEW_QUEUE now points to the urgent log-loss item on PR #24, lists the two PR #28 decisions (2k) and warns about the merge conflicts. Advisories logged as 2l. Stale numbers fixed (README PR list, production doc). Correction to the Task 10 round-2 entry: its `tech-lead` gate returned APPROVE (recorded in PR #15), which that entry omitted.
**Claude proposed, Maitri changed/rejected:** proposals awaiting Maitri: REVIEW_QUEUE 2c–2l.
**Verification:** the auditor ran backend **955 passed** and frontend **48 passed**; ruff, mypy, ESLint and tsc clean; CI green on all 10 open PRs. Verdict: CHANGES REQUIRED (docs only), all fixed in this commit.
**Production note:** none.


### 2026-11-30 16:55 UTC — 04-testing — Build merged and approved; first full test run
**Maitri asked/decided:** merged the whole stack into `main` herself ("everything merged into main"), then "approved" the build and "yes raise the timeout to 150s" (REVIEW_QUEUE 2g). Earlier today she chose to skip line-by-line code review and focus on running, explaining and demoing the prototype for her interview.
**Claude did:**
- Reset the dev database with her approval ("yes, reset the database"), reloaded it, ran demo cases 1–4 live (all four gave the expected result; demo-1 took about 5.5 min because NIM returned 503 and the app fell back to OpenRouter).
- Found that GitHub kept the stacked PRs' base on `feat/10-actions`, so #16, #18 and #25–#28 landed there, not on `main`. Opened bridge PRs #30 and #31 (no new code) for Maitri to merge. Resolved #24's conflicts (`docs/REVIEW_QUEUE.md`, `docs/BUILD_JOURNAL.md`, keeping both sides) and pushed.
- On `feat/17-testing`: `config/settings.yaml` `llm.timeout_seconds` 90 → 150. The `evaluator` subagent ran the checks and one live golden-set run, and wrote `docs/04-test-report.md` and `evals/results/golden-nim-20261130-164648.json`. Claude checked the headline numbers against the results file and the G10 explanation against `app/workflow/graph.py`. Updated README (phase status) and REVIEW_QUEUE (new item 2m, resolved items).
**Evaluator findings:** golden set meets 3 of 6 PRD §9 targets: met-with-citation 15/15, invented facts 0, and every miss failed safe to human review. Misses: path 12/15 (G01 and G13 timed out at 150 s on NIM alone; G05 one-off Unknown, passed on rerun), correct Unknown 3/4 (G08, open question 2f), PA needed 42/45 (G10 stops at the unsupported code, correcting 2f's explanation), time mean 89 s / max 150 s against about 60 s. Compared with the first run: path 11 → 12, criteria 9 → 11.
**Claude proposed, Maitri changed/rejected:** proposals in REVIEW_QUEUE 2m (how to handle demo-1 timeouts; the speed target; saving the model's reason for every Unknown).
**Verification:** backend ruff and mypy clean, pytest 955 passed; frontend lint and typecheck clean, 48 passed; `npm run e2e` 8/8. Live calls: one full golden run on NIM (about 16 requests) plus one single-case rerun; OpenRouter and Ollama 0. The `reviewer` and `tech-lead` gates weren't run for this phase-gate commit (documentation, one config value and eval output); stated here so it isn't mistaken for a reviewed build task.
**Production note:** the eval calls one provider at a time, while the app uses the fallback chain, so eval timeouts overstate what users would see. Production needs a faster or dedicated model and scheduled evals on a pinned model version.

### 2026-11-30 17:25 UTC — 04-testing — Speed experiment: model thinking off (reverted)
**Maitri asked/decided:** "Is there a way to fasten the processing?" She approved one experiment and a golden-set rerun ("yes, go ahead"), on the condition, set by Claude's proposal, that the change is undone if quality drops.
**Claude did:** noticed that the NIM provider, unlike Ollama, had no `reasoning_effort` setting. A single-case timing of G01 with `reasoning_effort: none` (scratchpad script, settings copied in memory) gave the right result in 9.1 s, against a 150 s timeout before. With the setting in `config/settings.yaml`, the full golden set (live run 2 of this session) ran at mean 6 s / max 9 s with path 12/15, but G12 went from *Not met* to a wrong *Ready for review* (missed exclusion) and G02 from *Needs documents* to *Not met*. Reverted the setting. Recorded the comparison in `docs/04-test-report.md`; results kept in `evals/results/golden-nim-20261130-172110.json`. The running worker never loaded the setting.
**Claude proposed, Maitri changed/rejected:** proposal: one more run with `reasoning_effort: low` (REVIEW_QUEUE 2m).
**Verification:** config and LLM adapter tests 138 passed with the setting; golden scores above. Live calls this session: 2 full golden runs and 2 single-case runs.
**Production note:** speed and judgement trade off on this free model. Production should pick a model by golden-set accuracy first, then speed; a faster dedicated deployment or per-drug parallel checks cut time without losing reasoning.

### 2026-11-30 17:45 UTC — 04-testing — Task 17: progress panel while a case is checking
**Maitri asked/decided:** "can we add something on the UI side that makes this visible to the user if it takes longer than 10-15 seconds?" She approved Claude's proposal ("yes, go ahead"): a live step list, an elapsed timer, a slow notice after 15 s and a stuck warning after 3 min, UI only. She asked for it before the speed cascade proposal, which still waits for her decision.
**Claude did:** added Task 17 to `docs/03-tasks.md` (6 ACs and edge cases, marked as her request with Claude's details). The `test-author` wrote `frontend/src/features/case/CaseProgress.test.tsx` (new) and appended AC5 tests to `features/queue/QueuePage.test.tsx`. Red run: 29 new tests failed for the expected reasons (no progress region; `SLOW_AFTER_MS`/`STUCK_AFTER_MS` missing; no timer in the queue badge), and 2 guard tests and all 48 existing tests passed. Then Claude built:
- `frontend/src/lib/elapsed.ts`
- `frontend/src/features/case/CaseProgress.tsx`
- the thresholds in `frontend/src/config.ts`
- a `poll` option on `useAudit`
- the panel in `CasePage.tsx` and the badge timer in `QueuePage.tsx`

The panel keeps the old sentence "Checking the chart and the policy" as its heading, so an existing test still holds. Live check: sent one demo-2 order to the running app. At 1:17 the panel showed steps 1–4 done, the AI step in progress and the slow notice, and the queue showed "Checking · 1:20". Screenshots are in `docs/screenshots/task-17/`. The UI dev server started that morning had gone stale after branch switches (it couldn't resolve `@/lib/format`), and restarting it fixed it.
**Reviewer findings:** no must-fix. Fixed: wording that depends on status for a *New* case's stuck warning, the duration text for any threshold, `role="status"` so the stuck warning is announced, and a tightened `Elapsed` prop type. Logged instead of fixed:
- a case retried after a worker crash keeps its start time (production-readiness known risk; needs a run ID)
- the full audit is re-read every 2 s while checking (production work list)
- the copy question (REVIEW_QUEUE 2n)

The reviewer confirmed no test-author test changed after staging.
**Claude proposed, Maitri changed/rejected:** proposal: REVIEW_QUEUE 2n (the slow-notice wording).
**Verification:** `npm test` 79 passed (48 existing + 31 new); `npm run typecheck` and `npm run lint` clean. No backend change.
**Production note:** progress comes from polling the audit trail. Production would push progress (server-sent events) or serve a small progress endpoint.

### 2026-11-30 18:10 UTC — 04-testing — Two proposals added to the to-do list
**Maitri asked/decided:** while testing the Outbox, she noticed drafts can't be edited. She asked to add that and the speed cascade to the to-do list ("Can you add this and speed cascade to todo list"). Neither is approved to build.
**Claude did:** checked the docs: editing drafts was never specified (Task 8 AC6 "unsent for review", Task 10 AC4 send only; edit appears only in FR-20, the unbuilt clinical summary). Added "Proposed Task 18" (edit a draft before sending) and "Proposed Task 19" (speed cascade) at the end of `docs/03-tasks.md`, and REVIEW_QUEUE 2o.
**Claude proposed, Maitri changed/rejected:** both tasks are Claude's proposals, awaiting her go.
**Verification:** documentation only; the docs link tests pass. The `reviewer` and `tech-lead` weren't run (docs only).
**Production note:** none.

### 2026-11-30 19:20 UTC — 04-testing — Task 19: speed cascade
**Maitri asked/decided:** "go ahead and build Task 19, the speed cascade". She is presenting it at the interview tomorrow. She did not choose the risk rules or the ACs: those are Claude's, written into `docs/03-tasks.md` (Task 19) from the approved proposal.
**Claude did:**
- Wrote the full Task 19 (8 ACs, test cases) in `docs/03-tasks.md` and marked the to-do proposal as promoted.
- `test-author` wrote 6 test files first:
  - red run: 4 files failed at import, because `app.domain.cascade`, `CascadeSettings` and `build_fast_chain` didn't exist yet
  - the workflow/eval files: 40 of 43 failed on the missing `fast_llm_backend`, `cascade` and `reasoning_effort`
  - 3 guards passed
  - the existing 955 tests still passed
- Built:
  - `app/domain/cascade.py`: pure rules A, B and C, plus the never-list
  - `CascadeSettings` (`llm.cascade`, off in `config/settings.yaml`)
  - `build_chain(reasoning_effort=)` and `build_fast_chain`, with one shared rate limiter per provider
  - `WorkflowDeps.fast_llm_backend`, wired in `build_deps` (not in recorded mode)
  - `evaluate.py`: a fast pass, then parallel careful re-checks of one criterion each. Calls run on worker threads, and audit steps are recorded on the main thread in criterion order. A failed re-check is Unknown and never falls back to the fast answer. Confidence comes from the kept calls.
  - `evals/run.py`: `--cascade`, payload fields `cascade` and `fast_reasoning_effort`, and the new notes added to `NOT_A_REJECTION`
  - README eval command; `docs/05-production-readiness.md` risks
- Two tests adapted to the real interface, without weakening them:
  - quoted `"yes"`/`"on"`, because bare yes/on are YAML booleans (same as `tests/test_config.py`)
  - the careful-prompt test takes the chart block with `rsplit`, because the instructions also say `<chart>`
**Claude proposed, Maitri changed/rejected:** the cascade stays off by default until Maitri decides (REVIEW_QUEUE 2p; recommendation: turn it on).
- `reviewer`: no must-fix.
- Fixed from its findings:
  - one rate limiter per provider shared by both chains
  - stable order for the "dropped" notes
  - no audit step for a drug with no criteria
  - no careful pass after a refused prompt
  - the stale to-do entry
  - a comment on the cascade-off audit shape
- Not done:
  - Keeping Ollama's `none` setting on the fast pass. Tried and reverted, because it changes AC3. Logged in 05 instead, with "a careful re-check answered by Ollama has thinking off".
  - Hashing invented ids in logs: a pre-existing pattern, ids are capped at 100 characters.
**Verification:**
- Backend: 1074 passed (955 + 119 new); ruff and mypy clean.
- Live golden run with `--cascade` (run 1 of this session): path **15/15**, Met cited 15/15, invented 0, criteria statuses 14/15 (G08), Unknown 3/4 (G08), PA 42/45 (G10).
- Time: mean 47 s, median 8 s, max 237 s; thinking on was mean 89 s.
- G12 and G02 were both right. `evals/results/golden-nim-cascade-20261130-191707.json`; details in `docs/04-test-report.md`.
**Production note:**
- A careful re-check is only as careful as the provider that answers it.
- Production needs a careful model that always reasons, and an alert when a re-check is answered by a non-reasoning fallback.
- Slow cases are bounded by their slowest re-check: three took over 2 minutes on the free model.
- **Task 19 `tech-lead` gate (2026-11-30):**
  - **Round 1, CHANGES REQUIRED.** Two required findings:
    - The PR description: the red-run guard tests weren't mentioned, a required section was missing, the rules weren't labelled as Claude's proposal, and problems were left out.
    - The dense AC6 confidence logic needed a documented helper.
  - **What was fixed:**
    - `_cascade` helper.
    - Advisories applied: one `SelfRating`, `MET`/`CriterionStatus` reused, `citations.biomarker_code` made public for Rule B, a `careful_recheck_failed` log, a cascade line in 02-design §10, and the base-commit note in the test report.
    - Not applied: REVIEW_QUEUE 2o, because open PR #35 edits that line. 2p covers it.
  - **Round 2:** APPROVE once the PR description was trimmed to its text (done).
  - **Checks:** 1074 passed; ruff and mypy clean.

### 2026-11-30 20:00 UTC — 04-testing — Task 19: cascade on by default; deck v3 updated
**Maitri asked/decided:** "yes turn it on by default and update the deck v3". She said v3 had been created by a parallel agent, to update that one, and closed it in PowerPoint before the save.
**Claude did:**
- `config/settings.yaml`: `llm.cascade.enabled: true`, with the reason in a comment.
- The two Task 19 tests that pinned the committed default to off now pin it to on:
  - `test_ac1_committed_settings_turn_the_cascade_on`
  - `test_ac1_committed_settings_build_the_fast_chain`
  - Both encoded "off until Maitri decides" (AC8), and she decided. The code default (`CascadeSettings.enabled = False`) is unchanged and still tested.
- Recorded the decision in `docs/03-tasks.md` (under AC8), 02-design §10, the 04 test report, 05 and REVIEW_QUEUE 2p. Rules A–C are still awaiting her confirmation.
- Deck `Prior-Auth-Assistant-Interview-v3.pptx` (outside the repo):
  - Slide 15 shows the golden-set result: 15/15 right, 47 s a case, against 12/15 and 89 s. Its speaker note's placeholder was replaced with the results.
  - Slide 13's test count went from 1,042 to 1,161 (1,074 backend + 79 frontend + 8 e2e), on the slide and in its note.
  - Edited with python-pptx; the file was unchanged since it was read, and validation passed.
**Claude proposed, Maitri changed/rejected:** she accepted the recommendation in 2p.
**Verification:** backend 1074 passed; ruff and mypy clean; the edited slides were rendered in PowerPoint and checked.
**Production note:** a configuration change only. The running worker must be restarted to use it.

### 2026-11-30 19:41 UTC — 04-testing — Task 19: risk rules A–C confirmed
**Maitri asked/decided:** "risk rules A-C confirmed, update the PR #36 before I merge".
**Claude did:** recorded her confirmation in `docs/03-tasks.md` (Task 19 header) and marked REVIEW_QUEUE 2p resolved. Updated the PR #36 description: the rules are no longer labelled as awaiting her confirmation.
**Claude proposed, Maitri changed/rejected:** she accepted rules A–C as proposed, with no changes.
**Verification:** documentation only; the docs link tests pass.
**Production note:** none.

### 2026-11-30 22:30 UTC — 04-testing — Task 21: plain-language case screen
**Maitri asked/decided:** "This screen is extremely healthcare technical and too much for a prototype, we need to simplify this so it's easy to understand, also I want to add a few features, I need to be able to see the exact EHR order that is simulated, patient chart." From Claude's options she chose "plain first, proof folded" and "readable + raw toggle", then said "ok go ahead" and "do Task 21 first".
**Claude did:**
- Wrote Task 21 (plain screen) and Task 22 (order and chart tab) in `docs/03-tasks.md`. Task 22 isn't built yet.
- **Red:** `test-author` wrote `backend/tests/test_criteria_labels.py`, `backend/tests/integration/test_plain_labels_api.py` and `frontend/src/features/case/DrugSection.test.tsx`. The backend modules failed at import (`load_criteria_labels` didn't exist) and 21 frontend tests failed for the missing UI. The 1,074 existing backend and 79 existing frontend tests passed. The new tests were staged before any code was written.
- **Green:**
  - `config/criteria-labels.yaml`: 27 plain names, display only. `data/criteria/` is unchanged.
  - `app.config.load_criteria_labels` and the `Settings.criteria_labels_file` setting. The file loads at startup, and a bad file is a `ConfigError`.
  - `GET /cases/{id}` adds `plain_label` to each result.
  - `DrugSection.tsx`: plain verdict, plain name, "Why:", and a "Show proof" disclosure. The approval-list question is in plain words, as is the NCCN box.
  - `format.ts` `criterionVerdict`.
- **Older tests updated to the new wording, with no assertion removed:**
  - `CasePage.test.tsx`: two tests now open "Show proof" first.
  - `e2e/smoke.spec.ts`: the AC2 test now opens "Show proof" first.
- `playwright.config.ts`: added `--bypass-lock`, because Vite 8 refused a second dev server beside Maitri's on 5173. UI fixtures re-recorded.
**Claude proposed, Maitri changed/rejected:** during the build, Claude added exclusion verdict words ("Rules this out" / "Doesn't apply") to AC2. Before this, an applying exclusion showed a green "Met". Claude also reworded two UHC preferred-product names after seeing the screen. Both are flagged in REVIEW_QUEUE 2q.
**Subagent findings:**
- `reviewer`: no blockers. All fixed:
  - (1) the reason a citation failed was folded away; it now shows next to the badge
  - (2) the exclusion words had no tests; 3 tests added
  - (3) 12 plain names left out parts of their rule (contraindication, "testing not possible", "up to 24 months", toxicity, POLE/POLD1, the step-therapy meaning); reworded
  - (4) a "can't count as met" warning showed on exclusions that don't apply; it now shows only when the status isn't not_met, with a test
  - nits: aria-controls only when open, a focus ring, index keys, the product badge restored
- Not changed: "Hide proof" leaves out the summary, because repeating "p. N" duplicated the page number once open.
- The 4 tests added after review were written by main-session Claude, not `test-author`. Each fails with the fix reverted and passes with it.
- `tech-lead`: CHANGES REQUIRED, 2 items, both fixed: (1) the PR description lacked the "Problems I hit" and "Where to focus your review" sections; (2) the UI fixtures still had 5 pre-review names (re-recorded). Advisories taken: a `CriteriaLabelsDep` in `api/deps.py`; AC4's build-time changes recorded in `docs/03-tasks.md`; one line each in 02-design and 05-production-readiness; no "Show proof" toggle when there's no evidence at all. Left for Maitri: whether a preferred drug's "If not preferred: …" rule should read "Doesn't apply" instead of "Meets the rule".
**Verification:** backend 1103 passed; ruff and mypy clean; frontend 104 passed; lint and typecheck clean; `npm run e2e` 8/8.
**Production note:** the plain names are display text kept outside the reviewed criteria. In production they'd be reviewed with the criteria, and possibly per payer. No PHI or logging changes.

### 2026-11-30 23:40 UTC — 04-testing — Task 22: Order & chart tab
**Maitri asked/decided:** "merged, start task 22" (after merging PR #38). The scope ("I need to be able to see the exact EHR order that is simulated, patient chart") and the "readable + raw toggle" option were hers. Task 22 was written up in PR #38.
**Claude did:**
- **Red:** `test-author` wrote `backend/tests/integration/test_order_chart_api.py` (9 tests) and `frontend/src/features/case/OrderChartTab.test.tsx` (21 tests). All 30 failed for the missing routes and tab: 404 from the API, no "Order & chart" tab in the UI. The existing 1,103 backend and 104 frontend tests passed. Staged before any code was written.
- **Green, backend:**
  - `GET /cases/{id}/order`: `case_store.load_order` returns the stored event, adding each drug's product name from `drug_codes`.
  - `GET /cases/{id}/chart`: reads through the chart port (`ChartDep` in `api/deps.py`), returns 404 "patient chart not found" from `PatientNotFound`, and logs `chart_viewed` with the case ID only.
- **Green, frontend:** `OrderChartTab.tsx`, plus `useOrder`/`useChart` and the types. The tab is wired into `CaseTabs.tsx`.
- **Docs:** 02-design API table; 05-production-readiness, on access control for chart reads; README.
- Build choices on test-author's open questions: age is counted to today; product names come from the DB registry; one `chart_viewed` log line. These are listed in REVIEW_QUEUE 2r.
- Main-session Claude first ran prettier at default settings, which reformatted 4 untouched files. Those files were restored, and only the intended edits reapplied.
**Claude proposed, Maitri changed/rejected:** none yet.
**Subagent findings:**
- `reviewer`: no blockers. Fixed:
  - (1) the date-only display never worked: the regex lost its backslashes when Claude inserted it through a script. A test with a timestamped onset and note date was added.
  - (2) the raw order JSON shows registry product names that weren't in the received event. Its title now says so; the API shape the tests define is unchanged.
  - nits: aria-controls and role=status, the replaced case shown for a regimen change, a comment on the deliberate spaces.
- The 2 tests added after review were written by main-session Claude. Each fails on the pre-fix code and passes now.
- `tech-lead`: APPROVE. Advisories taken: a `chart_not_found` warning log (case ID only); `patient_of` moved next to `load_order` and documented; the `str()` helper renamed `textAt`; "None in the chart" for zero other records; "seeded demo case" in the PR text.
**Verification:** backend 1112 passed; ruff and mypy clean; frontend 127 passed; lint and typecheck clean; `npm run e2e` 8/8. Checked live against the dev API: both endpoints return 200 for a real case, and the tab renders it (screenshots in `docs/screenshots/task-22/`).
**Production note:** the chart comes through the chart port (production: FHIR). In production, chart reads need RBAC and an access audit; the prototype leaves reads open, as everywhere else.

### 2026-11-30 23:20 UTC — 04-testing — Task 23: case header shows only what blocks the case
**Maitri asked/decided:** she asked what "part of the regimen request; decided with the target drug", shown 3 times at the top of a case, was. Claude explained that every drug's note was copied into the case's reasons without its drug name, and proposed two options. She chose "only case-level reasons in the header" ("yes, go with the first option"). Claude then found that some drug notes are the only explanation for a human-review case, and that an existing test checks for one. She chose "blockers only" from the two options offered.
**Claude did:**
- Wrote Task 23 into `docs/03-tasks.md` (ACs and test cases).
- **Red:** `test-author` wrote `backend/tests/workflow/test_case_reasons.py` (17 tests). 9 failed for the expected reason: drug notes were still copied, unlabelled, into `reasons`. 8 passed as regression guards (AC1 halt reasons, AC4 audit text, no-PA case). Staged before any code was written.
- **Green:** `backend/app/workflow/graph.py`. A new `_blocker_notes` keeps only the notes of drugs whose outcome is `NEEDS_HUMAN_REVIEW`, labelled `"<product>: <note>"`. The end transition's reason still joins every note (`audit_reasons`), so the audit trail is unchanged.
- `frontend/src/test/fixtures/case-after-drift.json`: `reasons` is now `[]`, matching the new API output for that regimen case.
**Claude proposed, Maitri changed/rejected:** Claude first proposed removing all drug notes from the header. Maitri approved that, then chose "blockers only" once Claude raised the problem.
**Subagent findings:**
- `test-author`: the "meets criteria but has a conflict note" edge case can't happen in the real workflow, because a conflict always routes to human review. It is tested by replacing `evaluate_target_drug` in the test. It also raised two questions for Maitri: a parse failure leaves no note, and a "not met" case now has an empty header. Both are in REVIEW_QUEUE 2s.
- `reviewer`: no blockers. (1) This journal entry was missing; now added. (2) "Blocker" covers human review only, so notes on not-met or needs-docs drugs leave the header; that is for Maitri, in REVIEW_QUEUE 2s. (3) The replaced-function test depends on `evaluate_target_drug`'s argument order; accepted. (4) Older stored cases keep their old reasons; noted in the PR.
- `tech-lead`: CHANGES REQUIRED, 1 item, fixed: the PR description lacked the "Problems I hit" and "Where to focus your review" sections; replaced with its corrected text. Advisory taken: a one-line comment in `run_case` on why the header and audit reasons differ. Advisory accepted as is: the replaced-function test depends on argument order.
**Verification:** backend 1129 passed (1112 before + 17 new); ruff, ruff format and mypy clean; frontend 127 passed; lint and typecheck clean.
**Production note:** no change to what's mocked. Cases stored before this change keep their old reasons until rerun.

### 2026-11-30 23:45 UTC — 04-testing — Task 23 follow-up: clean old cases, note a parse failure (AC5, AC6)
**Maitri asked/decided:** on the three PR #40 questions: "1 ok as is, 2 remove the old lines from old cases as well, 3 yes add the note".
**Claude did:**
- Added AC5 and AC6 to Task 23 in `docs/03-tasks.md`, with their test cases.
- **Red:** `test-author` appended 12 AC6 workflow tests to `backend/tests/workflow/test_case_reasons.py` and wrote `backend/tests/integration/test_migration_case_reasons.py` (13 tests). 20 failed for the expected reasons: no note yet (7), and "Can't locate revision identified by '0006'" (13). The other 5 AC6 tests passed as guards, e.g. no note on success or after a refused prompt. Full suite: 20 failed, 1134 passed. Staged before any code was written.
- `test-author` found that revision 0005 was already taken (`0005_actions.py`), so the migration is **0006**. The task text was corrected.
- **AC6:** `backend/app/workflow/evaluate.py`. `_no_answer_note` adds "the model's answer couldn't be read, even after a retry; its criteria are marked unknown" (parse failure) or "the model couldn't be reached; …" (provider error or unavailable). It is added only when no usable answer was kept and the drug has no refused-prompt note.
- **AC5:** `backend/migrations/versions/0006_case_reasons.py`, one SQL `UPDATE` on `cases.reasons`. The first version was a Python loop, which broke the existing offline `alembic upgrade --sql` test (`tests/test_db.py`), because it needs a live database. It was rewritten as a single statement; the test is unchanged.
- I didn't run the migration on Maitri's local database from this branch, so it stays in step with `main` until she merges.
**Claude proposed, Maitri changed/rejected:** not yet decided by Maitri: with the cascade on, the note appears only when the fast pass fails and the careful re-checks leave criteria unanswered, and its wording follows how the fast pass failed (REVIEW_QUEUE 2t).
**Subagent findings:**
- `test-author`: (1) the revision clash, fixed; (2) for the cascade, the note follows how the fast pass failed (Claude's reading, which the tests fix); (3) a stored note missing from the old reasons can't occur, so it isn't tested.
- `reviewer`: no blockers.
  - (1) The journal entry was missing; now added.
  - (2) A stale test comment about "0005"; reworded, with no assertion changed.
  - (3) Any failure kind other than a parse failure said "couldn't be reached". Provider kinds now match explicitly, and anything else gets "the model gave no usable answer (<kind>)". One test was added by main-session Claude; it would fail on the earlier code.
  - Not changed: (4) after a partial careful repair, "its criteria are marked unknown" overstates slightly; that wording is the AC6 text. (5) No `jsonb_typeof` guard in the migration; a non-array value would abort the upgrade inside its transaction, which fails safe.
- `tech-lead`: CHANGES REQUIRED, 2 items, both fixed in the PR description: (1) "Where to focus" now says why for each file (0006 rewrites stored text and its downgrade does nothing); (2) the cascade rule is labelled as Claude's reading, not Maitri's decision, and added to REVIEW_QUEUE 2t. Advisory taken: a comment explaining the migration's sort keys. Advisory not taken: typing `_no_answer_note`'s argument as `FailureKind` instead of keeping the reviewer's fallback.
**Verification:** backend 1155 passed (including the 13 migration tests against the test database); ruff, ruff format and mypy clean. Frontend unchanged (127 passed earlier this task).
**Production note:** a data migration on stored case text. In production it would run once at deploy, inside its transaction. Downgrade is a no-op, because the original text is kept in each case's audit transitions.

### 2026-11-30 23:52 UTC — 04-testing — Task 23 merged; cascade note kept
**Maitri asked/decided:** "merged, keep the cascade note as is". PR #40 is merged into `main`, and REVIEW_QUEUE 2t is resolved as Claude built it.
**Claude did:** updated `main` and ran `uv run alembic upgrade head` on Maitri's local database (0005 → 0006). Afterwards, 0 of the 7 stored cases hold "decided with the target drug". Moved 2t to Resolved in `docs/REVIEW_QUEUE.md`.
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** `alembic current` shows 0006 (head). A count query on `cases.reasons` found 0 cases with the repeated line.
**Production note:** none.

### 2026-12-01 00:56 UTC — 04-testing — Task 24: no developer references outside the developer tabs
**Maitri asked/decided:** she asked what `DocumentReference/… · content[0].attachment.data` and `aetna-precert-list` meant on the case screen, then: "make it show the friendlier label… include the policy title too… review all developer references like id's… the only developer related stuff I want in is the order and patient chart and logs tabs". Her choices on Claude's three questions: Audit trail plain with raw details folded; a case named by drugs and plan with a short reference; the patient shown by their synthetic name.
**Claude did:**
- Swept every screen for developer text and wrote Task 24 into `docs/03-tasks.md` (ACs 1–11 and test cases).
- **Red:** `test-author` wrote 5 new test files plus 2 helpers (`frontend/src/test/visible-text.ts`, `frontend/src/test/charts.ts`), and 2 backend files (`test_plain_notes.py`, `test_friendly_labels_api.py`). It added `plan_name` / `document_title` to the UI fixtures and updated existing tests that asserted the old wording. Red run: backend 27 failed / 1149 passed; frontend 101 failed / 124 passed, plus 1 file failing to import. Every failure was a missing module, function, field or text. Staged before any code was written.
- **Green, backend:** `plan_name` on queue, case, coverage and scenarios (`case_store.py`, `simulation.py`); `document_title` on PA and policy citations (`api/cases.py`). An ID stored as a title is treated as no title. Plain drug notes for every criteria-file error, with the raw error in a `criteria_unusable` log line (`evaluate.py`). A plain "chart couldn't be found" reason (`graph.py`). `INVENTED_NOTE` is now a shared constant, so the eval's invented-criterion count no longer depends on the note text (`evals/run.py`).
- **Green, frontend:**
  - new `lib/chart-labels.ts` (citation labels, patient name) and `lib/user-name.ts`
  - plain-word maps in `lib/format.ts`
  - the case page loads the chart for labels; the title is drugs · plan plus "Ref …"
  - plain blockers, Outbox, Audit trail (raw details under "Technical details") and progress notices
  - Queue, Coverage and Simulate dialog show plan names and links without IDs
- Screenshots in `docs/screenshots/task-24/`, from the running dev app (synthetic patients).
**Claude proposed, Maitri changed/rejected:** not yet decided by Maitri:
- Plain wording for three criteria errors the AC didn't list: incomplete review, no matching use, more than one matching use.
- "Why not verified" wording for results the model left unknown or that failed to parse.
- The plain "coverage couldn't be read" halt reason.

All three are in REVIEW_QUEUE 2u.
**Subagent findings:**
- `test-author`: three other criteria errors still leaked a policy ID (now covered, see above). Re-recording the UI fixtures would null the new fields, because the contract test doesn't seed plans or documents. A register gap stores the ID as the title (now nulled). It also listed developer text the ACs missed: user IDs, raw status reasons, case IDs in resend messages. All fixed.
- `reviewer`:
  - (1) **Must-fix, fixed:** the unsupported-coverage halt still put the patient ID in the header and audit reason. The reason is now plain, and the log line carries only the reason after the ID. A main-session test was added.
  - (2) **Fixed:** "Why not verified" told the coordinator a citation had failed when the model gave no answer. Now "the assistant couldn't decide this rule from the chart" or "…answer couldn't be read". 2 tests added.
  - (4) **Fixed:** the Coverage page could show a document ID as its title. `NULLIF` returns no title in that case, and the page shows "Insurer document". 1 test added.
  - **Not changed:** (3) the header repeats the product ("Keytruda: Keytruda's rules …"), because the AC fixes that wording; it's in 2u. (5) A user ID can show for a moment until `/users` loads; it isn't PHI.
  - It also confirmed: no PHI in the new log lines, and no test-author test weakened.
- Claude reverted its own extra rename of scenario IDs ("g14-uhc-mvasi" → "G14 uhc mvasi"). It wasn't in the ACs and broke an e2e selector.
**Verification:** backend 1178 passed; ruff, ruff format and mypy clean. Frontend 251 passed; lint and typecheck clean. `npm run e2e` 8/8. Frontend tests were run from PowerShell: under Git Bash, Vitest failed every suite in setup ("failed to find the current suite") even with the changes stashed, so it's an environment quirk, not the code.
**Production note:** no change to what's mocked. Old stored cases keep their old note text (no migration). The case page now also calls `GET /cases/{id}/chart`, which writes a `chart_viewed` log line (case ID only).

### 2026-12-01 01:20 UTC — 04-testing — Task 24: tech-lead gate fixes
**Maitri asked/decided:** nothing new (same request as the entry above).
**Claude did:** fixed the `tech-lead`'s required items before committing:
1. **"Why not verified":** plain reasons for 3 more backend notes: policy exception, rule text not in the policy, FDA label. `verificationReason` now comments which backend files its strings come from. 3 Vitest cases added. "careful re-check failed" still gives "the citation couldn't be checked", because a `test-author` test asserts that.
2. **PHI in logs:** `UnsupportedCoverage` now carries a `reason` attribute; adapters must keep it free of patient details. `MockChart` no longer puts the patient ID in it, and `graph.py` logs `reason=exc.reason`, so no exception text is parsed. The main-session test was renamed `test_review_…` and asserts on `reason`.
3. **PR description:** rewritten from the tech-lead's corrected version.

Advisories taken: (C) the "ID as title" rule is now one `NULLIF` in both queries; (D) `inWords` is exported and reused on the Coverage page; (E) the test was renamed. Advisories disclosed, not fixed: (A) halt reasons with plan IDs and (B) scenario IDs in the Simulate dialog, both in REVIEW_QUEUE 2u. Accepted: (F) a user ID can show briefly while `/users` loads.
**Claude proposed, Maitri changed/rejected:** the new wording is listed in REVIEW_QUEUE 2u for Maitri.
**Verification:** backend 1178 passed; ruff, ruff format and mypy clean. Frontend 254 passed; lint and typecheck clean. The e2e run earlier was 8/8; there's no e2e change since.
**Production note:** a real eligibility adapter must set a PHI-free `reason` on `UnsupportedCoverage`.

### 2026-12-01 01:57 UTC — 04-testing — Task 24 AC12–14: remaining IDs, no repeated drug name
**Maitri asked/decided:** on PR #42, "yes fix the remaining IDs and drop the repeated drug name", then "ok go ahead" on Claude's proposed wording.
**Claude did:**
- Added AC12–14 to Task 24 in `docs/03-tasks.md`: plain halt reasons, scenario names in the Simulate dialog, and drug notes that no longer name the drug.
- **Red:** `test-author` updated `test_plain_notes.py`, `test_case_reasons.py`, `format.test.ts`, `shell/PlainLabels.test.tsx`, and the e2e locator for the G14 patient option. Backend: 20 failed, 1169 passed. Frontend: 19 failed, 52 passed in the two files. Every failure was old wording or the missing `scenarioName`. Staged before any code was written.
- **Green:**
  - `graph.py`: the unsupported-plan and no-PA-list halts are now plain sentences. The payer and plan IDs go to the `unsupported_plan` / `no_pa_list` log lines.
  - `evaluate.py`: the notes drop the product name, including the fallback note.
  - `format.ts`: new `scenarioName`, used in `SimulateOrderDialog.tsx`.
- My first `scenarioName` lost its regex backslashes in a scripted edit, so 12 tests failed. Fixed by a direct edit.
**Claude proposed, Maitri changed/rejected:** the AC12–14 wording is Claude's proposal; Maitri said "ok go ahead". One addition is still open, the "checks" reason (REVIEW_QUEUE 2u).
**Subagent findings:**
- `test-author`: the fallback note "…'s rules couldn't be used" also dropped the product, for consistency. The no-PA-list log line now carries the payer too.
- `reviewer`: no blockers.
  - (1) **should-fix, fixed:** a PA list that exists but failed the registry sync (`PaListNotActive`) was told "no list yet", and its cause was logged nowhere. It now says "this plan's PA list hasn't passed its checks yet", and the log line carries the error type and detail. 1 main-session test was added.
  - (2) **Fixed:** this journal entry was missing.
  - (3) **Fixed:** the demo card buttons' screen-reader names still said "send order for demo-1"; they now use the scenario name. The e2e helper's locator was adapted to match (a name change only).
  - **Not changed:** (4) an unregistered plan still falls back to its ID, as AC5 says. (5) Dates here are UTC, as in the rest of the journal.
- `tech-lead`: APPROVE. Advisories taken: the PR wording about the reverted rename, a Simulate dialog screenshot (`04-simulate-dialog.png`), and a duplicate `noqa` removed in `graph.py`.
**Verification:** backend 1190 passed; ruff, ruff format and mypy clean. Frontend 273 passed; lint and typecheck clean. `npm run e2e` 8/8.
**Production note:** none beyond the earlier Task 24 entries.

### 2026-12-01 02:05 UTC — 04-testing — Task 24 merged
**Maitri asked/decided:** "merged the PR". PR #42 (Task 24, ACs 1–14) is merged into `main`. REVIEW_QUEUE 2u (Claude's extra wording) stays open for her.
**Claude did:** updated `main` (merge commit ee5d54d) and recorded the merge here.
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** `main` holds both Task 24 commits (de68bf0, 68af60d).
**Production note:** the background worker must be restarted to pick up the new note and halt wording; cases created before the merge keep their old text until rerun.

### 2026-12-01 02:39 UTC — 04-testing — Review-queue walkthrough: Maitri's decisions
**Maitri asked/decided:** "Ask me one by one everything that is left in review queue with selectable options". She answered 30 questions; every answer is in `docs/REVIEW_QUEUE.md` (Resolved, 2026-12-01). She also asked where the hand-off packet is and what it looks like. Claude explained that it is saved in `submissions` and shown on no screen; she chose to add a "Sent packet" view.
**Claude did:**
- Rewrote the top of `docs/REVIEW_QUEUE.md`: open items only (her `.env` check, the README fresh-clone test, the to-do list, phase 04). All answers went under Resolved.
- Added proposed Tasks 25–35 to the end of `docs/03-tasks.md`. None is approved to build yet.
- Updated `docs/02-design.md` to match the build, as she approved: no checkpointer (D3, §3, §11, §15), the actual graph nodes (§7), drift as a plain function, the README reset instead of `reset_demo.py`, seeds for demo 5 and G6, four endpoints added to §12, and the Task 1 helper packages.
- `docs/beginners-guide.md` now recommends `npm.cmd`. `docs/05-production-readiness.md` records the speed decision.
**Claude proposed, Maitri changed/rejected:** she went with Claude's recommended option on most questions. She differed on these:
- the activity log: "Leave separate"
- evals: "Keep NIM only"
- G10: "Decide PA for the known drugs"
- Tasks 18 and 20: "Neither for now"
- the small-fixes list: she left out shared eval reason codes
- the could-items: "None for now"
- the reviewer follow-ups: she picked 2 of 4

Claude's check of her `.env` was denied by the permission classifier; it's left to her (open item 1).
**Verification:** docs only; no code or tests changed.
**Production note:** the slow-case tail (over 2 minutes on free models) is a production item.

### 2026-12-01 02:51 UTC — 04-testing — README fresh-clone test
**Maitri asked/decided:** "`.env` is using the correct DATABASE_URL… do 2 and then start build task 25". On the blocker found, she chose "Fingerprint the page text".
**Claude did:**
- Cloned the repo into a scratch folder and followed the README with a separate database, `priorauth_readme`, created and dropped in the project's Postgres. Her running app and database weren't touched.
- Downloaded all 12 public sources from `data/sources.md`:
  - 9 hashes matched.
  - The image-only CPB 0890 PDF can't be fetched as a PDF, but the app doesn't use it.
  - The two Aetna HTML pages differ by 3 bytes on every download: Aetna's anti-bot script path is random.
- Continued with her local copies of those files:
  - `uv sync`, `alembic upgrade head` (schema and the `vector` extension), the registry sync, ingest (127 s), `seed_demo` and `npm install` all worked.
  - The API (port 8200), worker and UI (port 5290) started. Demo case 4 ran to `NO_PA_REQUIRED`.
- Updated `README.md`: current status and counts, the download known issue, the `npm.cmd` tip and the ingest time. Added proposed Task 36 to `docs/03-tasks.md` and updated `docs/REVIEW_QUEUE.md`.
**Claude proposed, Maitri changed/rejected:** Claude recommended fingerprinting the page text, and Maitri chose it.
**Verification:** each README setup command ran successfully on the fresh clone, and the demo case ran end to end. Not tested: installing Python, Docker or Node (already on the machine), and the `.env` copy, which a deny rule blocked.
**Production note:** production would pull policies from the payers' feeds, or a licensed content vendor, rather than scraped pages.

### 2026-12-01 03:02 UTC — 04-testing — Process change: parallel building and joint reviews
**Maitri asked/decided:** she asked whether Tasks 25–36 depend on each other and how to go faster with parallel agents. Claude mapped the tasks into file groups. She chose:
- "Pipeline + parallel builders"
- reviewer and tech-lead: "Run both together"
- the exact CLAUDE.md wording: "Approve both"
- scope: "All of 26–36"
**Claude did:** edited `CLAUDE.md` (Subagents; tech-lead task gate; Leave a trail) with the wording she approved, in its own branch and PR.
**Claude proposed, Maitri changed/rejected:** Claude recommended pipelining `test-author` only. Maitri chose parallel builders as well, accepting more merge conflicts in shared docs.
**Verification:** docs only.
**Production note:** none.

### 2026-12-01 03:21 UTC — 03-build (added during testing) — Task 25: Sent packet tab
**Maitri asked/decided:** build all of Tasks 25–36. For Task 25 she chose a new "Sent packet" tab that lists every packet, newest first.
**Claude did:**
- Backend: `GET /cases/{id}/packets` (`backend/app/api/cases.py`, `load_packets` in `backend/app/db/case_store.py`). It reads the stored `submissions` packets, newest first, and adds registry document titles as it reads them. Task 24's title helper is split so both routes share `_add_titles`.
- Frontend: `SentPacketTab.tsx` and a tab in `CaseTabs.tsx`, `usePackets` plus types, and raw packet JSON in `OrderChartTab.tsx`. The citation helpers (`documentTitle`, `SourceLine`, `ChartEvidence`) moved from `DrugSection.tsx` into a shared `features/case/citations.tsx`.
- `docs/02-design.md` §12 gets a row for the new route, and the README status is updated.
**Red run (test-author, tests written first):**
- Backend: `test_sent_packets_api.py` plus one `test_ui_contract.py` test: 16 failed.
- Frontend: `SentPacketTab.test.tsx`: 27 of 28 failed. The one that passed is most likely `test_ac5_no_raw_packet_block_without_packets`, which asserts something absent and so holds before the feature exists.
- All of them now pass, and none of their assertions changed.
**Reviews (reviewer and tech-lead ran together):**
- Both found the same bug: a drug with an undecided PA answer (`pa_required: null`) showed "PA not needed". **Fixed:** a three-way badge, with a new test `test_edge_a_drug_with_an_undecided_pa_answer_is_never_shown_as_pa_not_needed`.
- tech-lead: citation helpers duplicated from `DrugSection.tsx` (**fixed**, shared file); design doc missing the route (**fixed**); packet-title loop inlined in the route (**fixed**, `_with_packet_titles`); docstrings (**fixed**); plan-name comment (**added**); README counts (**fixed**); PR description order and claims (**rewritten**).
- reviewer: no journal entry yet (**this entry**). Plan name fell back to the internal plan ID (**fixed**, now "—"). Not changed:
  - Rule-name flicker while the case loads: harmless.
  - The FHIR reference in a hover tooltip: same as the existing case screen, and only visible text is swept.
  - Duplicate React keys: not possible with the current regimen config.
  - An exclusion rule that is no longer on the case is labelled with ordinary-rule words, because the stored packet has no rule kind. Fixing it would mean looking the kind up from the criteria files. Logged for Maitri in the PR.
**Verification:**
- Backend: 1207 passed. ruff, ruff format and mypy are clean.
- Frontend: 302 passed. eslint and tsc are clean.
- Playwright: 8/8, before and after the review fixes.
**Production note:** the packet goes to MockCoverMyMeds. In production, the tab would show what the real CoverMyMeds handoff accepted, plus its status.

### 2026-12-01 03:30 UTC — 03-build — Task 36: fingerprint policy web pages by their text
**Maitri asked/decided:** she chose "Fingerprint the page text" and then "All of 26–36". On 2026-11-30 she decided that HTML comments are ignored, so they don't count toward the fingerprint.
**Claude did:**
- **Red (test-author):** `tests/registry/test_fingerprint.py` and `tests/integration/test_fingerprint_sync.py` errored with `ModuleNotFoundError: app.registry.fingerprint`. In `tests/test_policy_fingerprint_docs.py`, 2 failed (no sources note; README still had the known issue) and 2 passed. The tests were staged and are unchanged.
- **Green:**
  - New `backend/app/registry/fingerprint.py`, `document_fingerprint(path, fmt)`. For HTML: decode as UTF-8 with replacement; remove `script`, `style` and `noscript` and HTML comments; `get_text(" ")`; collapse whitespace; SHA-256. Other formats use the whole-file SHA-256.
  - `registry/sync.py` (`_document_status`) and `ingest/ingest.py` both use it with the catalog document's format.
  - `data/sources.md`: re-recorded the 4 HTML rows (UHC injectable chemo, Aetna CPB 0890 and 0685, CMS initiatives), plus a note with the exact algorithm and the parser version (`beautifulsoup4==4.15.0`, Python 3.12.16).
  - `README.md`: removed the Aetna known issue; the image-only PDF note stays.
  - `tests/integration/test_registry_sync.py`: HTML fixtures are now registered by `document_fingerprint(path, "html")`. `tampered.html` now edits visible text (`<p>edited</p>`) instead of adding a comment, which no longer counts. The assertions are unchanged.
- **Reviewer** (no required findings; 3 suggested, all applied):
  - recorded structure-only edits as a known risk in `docs/05-production-readiness.md`
  - recorded the parser version in the note
  - flagged the design wording (see below)
- **Tech-lead** (CHANGES REQUIRED, then fixed):
  - added `tests/registry/test_fingerprint_rules.py`: comments are ignored, and the fingerprint drops only elements the chunk parser also drops
  - added a "why" comment on `_NON_TEXT`
  - fuller PR description
  - the proposed design wording goes to Maitri. `docs/02-design.md` §11 says "file hash"; Claude proposes "fingerprint (page text for HTML, whole file otherwise)". The approved doc is left untouched.
**Claude proposed, Maitri changed/rejected:** the single-space join with trimmed ends is Claude's proposal and still needs Maitri's review.
**Verification:**
- Backend: 1223 passed (solo run on `priorauth_t36_test`). `ruff check`, `ruff format --check` and `mypy app` are clean.
- AC4, by hand: the sync over the real `data/policies/` marked all 11 documents `current`, with criteria and PA lists active. Ingest (HashEmbedder, test database) stored chunks for all 11.
- AC5, by hand: fresh downloads of both Aetna pages differ from Maitri's copies byte for byte, but their fingerprints match the recorded ones (`da17c0df…` for 0890, `38834c73…` for 0685).
**Production note:** structure-only HTML edits (wrapping text in `<nav>`, changing heading levels) aren't detected. Production should fingerprint the parser's output and pull policies from payer feeds rather than scraped pages.

### 2026-12-01 03:54 UTC — 04-testing — Specs for Tasks 26–35
**Maitri asked/decided:** "First write all the tasks user stories so they can be picked up by test author agent 1 by 1." Her popup answers:
- Task 26: "Any rule about it"
- Task 27: "Note, no rules"
- Task 28: "PA answers only"
- Task 35: "Warn only" (Claude had recommended human review)
- PR #46: leave the exclusion label, fix it in Task 34
- PR #47: update the design doc wording (§11)
**Claude did:**
- Wrote full specs (user story, business context, scope, ACs, test cases with edge cases, done-when, dependencies) for Tasks 26–35 in `docs/03-tasks.md`, checked against the code. The short proposals now point to them. README status updated.
- Merged `main` into PR #46 and PR #47 to resolve journal conflicts after PR #45. This branch merges both, so its diff shrinks once they're merged.
**Claude proposed, Maitri changed/rejected:** Task 35: Claude recommended human review on a version change, and Maitri chose warn only. Claude's own choices are labelled as proposals in each spec. The main ones:
- Task 26: a plain drug note
- Task 28: a nullable `drug_id` and role `unsupported` for unsupported rows
- Task 29: a code rule rather than a prompt change
- Task 31: regimens in `config/payers.yaml`
- Task 35: the hyphen rule, and moving it after Task 33
**Verification:** `tech-lead` spec review returned CHANGES REQUIRED with 12 findings. Examples:
- new Unknown notes would count as rejected citations in the eval
- the unsupported-drug row values were undefined
- the hyphen rule contradicted itself
- `data/sources.md` would trigger false version warnings
- two quotes were attributed to Maitri that were Claude's words

All 12 are fixed. On re-check the tech-lead returned APPROVE, with 2 advisories, both applied: the sources.md remark goes in the table note, not the title cell; and Task 26 gets a `conflicting_results` log line.
**Production note:** none (docs only).

### 2026-12-01 04:36 UTC — 04-testing — Task 26: conflicting test results force Unknown
**Maitri asked/decided:** "Go" on the handoff plan (Task 26 in the main session, Task 30 by a builder in parallel). The spec's choices were already hers: "Force Unknown" for G08 and "Any rule about it".
**Claude did:**
- `test-author` wrote the red tests first and they were staged:
  - files: `tests/domain/test_conflict_override.py`, `tests/workflow/test_conflict_unknown.py`, `tests/evals/test_conflict_eval.py`, `tests/integration/test_conflict_unknown_db.py`, `frontend/src/lib/conflict-wording.test.ts`
  - it also made one existing assertion in `tests/workflow/test_case_reasons.py` stricter, from the old note wording to an exact match on the new note
  - red run: backend 18 failed + 1 collection error (`app.domain.conflict_override` missing), 1247 passed; Vitest 4 failed (the wording)
- Built:
  - `app/domain/conflict_override.py`: `force_unknown_on_conflicts`, a pure function
  - `Criterion.biomarkers` in `app/domain/criteria.py`
  - `_apply_conflicts` in `app/workflow/evaluate.py`: runs after verification and before confidence and routing; writes the plain drug note, a `conflict_check` audit step (the Observation references, plus each overridden rule's earlier status and note) and a `conflicting_results` WARNING log line (case, drug, biomarker)
  - the conflict note is added to `NOT_A_REJECTION` in `evals/run.py`
  - `verificationReason` wording and the `conflict_check` step label in `frontend/src/lib/format.ts`
**Claude proposed, Maitri changed/rejected:** Claude's proposals, not yet confirmed by Maitri: the separate `conflict_check` audit step, and the two-conflict note "conflicting EGFR and ALK results in the chart".
**Verification:**
- backend 1285 passed; frontend 308 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- G08 passes with `FakeLlm` answering "met" for the drivers rule
- `reviewer`: no blockers. Its suggestions applied: find the overridden rules by object identity, not by note text; record the earlier note; name the new file in the `format.ts` comment. Its broad-eval-prefix suggestion wasn't applied, because test_ac7 requires `NOT_A_REJECTION` to hold a prefix of the note.
- `tech-lead`: CHANGES REQUIRED, with 2 required findings, both fixed: (1) the audit list matched note text; (2) a false sentence in the PR text. Its 3 advisories were applied: `Criterion.biomarkers`, the step label, and `drug` in the log line. Re-check: APPROVE.
**Production note:** conflicts written only in free-text notes are still not detected (a known limitation). The careful re-check can still spend a model call on a rule the conflict then forces to Unknown; that order is what AC2 asks for. No live golden run yet: it comes after Task 35, as planned.

### 2026-12-01 04:44 UTC — 04-testing — Task 30: custom order, choose the insurer first (parallel builder)
**Maitri asked/decided:** "Go" on the handoff plan, with Task 30 built by a parallel builder in its own worktree (`feat/35-insurer-filter`). On the Cigna patient (G09, an unsupported insurer, missing from AC1's list) she chose **"Show as "Cigna""** in a popup. AC1 now carries a note crediting her.
**Claude did:**
- `test-author` wrote the red tests first in the worktree and they were staged: `frontend/src/features/shell/InsurerFilter.test.tsx`. Red run: 22 failed (no Insurer select; the help text).
- A general-purpose builder agent wrote the code in the worktree:
  - `SimulateOrderDialog.tsx`: an Insurer select, a patient list filtered to the chosen insurer, Randomise that respects the insurer, and the AC6 help text
  - `cigna: "Cigna"` added to the shared `payerName` map
  - the three Task 24 AC13 tests in `PlainLabels.test.tsx` and the e2e smoke step now choose an insurer first, with every assertion kept
- Main-session Claude, after review:
  - added `cigna` to the payer-ID sweep
  - an insurer or patient that is gone after a refetch now counts as not chosen
  - layout: Insurer and Patient share a row and Regimen gets its own, so the longest regimen name fits
  - screenshots in `docs/screenshots/task-30/`
**Claude proposed, Maitri changed/rejected:** Claude's proposals, not yet confirmed by Maitri: dropping "· <insurer>" from the patient label, and the two-row layout.
**Verification:**
- frontend 324 passed; eslint and tsc clean; e2e 8/8, rerun after the layout change
- `reviewer`: no code defects. It required recording the Cigna decision in the spec, which is done. Its suggestions applied: add `cigna` to the sweep; handle a stale insurer; mention in the PR that the Cigna name is shared.
- `tech-lead`: CHANGES REQUIRED, with 3 required findings, all in the PR text: no screenshot, the shared Cigna name not mentioned, and placeholders left in. All 3 fixed. Re-check: APPROVE. Its advisory (Send must depend on a patient still in the list) was applied.
**Production note:** no backend change. The regimens are still hard-coded until Task 31.

### 2026-12-01 05:18 UTC — 04-testing — Task 27: product rules only for the ordered product
**Maitri asked/decided:** "complete all pending tasks overnight" (she's away). The spec's choices are hers: "Only the ordered product's rule" and "Note, no rules". For merging she chose "Stack instead", because `gh pr merge` stays denied.
**Claude did:**
- `test-author` wrote the red tests first and they were staged:
  - tests: `tests/workflow/test_ordered_product_rules.py`, `tests/evals/test_ordered_product_golden.py`, `tests/integration/test_ordered_product_rules_api.py`, `frontend/src/features/case/PreferredProductNote.test.tsx`
  - golden expectations: G05 and G14 drop `PPC-*`; G07 drops `CPS-*`
  - red run: 30 tests (27 backend, 3 screen). 17 failed for the expected reason. 13 passed red because they guard unchanged behaviour (Avastin orders, products no rule mentions, and the screen, which already shows notes as they come). The rest of the backend suite stayed green (1295).
- Built:
  - `CriteriaSet.preferred_product_note` in `app/domain/criteria.py`, called from `evaluate_target_drug`, with a `preferred_product_note` log line
  - removed the "met by code" path (`_preferred_product_results`, `_code_citation`), `OrderedDrug.request_ref` and `_requests_by_code` in `graph.py`, and the eval's "decided by rule" exception
  - PRD §9 G14 wording updated (Claude's proposal)
- Seven existing tests asserted the old behaviour. Four were rewritten: G14 in `test_workflow.py`; the cascade AC4 test; the Aetna Mvasi citation test; and the end-transition reason in `test_case_reasons.py`, which now includes the note. Three were deleted, because they only tested the met-by-code path (its caution, a page mismatch, a missing page). Page checks stay covered in `tests/domain/test_citation_chunks.py`.
**Claude proposed, Maitri changed/rejected:** not yet seen by Maitri: the PRD G14 wording, and the rule placed in the domain (so Task 34 has one less thing to move).
**Verification:**
- backend 1309 passed, on a private test database; frontend 311 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- An earlier full run had 1 failure and 1 error. Cause: the reviewer was running tests on the same database at the same time. Both tests passed when rerun alone.
- `reviewer`: no code blockers. Applied: the rewritten Mvasi test again checks all 4 CPS rules. Logged for Task 34: the recorded fixture `case-after-drift.json` still shows met-by-code results.
- `tech-lead`: CHANGES REQUIRED, with 5 required findings: 4 about PR truthfulness and sections, 1 a stale docstring in `cascade.py`. All fixed. Advisories applied: an always-true assertion removed; the log line added. The header-note follow-up is in REVIEW_QUEUE. Re-check: APPROVE.
**Production note:** no change to the criteria files. A Mvasi order that fails would list the informational note as a review reason in the case header (REVIEW_QUEUE follow-up).

### 2026-12-01 06:10 UTC — 04-testing — Task 31: custom-order regimens from config (parallel builder)
**Maitri asked/decided:** "complete all pending tasks overnight". The spec's "Add the endpoint" choice is hers. The branch is stacked on Task 30 (#50), because she chose "Stack instead" for overnight merges.
**Claude did:**
- `test-author` wrote the red tests first in the worktree and they were staged:
  - files: `tests/registry/test_catalog_regimens.py`, `tests/integration/test_regimens_api.py`, `frontend/src/api/useRegimens.test.tsx`, `frontend/src/features/shell/RegimensFromConfig.test.tsx`, the `regimens.json` fixture, a default regimens mock in `render.tsx`, and awaitable handlers in `api-mock.ts`
  - red run: 40 tests; 39 failed, and 1 (the regimen order) passed as a guard
- A general-purpose builder agent wrote the code:
  - `regimens:` in `config/payers.yaml`
  - `Regimen` and `_check_regimens` in `app/registry/catalog.py`
  - the catalog loaded at API startup (`app.state.catalog`, `CatalogDep`)
  - `GET /simulation/regimens`
  - the `useRegimens` hook and the dialog changes, with the hard-coded list removed
  - design §12, and one added check in `test_ui_contract.py`
- Main-session Claude, after review: regimen names are stripped of spaces; the product-code set has a clear name; design §11 and §12 now mention regimens and the restart needed after editing them.
**Claude proposed, Maitri changed/rejected:** none yet (Maitri is away).
**Verification:**
- backend 1310 passed; frontend 345 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- `reviewer`: no required findings. Applied: name stripping, and the two design wording fixes. Not applied: with no regimens, Randomise no longer picks an insurer and patient. Send is impossible either way.
- `tech-lead`: APPROVE, no required findings. Applied: name the product-code set; drop "branch 37" from the PR; add `main.py` to "Where to focus". Not applied: reusing `product_for_code`, because it returns an optional and would need narrowing.
**Production note:** the API reads the catalog once at startup; the worker reads it per job.

### 2026-12-01 06:20 UTC — 04-testing — Task 28: decide PA for the known drugs when one code is unsupported
**Maitri asked/decided:** "complete all pending tasks overnight". The spec's choices are hers: "Decide PA for the known drugs" for G10, and "PA answers only".
**Claude did:**
- `test-author` wrote the red tests first and they were staged:
  - files: `tests/workflow/test_unsupported_drug_pa.py`, `tests/integration/test_unsupported_drug_db.py`, `tests/integration/test_migration_unsupported_drug.py`, `tests/evals/test_unsupported_drug_golden.py`, `tests/test_unsupported_drug_design_doc.py`, `frontend/src/features/case/UnsupportedDrug.test.tsx`
  - red run: 56 tests (45 backend, 11 Vitest). 36 failed for the expected reason (`split_regimen` still halted; no migration after 0006). 9 backend and all 11 Vitest tests passed red as guards. `tsc` was red too (`CaseDrug.drug_id` typed `string`). The rest of the backend suite stayed green (1318).
- Built:
  - `split_regimen` no longer halts; it de-duplicates unsupported codes and logs only well-formed ones
  - `pa_requirements` adds an unsupported row per code
  - new `pa_answers_only` node: outcomes come from the domain `drug_outcome(..., unsupported=True)`; no criteria check, no model call, no drafts
  - migration `0007_unsupported_drug_rows.py`: `case_drugs.drug_id` nullable; the downgrade deletes those rows
  - `DrugResult.drug_id` and the frontend `CaseDrug.drug_id` are nullable; `drafts.py` skips unsupported rows
  - the "No PA-list citation" line is hidden on unsupported rows
  - design §7: diagram, node table, text
  - screenshot `docs/screenshots/task-28/`
- Three older tests (`test_case_reasons.py` ac1, `test_plain_notes.py` ac11 and ac12) asserted the old halt reason. They now assert the exact new reason, which still names the code, as Task 24 AC12 asks.
- To take the screenshot, the dev database was upgraded to 0007 and the dev worker restarted (it was running old code).
**Claude proposed, Maitri changed/rejected:** not yet seen by Maitri: the downgrade deletes unsupported rows; the unsupported row's "No PA-list citation" line is hidden.
**Verification:**
- backend 1379 passed (private test DB); frontend 359 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- G10 passes with FakeLlm
- `reviewer`: no code blockers. Applied: log only well-formed codes plus a malformed count; explain the drafts guard; note in the migration docstring that a downgraded case's reasons still name the code; route outcomes through the domain rule.
- `tech-lead`: CHANGES REQUIRED, with 4 required findings: (1) the design diagram and table were stale; (2) the `OutboxDraft.drug_id` type disagreed with the database; (3) positional arguments for the unsupported row; (4) the PR omitted the downgrade proposal and the dev-database note. All fixed. Advisories applied: domain routing, module docstring, the hidden line. Re-check: APPROVE (two polish items applied: a comment on the unused confidence argument, a shorter PR text).
**Production note:** an unsupported code's row has `drug_id` null; Task 34 settles what `drug_id` means everywhere.

### 2026-12-01 07:00 UTC — 04-testing — Task 29: a missing attestation is "Information missing"
**Maitri asked/decided:** "complete all pending tasks overnight". The spec's choice is hers: "Information missing" for G03.
**Claude did:**
- `test-author` wrote the red tests first, in a worktree, ahead of Task 28's commit; they were moved onto Task 28 and staged:
  - G03 golden: `PPC-attestation` now expects `missing_evidence`
  - tests: `tests/domain/test_attestation.py`, `tests/workflow/test_attestation_missing.py`, `tests/evals/test_attestation_golden.py`, `tests/integration/test_attestation_missing_db.py`, `frontend/src/lib/attestation-wording.test.ts`, `frontend/src/features/case/AttestationMissing.test.tsx`
  - red run: 51 tests (45 backend, 6 Vitest). 37 failed for the expected reason (22 domain tests at collection, because the module was missing). 11 backend and 3 Vitest tests passed red as guards. The G03 edit also turned 2 existing Task 27 tests red.
- Built:
  - `app/domain/attestation.py` (`attestation_missing`, a pure function), called in `evaluate_target_drug` after verification and before conflicts, confidence and routing, with an `attestation_missing` log line for each change
  - the plain wording in `verificationReason`
  - three Task 27 assertions changed from `not_met` to `missing_evidence`, as AC5 requires
**Claude proposed, Maitri changed/rejected:** not yet seen by Maitri: the result keeps `verified` as it was. So the plain wording never shows on the real screen; this is in REVIEW_QUEUE as a question.
**Verification:**
- backend 1424 passed; frontend 365 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- G03 passes its updated expectation with FakeLlm
- `reviewer`: no blockers. Applied: the docstring now says the rule assumes no exclusion needs an attestation. Logged: the screen-wording gap, and the model's own "Why" text may still say "not met".
- `tech-lead`: CHANGES REQUIRED, with 2 required findings: (1) no log line when the rule rewrites a result; (2) the PR's test counts and its screen-wording claim were wrong. Both fixed. Advisory applied: a named helper `_rests_on_missing_attestation`. Re-check: APPROVE (a variable renamed afterwards, at its suggestion).
**Production note:** no prompt change, so no live golden run is needed for this task alone.

### 2026-12-01 07:30 UTC — 04-testing — Task 32: save the reason for every Unknown
**Maitri asked/decided:** "complete all pending tasks overnight". The spec's choice is hers: follow-up "(a) only".
**Claude did:**
- `test-author` wrote the red tests first and they were staged:
  - files: `tests/evals/test_unknown_reasons.py`, `tests/workflow/test_unknown_reasons.py`
  - red run: 32 tests. 19 failed for the expected reason (`DrugOutcome` had no `unknown_reasons`; the chunk path dropped the model's reasons). 13 passed red as guards on paths that already kept them.
- Built:
  - `DrugOutcome.unknown_reasons` (with a default, so older entries still load) in `evals/scoring.py`
  - filled in `_drug_outcome` in `evals/run.py`
  - `_verify_item` keeps the model's reasons on the "criterion text not found in the chunks" Unknown
**Claude proposed, Maitri changed/rejected:** none. A question is in REVIEW_QUEUE: should the careful re-check's Unknowns keep the first answer's reasons? That is outside the ACs.
**Verification:**
- backend 1456 passed; ruff and mypy clean. No frontend change.
- `reviewer`: no required findings. Its suggestion (the careful re-check path) is queued as a question; the nit (a task tag in a code comment) was applied.
- `tech-lead`: APPROVE, with 3 PR-text advisories, all applied: the case-screen side effect, how the "Done when" run was shown, and the reviews filled in.
**Production note:** no PHI is added to results files; the model's reasons are capped at 2000 characters by the schema.

### 2026-12-01 08:30 UTC — 04-testing — Task 33: small fixes (preferred drug named, timeout label, log lines)
**Maitri asked/decided:** "complete all pending tasks overnight". The fixes are her choices from REVIEW_QUEUE 2g, 2h, 2i and 2l.
**Claude did:**
- `test-author` wrote the red tests first, ahead in a worktree; they were moved onto Task 32 and staged:
  - files: `tests/workflow/test_small_fixes.py`, `tests/evals/test_model_unreachable_eval.py`, `tests/test_recorded_mode_log.py`, `tests/integration/test_refusal_and_drift_logs.py`, `frontend/src/lib/model-unreachable-wording.test.ts`
  - red run: 60 tests (56 backend, 4 Vitest). 43 failed for the expected reason (41 backend, 2 Vitest); 17 passed as guards. The tech-lead rebuilt the backend red run on the base branch and confirmed 41/15.
- Built:
  - AC1: `alternatives()` in `drafts.py` names the preferred products of "not met" product rules from the catalog; `DrugResult.preferred` is filled in `evaluate.py`
  - AC2: `_missing_note` gives "the model couldn't be reached" for provider errors; added to `NOT_A_REJECTION` and `verificationReason`
  - AC3: `ActionError.reason_code` on every refusal; `HandoffBlocked.reason_code` set in the domain; one `action_refused` warning in the API wrapper
  - AC4: `drift_reason_code` in `app/domain/drift.py` (using a new `DriftResult.new_drugs`) and a `drift_checked` line
  - AC5: `log_recorded_llm_mode` in `logging_setup.py`, called by the API and the worker
  - user docs (`beginners-guide.md`, `demo-script.md`) updated to the new wording
- Two Task 32 tests changed their expected provider-failure note to the new wording, as Task 32's AC3 said they would. One drift test was added after review.
**Claude proposed, Maitri changed/rejected:** not yet seen by Maitri: the reason-code names; `new_drug` wins when an order both adds a drug that needs PA and swaps a product; only "not met" product rules name a preferred product.
**Verification:**
- backend 1513 passed (private DB); frontend 369 passed; ruff, mypy, eslint and tsc clean; e2e 8/8
- the e2e recordings test confirms no recorded prompt changed
- `reviewer`: 1 required code finding, fixed: the drift log said `new_drug` for an added code that needs no PA; it is now based on the codes that need PA, with a test. Suggestions applied: the docs, the `HandoffBlocked` codes, the stale comments. The `drift_checked` gaps (retry, no active approval) are queued as a question.
- `tech-lead`: CHANGES REQUIRED, with 3 required findings: (1) wrong test counts in the PR; (2) stale test comments; (3) hand-off refusal codes guessed in the database layer. All fixed. Advisory applied: a typed failure-kind set. Re-check: APPROVE.
**Production note:** an unexpected exception inside `StructuredLlm` is also reported as a provider error, so it shows "the model couldn't be reached"; its `llm_unexpected_error` log line still tells it apart.

### 2026-12-01 08:15 UTC — 04-testing — Task 35: split words and policy version check (STOPPED: waiting on Maitri)
**Maitri asked/decided:** "complete all pending tasks overnight". The spec's choices are hers: both reviewer follow-ups, and "Warn only" for a version change.
**Claude did:**
- `test-author` wrote the red tests first and they were staged:
  - files: `tests/ingest/test_hyphen_rejoin.py`, `tests/registry/test_policy_versions.py`, `tests/workflow/test_policy_version_check.py`, `tests/integration/test_policy_version_coverage.py`, `tests/integration/test_reingest_split_words.py`, `frontend/src/features/coverage/CoverageVersion.test.tsx`
  - a helper change in `tests/workflow/conftest.py` (`register_row`), so existing tests don't hit a false warning; the reviewer confirmed it doesn't weaken `test_ac9_*`
  - red run: 71 tests (57 unit, 9 integration, 5 Vitest). 48 failed for the expected reason (39 unit, 7 integration, 2 Vitest); 23 passed as guards.
- Built:
  - PDF rejoin in `app/ingest/parsers.py` (`_join_split`, `_rejoin`; page edges trimmed; blank lines kept until the rejoin)
  - `HYPHEN_KEEP_PREFIXES` defined once in `app/config.py` (`Settings.ingest`), passed through ingest, sync and both scripts
  - `app/domain/policy_version.py`, and `_check_policy_version` in `evaluate.py` (note, `policy_version_check` audit step, `policy_version_changed` warning; `policy_version_missing` info)
  - migration 0008 (`criteria_sets.policy_version`), filled by the sync; `coverage_matrix` adds `reviewed_version` / `version_changed`; the coverage screen marker
  - `data/sources.md`: the remark moved to the note above the table; the recorded `coverage.json` fixture gained the two keys (other re-recorded fixtures were restored, to keep the change small)
- The dev database was upgraded to 0008, re-synced (all 11 documents current, all 6 criteria sets active) and re-ingested.
**Claude proposed, Maitri changed/rejected:** the AC1 hyphen rule was Claude's proposal, and it turned out to be wrong on real data (below).
**Verification:**
- backend 1579 passed (private DB); frontend 374 passed; ruff, mypy, eslint and tsc clean; e2e 8/8 after the final fixes
- **Live golden run, NIM, covering Tasks 33 and 35** (`evals/results/golden-nim-20261201-073934.json`): correct path 14/15, failing G06 (Needs human review although every criterion was right, 141 s); valid citations 15/15; no rejected citations 15/15; invented 0; correct Unknown 4/4; PA needed 45/45; criteria statuses 15/15; mean 73 s, max 142 s. A G06-only rerun (`golden-nim-20261201-074200.json`) passed, so it was model variance. 2 live runs this session.
- `reviewer`: **Required — the AC1 rule damages real text.** On the real PDFs, 9 of the 10 dropped hyphens were real: "ustekinumab-aauz" (×3), "ranibizumab-nuna", "hyaluronidase-ocsq", "eli-cel", "microprocessor-controlled", "life-threatening", and two NCCN/FDA URLs. Only "Neulas-ta" was right. Suggested applied: a blank line before a footer blocked a page-break join (fixed by trimming page edges); the coverage marker shows "now".
- `tech-lead`: CHANGES REQUIRED, with 2 required findings: (1) the prefix list in two places and two scripts ignoring the config; (2) the PR text. Both fixed, plus advisories (clearer names, typed helper, audit label). Re-check: the code passes; the PR description was fixed as asked. It agreed to commit and push with the PR marked "Don't merge yet".
- **Stopped** under the "When stuck" rule: changing AC1 and its tests is Maitri's decision. It is urgent item 1 in REVIEW_QUEUE, with options; Claude recommends "drop the hyphen only when the joined word appears unhyphenated elsewhere in the document".
**Production note:** until the rule is decided, the dev database's policy text contains the damaged words. Task 34 waits for this and for all PRs to merge.

### 2026-12-01 08:25 UTC — 04-testing — Correction: real times of tonight's task entries, and the session audit
**Maitri asked/decided:** nothing new (she is asleep). This entry corrects the record; past entries aren't rewritten.
**Claude did:**
- The `tech-lead` session audit found that the times in tonight's journal headings were Claude's estimates, not the real times; some are later than the commits that contain them. The real commit times (UTC) are:
  - Task 31 (`80ccafb`): 05:22, not 06:10
  - Task 28 (`be35f2f`): 06:01, not 06:20
  - Task 29 (`624d258`): 06:19, not 07:00
  - Task 32 (`493c952`): 06:25, not 07:30
  - Task 33 (`9b3b865`): 07:00, not 08:30
  - Task 35 (`4c18d2d`, on #57): 07:57, not 08:15

  From now on, headings use the real UTC time.
- Docs fixed on this branch (#56), as the audit required: the review queue (the final merge order; the urgent Task 35 item, so `main` shows it after #50–#56 merge; the dev database is at 0008 and how to downgrade), the README status, and the demo script for case 3 (attestation is "Information missing"; the note names Mvasi).
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** `tech-lead` session audit: CHANGES REQUIRED, with 6 required findings. 1–5 are fixed here. 6 (design-doc entries for Task 35) goes with the #57 rework, after Maitri decides the split-word rule. The audit re-ran the checks at the top branch: backend 1579, frontend 374, ruff, mypy, eslint and tsc clean. It found no secrets and no PHI in the new log lines; the stacking is linear. Its advisory items (duplicated lookups and strings, rules still in `app/workflow/`, a stale Task 34 AC1 item) are listed for Task 34 in REVIEW_QUEUE.
**Production note:** none.

### 2026-12-01 09:10 UTC — 04-testing — Task 35 resumed: the split-word rule Maitri chose
**Maitri asked/decided:** she was back briefly and asked what was needed to continue. In popups she chose:
- for the AC1 split-word rule, **"Drop only if word seen (Recommended)"**: a hyphen is dropped only when the joined word is written unhyphenated elsewhere in the same document
- for Task 34, **"Wait until merged"**: Task 34 waits until she has merged the stacked PRs

**Claude did:**
- AC1 in `docs/03-tasks.md` updated with her decision (attributed) and the detail (whole word, case-insensitive, a hyphen ends a word; Claude's proposal).
- `test-author` updated the tests first. Older fixtures only gained a line that writes the joined word elsewhere; every assertion is unchanged. It added new cases. Red run: 7 failed, all because the parser still dropped the hyphen (bevacizumab-awwb, life-threatening, ustekinumab-aauz, a split link, the split itself, "pretreatment", across a page break); 49 passed. The tests were staged.
- Built `_vocabulary` and the "seen" check in `_join_split` (`backend/app/ingest/parsers.py`). After review: letters-only match on the next line, and two guard tests (a word seen only in the running header doesn't count; a non-ASCII next line keeps the hyphen).
- The design doc gained Task 35's entries (the audit's finding 6) and the new rule.
- Dev database re-synced (all documents current, every criterion found) and re-ingested.
- Review queue: the urgent item moved to Resolved; merge-order and dev-database notes updated.
**Claude proposed, Maitri changed/rejected:** Claude's first AC1 rule was wrong on real data; Maitri chose the replacement rule.
**Verification:**
- backend 1593 passed (private DB); frontend 374; ruff, mypy, eslint and tsc clean; e2e 8/8
- on the real PDFs only "Neu-" + "lasta" → "Neulasta" drops its hyphen; every other join keeps it, all correctly (the reviewer checked each one)
- **Live golden run, NIM, after the rule change** (`evals/results/golden-nim-20261201-085157.json`): every metric passed: path 15/15, valid citations 15/15, no rejected citations 15/15, invented 0, correct Unknown 4/4, PA needed 45/45, criteria statuses 15/15; mean 71 s, max 147 s. That is the third full live run this session (plus one G06-only run).
- `reviewer`: no required findings. Its suggestions applied: the design clause, two guard tests, the letters-only match.
- `tech-lead`: code passes. Its 3 required findings were fixed: the PR text was corrected and trimmed; the golden result file and this journal entry are in the commit. Advisories applied: the edge-case wording and the "pre-treatment" clause in AC1.
**Production note:** #57 no longer needs to wait; merge it after #56. Task 34 starts after everything is merged.

### 2026-12-01 13:30 UTC — 04-testing — Overnight PRs merged; Task 34 scope settled
**Maitri asked/decided:**
- merged #50 → #57 (13:13–13:14 UTC), then: "PRs merged, start Task 34"
- popup: informational notes stay out of the case header, in Task 34: **"Yes, add to Task 34 (Recommended)"**
- popup: drift alerts: **"Empty drug_id + codes list (Recommended)"**: `drug_id` null on a drift alert, the added codes in a new `codes` field
**Claude did:**
- branch `feat/43-code-cleanup` from `main` (`ef604e4`)
- `docs/03-tasks.md`: Task 34's ACs rewritten with the session audit's follow-ups (three more rule moves, `workflow/factory.py` SQL, the helpers, the fixture re-record), the stale AC1 item dropped, Maitri's two choices, and who decided what
- `docs/REVIEW_QUEUE.md`: the merge item moved to Resolved; the Task 34 item now points at the ACs
**Claude proposed, Maitri changed/rejected:** Claude proposed which notes count as informational (only the preferred-product note) and the new `codes` field name; both are labelled as proposals in the ACs.
**Verification:** docs only.
**Production note:** none.

### 2026-12-01 14:29 UTC — 04-testing — Task 34: code-structure cleanup
**Maitri asked/decided:** "read the handoff and start task 34". In popups: informational notes out of the case header, and drift alerts with no `drug_id` plus a `codes` list (entry above). After the build: "only the preferred-product note is fine, open the PR".
**Claude did:**
- **AC1, rules to `app/domain/`:** `adjust_stand_in`, `missing_answer_note` (+ note constants) in `results.py`; `not_in_policy_chunks` in `citations.py`; `DrugScore`/`case_confidence` in `confidence.py`; `non_target_outcome`, `unsupported_order_outcome` (+ notes) in `routing.py`; `plan_drift` in `drift.py`; `alternatives` in new `care_team.py`. The workflow calls them.
- **AC2, SQL to `app/db/`:** new `approvals.py` (drift check, regimen-change lookup) and `registry_state.py` (approved criteria and PA lists); `api/simulation.py`, `workflow/drift_check.py`, `workflow/factory.py` no longer call `text(`.
- **AC3:** migration `0009_drug_id_meaning.py` (`outbox.drug_id` nullable, `outbox.codes`, drift alerts and seeded rows converted; downgrade restores). Seeds store the catalog ID; drift alerts store `drug_id` NULL and `codes`; `GET /cases/{id}/outbox` returns `codes`. Design doc §tables and Drift updated. AC3 wording corrected: a plan change lists every code of the new order (Claude's own wording was wrong).
- **AC4:** `CriteriaSet.kinds()`, display-only `read_criterion_kinds` in the criteria file adapter, `kind` added on read in `GET /cases/{id}/packets`; `SentPacketTab` falls back to the packet's `kind`.
- **AC5:** `Catalog.products_by_code()`; `evals/run.py` imports the note constants; `ActionReason`/`HandoffReason` `Literal`s.
- **AC6:** `DrugResult.info_notes` (not stored); `_blocker_notes` skips them. Only the preferred-product note counts (Claude's proposal, confirmed by Maitri).
- **AC7:** `case-after-drift.json` edited to match a fresh recording (Mvasi PPC results removed, preferred note added, score 0.95 → 0.85, values copied from the re-recorded file), because a full re-record also rewrote case IDs and blanked plan names. Also patched with only the intended changes: `case-drift.json` (catalog IDs), `outbox-drift.json`, `outbox-needs-docs.json` (`codes`), `packets-resubmitted.json` (`kind`).
- Existing test adapted (not weakened): `test_sent_packets_api.py` also strips and checks `kind`.
**Claude proposed, Maitri changed/rejected:** none changed. Claude's proposals: the `codes` field name, which notes are informational (confirmed), the module names.
**Verification:**
- **Red run (`test-author`):** 108 new tests (95 backend, 13 frontend); the UI caution tests re-pointed to a new G03 Avastin fixture `case-avastin.json`. Backend `pytest`: 34 failed, 1604 passed, 1 error (`test_moved_rules.py`, 50 tests: `ModuleNotFoundError: app.domain.care_team`); frontend: 5 failed, 382 passed. Every failure was for the expected reason (missing module/attribute/migration/field, unchanged behaviour); 19 tests (scanner self-tests, fallback edges) were green from the start. Tests staged.
- **Green:** backend 1688 passed (private DB), frontend 387, e2e 8/8; ruff, mypy, eslint, tsc clean.
- **FakeLlm golden run** (15 cases × 2 scripted replies, before vs after, scratch script): every outcome, status, confidence, result and note identical; the only difference is the intended AC6 header change for G05, G07 and G14.
- **`reviewer`:** no required code findings; required: this journal entry. Should-fix, fixed: one criteria-dir constant and a display-only reader; "re-recorded" wording. Nits fixed: import block noqa, `CaseRegimen` rename and `registry_state.py`, the chunk-note constant, the `drug_id` comment, docstring on read-time kinds. Kept: `kind?: string` on the packet type (a test sends an unknown value; case results use `string` too).
- **`tech-lead`:** CHANGES REQUIRED → R1 adapter read instead of `demo_allow_unreviewed=True` in a route, R2 real test counts, R3 fixture wording, R4 PR text: all fixed. Advisories A1, A2, A3 (rename/move), A4, A7 applied; A3 row dataclass, A5, A6 left.
**Production note:** none new. The packet `kind` reads the criteria file as it is now, which may differ from the one used when the packet was sent (display only).

### 2026-12-01 14:42 UTC — 04-testing — Task 34 merged; phase 04 approved
**Maitri asked/decided:**
- merged PR #58 (Task 34) at 14:41 UTC: "merged, run the migration and restart the app"
- "approved phase 4"
**Claude did:**
- `main` checked out; `uv run alembic upgrade head`: dev database 0008 → 0009
- stopped the old API, worker and UI (started from older code) and restarted all three from `main`; the API health check, the UI and the case list answered
- README: all phases done, phase 04 approved, current status and checks; review queue: Task 34 and phase 04 moved to Resolved
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** API `/health` 200, UI 200, worker started (`demo_allow_unreviewed_criteria: false`); alembic current = 0009 (head).
**Production note:** none.

### 2026-12-01 14:55 UTC — 04-testing (approved) — Docs brought up to date on `main`
**Maitri asked/decided:** "Read the handoff, and update the docs directly in the main so everything is up to date from a documentation perspective". The code freeze before the interview still holds: docs only.
**Claude did:**
- `docs/04-test-report.md`: a final section with the checks at Task 34 (backend 1688, frontend 387, e2e 8/8), the last live golden run (`golden-nim-20261201-085157.json`, every metric passed), the morning's three live runs, and which task closed each earlier gap; a pointer to it at the top
- `docs/05-production-readiness.md`: scope line; observability row (Task 33 log lines); Sent packet (Task 25); "warn only" policy-version check (Task 35); final speed numbers; the evaluator-notes risk (Task 34 note constants); four new simplifications from Tasks 26, 31, 33 and 34
- `docs/demo-script.md` and `docs/beginners-guide.md`: today's screen wording (plain verdicts, Show proof, Technical details, "Ref SEED-DEMO-5"), the new tabs (Order & chart, Sent packet), the progress panel and cascade timing, and the `app/db/` SQL modules
- `README.md`: phase table lists Tasks 21–36; link to the final test results
- `docs/03-tasks.md`: status row; Tasks 18 and 20 marked on hold; PR #35 noted as closed
**Claude proposed, Maitri changed/rejected:** none.
**Verification:** docs only; every new number was copied from the build journal or the results files. No code, test, config or prompt changed, and no live model call was made.
**Production note:** none.

### 2026-12-01 15:35 UTC — 04-testing (approved) — Architecture diagrams added to the repo
**Maitri asked/decided:** asked for a system architecture diagram (AI vs code, where LangGraph is used) and a user-journey diagram, then chose two sub-diagrams ("Give me 1 and 2": the citation check and the policy knowledge pipeline), asked for a legend on each diagram, and asked to add them to the repo "under a folder called architecture diagrams, 1 file per diagram" with a README link. She chose a branch + PR over committing on `main`.
**Claude did:**
- drew the four diagrams from the code on `main` (`workflow/graph.py`, `workflow/evaluate.py`, `domain/citations.py`, `adapters/rag/pg_retriever.py`, the worker and the API), first as a private claude.ai page for review
- exported them as standalone SVGs (own styles, arrow markers, background, light and dark colours) into `architecture-diagrams/`, named `01-`…`04-`; the folder name uses a hyphen instead of a space
- `README.md`: Repo guide lists the folder and each diagram
**Claude proposed, Maitri changed/rejected:** Claude proposed three sub-diagrams; Maitri chose two of them and asked for per-diagram legends.
**Verification:** each SVG parses as XML; diagrams 1 and 3 rendered in headless Chromium and checked by eye; `tests/test_docs_links.py` passes. Docs only: no code, test, config or prompt changed.
**Production note:** the diagrams show the prototype; diagram 4 notes that hybrid search (`PgPolicyRetriever.search`) is built but not on the case path. Design §6.2 still describes a runtime search for questions with no reviewed rule.
