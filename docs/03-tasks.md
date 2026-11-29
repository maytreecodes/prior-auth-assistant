# 03 — Build tasks

| | |
|---|---|
| Phase | `03-build`, started 2026-11-29 |
| Source | [02-design.md §19](02-design.md#19-build-plan-outline-becomes-docs03-tasksmd-at-the-start-of-the-build) (approved) |
| Author | Claude. Maitri decides; anything here that goes beyond the approved design is marked **Proposal**. |

**How each task is run (TDD, CLAUDE.md):**
1. The test cases below are written first and run **red**. The failing run goes in the journal entry.
2. The smallest code that passes is written (**green**), then cleaned up (**refactor**).
3. The `reviewer` subagent reviews the diff. Findings and fixes go in the journal and the PR.
4. Commit, push `feat/NN-*`, open the PR on top of the previous one, and update [REVIEW_QUEUE.md](REVIEW_QUEUE.md).

**Edge cases every task covers where relevant:** empty or missing input · invalid input at boundaries · unsupported payer/drug/code · duplicate events · fail-safe paths (parse failure, failed citation check → Unknown / `NEEDS_HUMAN_REVIEW`).

**One PR per task.** Branch `feat/NN-<name>` starts from the previous task's branch.

---

## Task 1 — Project skeleton + CI (`feat/01-skeleton`)

uv project in `backend/`, FastAPI app, Docker Postgres + pgvector, Alembic, config loading, structured logging with `GET /logs`, a check script, GitHub Actions CI.

**Tests first**
- Config
  - loads `config/settings.yaml` and env vars into a typed `Settings`
  - `demo_allow_unreviewed_criteria` defaults to **false**; `"true"` / `"1"` turn it on; a garbage value is rejected
  - `auto_submit` defaults to false
  - a missing settings file → a clear error, not a crash with a stack of `None`s
  - an invalid threshold (e.g. `high` < `medium`, or > 1) is rejected
  - API keys are never included in `repr()` / log output of `Settings`
- Logging
  - each line is JSON with `case_id` (null when there is none), level, event, timestamp
  - a PHI-like field (`name`, `note_text`, `birth_date`) passed to the logger is dropped (redaction filter)
- `GET /logs`
  - filters by `case_id`, `level`, `since`
  - empty / missing log file → `[]`, not 500
  - an invalid `level` or `since` → 422
  - a malformed line in the file is skipped, not fatal
  - `expose_logs_api: false` → 404
- `GET /health` → 200 with the DB status; DB down → 200 with `db: "down"` (the app still starts)
- Alembic: `upgrade head` on an empty DB succeeds and creates the `vector` extension (integration test, Docker Postgres)

**Done when:** `scripts/check.ps1` (Windows) and `scripts/check.sh` (CI) run ruff, mypy, pytest (+ frontend checks once the frontend exists) and pass; CI is green on the PR.

---

## Task 2 — LLM adapter + provider smoke test + `FakeLlm` (`feat/02-llm-adapter`)

`LlmClient` port, `OpenAICompatibleLlm` (NIM → OpenRouter → Ollama), `FakeLlm`, structured output with schema validation, reasoning stripping, failover, rate limiter. A smoke-test script picks the model per provider.

**Tests first**
- Structured output
  - valid JSON matching the schema → parsed model
  - JSON wrapped in ```` ```json ```` fences → parsed
  - reasoning text before the JSON (`<think>…</think>` or a free-text preamble) → stripped, then parsed
  - invalid JSON → **one retry**, then a `ParseFailure` result (never an exception that crashes the workflow)
  - JSON that fails the schema (missing field, wrong enum) → same retry-then-fail-safe
  - empty reply → fail safe
- Failover
  - 429 / 5xx / timeout on NIM → OpenRouter is tried; the result records the provider and model actually used
  - 400 / 401 on NIM → **no** failover (a config error, not a capacity error); a clear error
  - all providers fail → a `ProviderUnavailable` result
  - a provider with no API key configured is skipped (Ollama needs none)
- Rate limiter: N+1 calls within a minute wait (tested with a fake clock)
- `FakeLlm` returns scripted replies by prompt ID and records calls
- Prompts load from `prompts/*.vN.md` with ID and version; a missing prompt file → clear error

**Live (not in CI):** `scripts/llm_smoke.py` checks JSON reliability and latency per provider and writes the result to the journal. Models are then set in `config/settings.yaml`.

---

## Task 3 — Coverage registry + policy ingestion + hybrid retrieval (`feat/03-registry-rag`)

Registry tables (§11), `config/payers.yaml`, `scripts/sync_registry.py`, `scripts/ingest_policies.py` (chunk by section, local embeddings, `tsvector`), `PgPolicyRetriever`. Also downloads the two planned sources (Aetna CPB 0890 HTML, DailyMed FDA labels) and records them in `data/sources.md`.

**Tests first**
- `payers.yaml` → registry rows; a drug code mapped to two different drugs → rejected; duplicate HCPCS within a drug → rejected
- `sync_registry`
  - refuses a document whose file hash doesn't match `data/sources.md`
  - refuses a criteria file with `reviewed_by: null` (unless the demo switch is on, in which case the set is loaded and flagged `unreviewed`)
  - running it twice gives the same rows (idempotent)
  - a missing local policy file → the document is marked `missing`, others still load
- Chunking
  - splits by section heading, keeps page numbers, stable IDs `doc_id#section#page#n` (same input → same IDs)
  - empty document → no chunks, a warning
  - a very long section is split with overlap, IDs still stable
- Retrieval (integration, Docker Postgres)
  - an exact code query ("J9271", "MSI-H") finds the chunk via keyword search even when the vector score is low
  - a paraphrased query finds the right section via vector search
  - `get_chunk(id)` returns verbatim text; an unknown ID → `None`
  - no match above the threshold → an empty list (used for "Not found in the policy", G7)

---

## Task 4 — Criteria extraction → Maitri reviews (`feat/04-criteria`)

The `policy-analyst` subagent extracts `data/criteria/*.yaml` (Aetna CPB 0890, Aetna CPB 0685, UHC oncology medication policy) with verbatim quotes. `reviewed_by` stays **null**. `FileCriteriaStore` loads them.

**Tests first**
- Schema: every criterion has `id`, `text`, `section`, `evidence_needed`; a missing field → file rejected
- Every criterion `text` is found **verbatim** (after whitespace/case normalisation) in the ingested policy chunks — an automated check that the analyst didn't paraphrase or invent
- `reviewed_by: null` → refused (`UnreviewedCriteria`); with the demo switch on → loaded and every result tagged `unreviewed_criteria`
- `reviewed_by` set but `reviewed_on` missing → refused
- Duplicate criterion IDs in one file → rejected
- `applies_when` matching: picks the right indication for NSCLC nonsquamous + pemetrexed/platinum; no matching indication → `NoMatchingIndication` (→ Unknown, not a guess)
- UHC diagnosis criterion has `defers_to: nccn` and an `fda_label_ref` that resolves to a committed FDA-label excerpt

**Needs Maitri:** check each criterion against its policy and set `reviewed_by` / `reviewed_on`. Claude never sets them.

---

## Task 5 — PA requirement lists + `pa_requirements` logic (`feat/05-pa-requirements`)

`data/pa-requirements/{aetna-commercial,uhc-commercial,medicare-traditional}.yaml` with citations to the public lists; `FilePaRequirements`; per-drug decision with UHC regimen bundling.

**Tests first**
- Aetna: J9271, J9277, J9035, Q5107, Q5118 → PA required (cited); J9045 carboplatin, J9305 pemetrexed, J9263 oxaliplatin, J9190 fluorouracil, J0640 leucovorin → "No PA needed (not on Aetna precert list, updated 12/01/2026)"
- Aetna branded backbone (G15, e.g. Pemfexy J9304) → PA required if the list names it; the test pins whatever the list actually says, with the quote
- UHC: every J9000–J9999 and Q-code → required; J0640 → required by name; J-code outside the range (e.g. J1100) → not required; **bundle = regimen** so all drugs share one request
- Traditional Medicare → no PA for every drug, cites the CMS initiatives page, **Medium** confidence (citation of absence)
- Unsupported payer / plan type → `Unsupported` (→ `NEEDS_HUMAN_REVIEW`, G9)
- Malformed code (`"J92"`, `""`, lower-case `"j9271"` normalised) handled at the boundary
- Range boundaries: J9000 and J9999 included, J8999 excluded

---

## Task 6 — Synthetic patients (`feat/06-patients`)

`scripts/build_patients.py`: select ~15 adults from the Synthea sample, apply overlays, write `data/patients/build/`. `MockChart`, `MockEligibility`. **Time box: 2 hours**, fallback hand-written FHIR JSON (noted in the journal).

**Tests first**
- Same inputs → byte-identical output (deterministic)
- Selection skips patients with another cancer, minors and deceased patients
- Overlay replaces `Coverage` (exactly one active Coverage afterwards) and adds `Condition`, `Observation`s, `MedicationRequest`s, `DocumentReference`s
- Every output bundle is valid FHIR R4 JSON (resource types and required fields); IDs are unique within a bundle
- An overlay referencing a missing base patient → clear error
- `MockChart.get(patient_id)` returns the bundle; unknown patient → `PatientNotFound`
- `MockEligibility` returns payer, plan type, plan-in-program flag from `Coverage`; no Coverage → `Unsupported`
- No real-looking PHI: names come from Synthea (synthetic), and a test asserts every bundle carries the Synthea synthetic marker / our `synthetic` tag

---

## Task 7 — Domain logic: citations, confidence, routing, state machine (`feat/07-domain`)

Plain typed functions in `app/domain/`.

**Tests first**
- Citation verifier (D10)
  - quote found in the cited chunk (after whitespace/case normalisation) → verified
  - quote not in the chunk, chunk ID unknown, FHIR resource ID unknown, field path wrong → **Unknown** with the reason
  - empty quote → fails
  - a "Met" with a policy citation but no chart citation → Unknown (FR-4)
- Confidence (§9): structured-only → High; free-text note / FDA stand-in / citation of absence → Medium; parse retry / conflicting evidence / model self-rated low → Low; the model's self-rating only ever lowers; numeric score in 0–1; thresholds from config
- Conflicting chart data (two EGFR results that disagree) → detected → Low → `NEEDS_HUMAN_REVIEW` (G8)
- Routing priority: `NEEDS_HUMAN_REVIEW` > `NOT_MET` > `NEEDS_DOCS` > `READY_FOR_REVIEW` > `NO_PA_REQUIRED`, over all combinations of drug outcomes; empty drug list → `NEEDS_HUMAN_REVIEW`
- Drug outcome rules: exclusion hit → NOT_MET; Missing evidence → NEEDS_DOCS; Unknown → NEEDS_HUMAN_REVIEW; FDA stand-in counts as met
- State machine: every allowed transition in §8 succeeds and is recorded; every other transition raises; `READY_FOR_REVIEW → SUBMITTED` blocked while a stand-in is unconfirmed **or** the case used unreviewed criteria (D14)
- Document-request recipient rule: outside-lab note → outside lab; referral note → referring provider; otherwise internal staff

---

## Task 8 — LangGraph workflow + worker + jobs/idempotency (`feat/08-workflow`)

Case tables, the graph in `app/workflow/` (nodes call `domain/`), the jobs table and worker loop.

**Tests first**
- Each node with `FakeLlm`: demo cases 1–4 reach the expected status (Ready / Needs docs / Not met / No PA required)
- `evaluate_criteria`: the output schema allows only criterion IDs from the reviewed list; an extra invented ID → dropped and logged (FR-5); parse failure twice → `NEEDS_HUMAN_REVIEW`
- Unsupported payer (G9) and unsupported drug (G10) → `NEEDS_HUMAN_REVIEW` without calling the LLM
- No drug needs PA → `NO_PA_REQUIRED` without calling the LLM
- Policy silent (G7) → "Not found in the policy", no invented criterion
- Idempotency (integration): the same `event_id` twice → one case, one job (G13); two workers racing → each job processed once (`SKIP LOCKED`)
- A job that throws → `attempts` incremented, case → `NEEDS_HUMAN_REVIEW` after max attempts, never stuck in `CHECKING`
- Every node writes an `agent_steps` row with provider, model, prompt ID/version (LLM nodes) and no raw PHI

---

## Task 9 — API endpoints + audit trail (`feat/09-api`)

Routers for §12.

**Tests first**
- `POST /events/ehr-order`: valid → 202 + case ID; duplicate `event_id` → 200 with the **same** case ID; missing fields / empty drug list → 422
- `GET /cases` / `GET /cases/{id}`; unknown ID → 404
- `GET /cases/{id}/audit` returns steps in order with provider/model/prompt version and human actions
- `X-Acting-User` required on every write; unknown user → 403
- `GET /simulation/scenarios` lists the 5 demo scenarios; `POST /simulation/ehr-order` with an unknown scenario → 422
- `GET /registry/coverage` returns the matrix with version, retrieved date, reviewed by/on
- Responses never include API keys or settings secrets

---

## Task 10 — Handoff, outbox, simulated decision, NCCN checkbox (`feat/10-actions`)

`MockCoverMyMeds`, `MockNotifier` → outbox, the action endpoints.

**Tests first**
- `approve-handoff`: from `READY_FOR_REVIEW` → `SUBMITTED` with a reference number; blocked (409) while any stand-in is unconfirmed; blocked (409) for unreviewed-criteria cases (D14); from any other state → 409; records the acting user
- `nccn-confirmations`: only on "Met (FDA-label stand-in)" results; twice → idempotent; records who and when
- `simulate-decision`: only from `SUBMITTED`; Approved writes an `approvals` row (codes, products, dates); Pended → resubmit allowed
- `outbox/{id}/send`: draft → sent with `sent_by`; already sent → 409; goes through the `Notifier` port only
- `docs-received` → back to `CHECKING` and re-runs
- The packet contains only verified facts (FR-8) — a criterion result that failed verification is never in it

---

## Task 11 — Drift graph + seeded approval (`feat/11-drift`)

`data/seeds/` approval for demo case 5; the deterministic drift graph.

**Tests first**
- UHC FOLFOX + Mvasi → FOLFIRI + Mvasi: irinotecan added → `DRIFT_DETECTED`, cites the UHC new-authorization quote, notifies the coordinator, opens a new case (demo case 5)
- Aetna J9271 → J9277 (G6): product code changed → drift, criteria still met, new case
- Same regimen re-sent → no drift
- Drug removed only (no additions, codes unchanged) → no drift (Proposal: removal doesn't need new authorization; flagged for Maitri in the PR)
- Regimen-change event for a patient with no `APPROVED` case → treated as a normal new order
- Seed loading is idempotent

---

## Task 12 — UI (`feat/12-ui`)

React + TS + Vite + Tailwind + shadcn/ui + TanStack Query: queue, case detail with Outbox / Audit trail / Logs tabs, actions, "Acting as", Simulate EHR order dialog (§13.1), Coverage page, demo-switch banner.

**Tests first (Vitest + Testing Library)**
- Queue renders status, insurer, drugs and confidence; empty queue → an empty state, not a blank page
- Case detail shows per-drug "PA needed?", citations with version and as-of date, the plan-in-program note (FR-12)
- Approve button disabled until every NCCN box is ticked; disabled for unreviewed-criteria cases
- Red "UNREVIEWED CRITERIA — DEMO ONLY" banner shows when the API reports the demo switch on, and never otherwise
- Every simulation control is labelled "Simulation"
- API error → an error message, not a crash; `CHECKING` cases poll until settled

---

## Task 13 — Golden set + eval runner (`feat/13-evals`)

`evals/golden/G1…G15.yaml` (expected outcomes written **before** prompt tuning), `evals/run.py`, results in `evals/results/`.

**Tests first**
- The runner, with `FakeLlm`, computes each PRD §9 metric correctly on a tiny fixture set (including a deliberately wrong case so a failure is counted)
- A golden case file missing an expected outcome → rejected
- Live: about 3 full runs this session, NIM first; scores recorded in the journal. The `evaluator` writes `docs/04-test-report.md` in phase 04, not now.

---

## Task 14 — Playwright end-to-end smoke test (`feat/14-e2e`)

The §15 demo path against recorded / `FakeLlm` mode: 4 core scenarios reach their status, citations and the plan-in-program note show, the NCCN box gates approval, handoff + simulated decision, drift.

---

## Task 15 — Docs (`feat/15-docs`)

README run steps, production-readiness update, a demo script.

---

## Task 16 — Could items (only if time allows, in order)

FR-20 `draft_clinical_summary` · FR-17 CMS Coverage API · FR-19 Aetna preferred biosimilar · FR-18 Cigna backup. Each gets its own test list and PR if started.
