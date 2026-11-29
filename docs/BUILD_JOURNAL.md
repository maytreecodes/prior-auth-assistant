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
