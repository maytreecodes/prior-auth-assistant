# 03 — Build tasks

| | |
|---|---|
| Phase | `03-build`, started 2026-11-29 |
| Status (2026-12-01) | Every task is built and merged except Tasks 18 and 20, which are on hold (Maitri: "Neither for now"). Phase 04 approved 2026-12-01. |
| Source | [01-prd.md](01-prd.md) and [02-design.md](02-design.md) (both approved). The order follows [design §19](02-design.md#19-build-plan-outline-becomes-docs03-tasksmd-at-the-start-of-the-build). |
| Author | Claude. Maitri decides. Anything that goes beyond the approved PRD or design is marked **Proposal**. |
| Format | Rewritten 2026-11-29 after Maitri's PR #6 review: each task is a user story with acceptance criteria and a clear meaning of done. Written as the **pre-build specification**, using only the PRD and design, so it can later be compared with what was actually built. |

## How to read a task

Each task is written the way a tech lead and a business analyst would write it together:

| Part | What it says |
|---|---|
| **User story** | *As a ‹role›, I want ‹capability›, so that ‹benefit›.* Technical groundwork is written as an **enabler story** for the people who build and run the system. |
| **Business context** | Why it matters, with the PRD requirement (FR-n), design decision (Dn) and demo or golden case it serves |
| **Scope** | **In** is what this task delivers. **Out** is what it deliberately doesn't, and where that work lives instead. |
| **Acceptance criteria (AC)** | Numbered *Given / When / Then* statements, each checkable from outside the code |
| **Test cases** | Written and run **red** before any code, grouped under the AC they prove, edge cases included |
| **Done when** | What someone can see or do once the task is finished |
| **Depends on** | The earlier tasks it needs |

**Roles used in the stories** (PRD §3):
- **PA coordinator:** revenue-cycle staff and the primary user. Works the queue, reviews cases, approves hand-offs and sends document requests.
- **Care team:** the oncologist and nurse. In v1 they only receive notifications.
- **Clinical reviewer:** Maitri. Reviews the extracted policy criteria before the system may use them.
- **Compliance reviewer:** anyone who later asks "why did the system do that?" and needs the audit trail to answer it.
- **Delivery team:** the people who build, test and run the system. Used for enabler stories.

## Definition of Done (applies to every task)

A task is done only when **all** of these are true:
1. **Acceptance criteria proven.** Every AC is covered by at least one automated test that passes.
2. **Test-first evidence.** The tests were written first and seen failing for the expected reason, and that red run is recorded in the journal entry (CLAUDE.md TDD).
3. **Edge cases covered where relevant:**
   - empty or missing input
   - invalid input at boundaries
   - unsupported payer, drug or code
   - duplicate events
   - the fail-safe paths: parse failure, failed citation check → Unknown / `NEEDS_HUMAN_REVIEW`
4. **Checks green.** `scripts/check.ps1` / `scripts/check.sh` pass locally (lint, typecheck, unit and integration tests), and CI is green on the PR.
5. **Independent review.** The `reviewer` subagent reviewed the diff, and its findings are fixed or logged with a reason.
6. **Guardrails held:**
   - no real PHI anywhere
   - no secrets in code, logs or output
   - no real payer, EHR or email calls
   - the LLM is used only through the port, with `FakeLlm` in tests
7. **Trail left:**
   - a `docs/BUILD_JOURNAL.md` entry
   - `docs/REVIEW_QUEUE.md` updated
   - one commit with the Co-Authored-By trailer
   - the `feat/NN-*` branch pushed
   - the PR opened on top of the previous one, with a "Needs Maitri's attention" section
8. **Docs current.** README setup or run steps are updated if they changed, and config and prompts are versioned.

**Delivery:** one PR per task. Branch `feat/NN-<name>` starts from the previous task's branch (D13). Only Maitri merges.

---

## Task 1 — Project skeleton, configuration, logging and CI (`feat/01-skeleton`)

**User story:** As the **delivery team**, I want a running backend skeleton with typed configuration, safe structured logging, a database with migrations, and one check command that CI also runs, so that every later feature is built on a base that is safe by default and checked on every change.

**Business context:** CLAUDE.md production-minded design (config over code, secrets from env vars, no PHI in logs, observability). Design D1, D12, D13, D14 and §14. The demo switch must exist from day one so it can't be bolted on unsafely later.

**Scope**
- **In:**
  - uv project in `backend/` with a FastAPI app
  - Docker Postgres + pgvector, and Alembic
  - `config/settings.yaml` + env loading into typed `Settings`, including `DEMO_ALLOW_UNREVIEWED_CRITERIA` and `auto_submit`
  - structlog JSON logs with PHI redaction
  - `GET /health` and `GET /logs`
  - `scripts/check.ps1` / `check.sh`
  - GitHub Actions CI
- **Out:**
  - business tables (Tasks 3 and 8)
  - LLM (Task 2)
  - frontend (Task 12; the check script picks it up once it exists)

**Acceptance criteria**
1. **Typed settings.** *Given* `config/settings.yaml` and env vars, *when* the app starts, *then* settings load into a typed object. A missing file or an invalid value (a threshold outside 0–1, `high` below `medium`, a garbage boolean) stops startup with a clear message.
2. **Safe defaults.** *Given* no override, *when* settings load, *then* `demo_allow_unreviewed_criteria` and `auto_submit` are **false**. `"true"` / `"1"` turn the demo switch on.
3. **Secrets hidden.** *Given* API keys in env vars, *when* settings are printed or logged, *then* no key value appears.
4. **Log lines.** *Given* any log call, *when* it's written, *then* it is one JSON line with timestamp, level, event and `case_id` (null if none), and PHI-like fields (`name`, `note_text`, `birth_date`) are dropped.
5. **Logs endpoint.** *Given* the log file, *when* `GET /logs` is called with `case_id` / `level` / `since`, *then* matching lines come back. A missing or empty file gives `[]`, invalid filters give 422, malformed lines are skipped, and with `expose_logs_api: false` the endpoint is 404.
6. **Health.** *Given* the database is up or down, *when* `GET /health` is called, *then* it returns 200 with `db: "up"` or `"down"`. The app still starts with the database down.
7. **Migrations.** *Given* an empty database, *when* `alembic upgrade head` runs, *then* it succeeds and the `vector` extension exists.
8. **One check command, also in CI.** *Given* a PR, *when* CI runs, *then* it runs the same checks as the local script (ruff, mypy, pytest), with no API keys needed.

**Test cases**
- AC1–3, config:
  - loads YAML + env into `Settings`
  - demo switch default false; `"true"` / `"1"` on; garbage rejected
  - `auto_submit` default false
  - missing settings file → clear error
  - invalid thresholds rejected
  - keys absent from `repr()` and log output
- AC4, logging:
  - JSON line shape, with `case_id` null when absent
  - `name` / `note_text` / `birth_date` dropped
- AC5, `GET /logs`:
  - filters by `case_id`, `level`, `since`
  - empty or missing file → `[]`
  - bad `level` / `since` → 422
  - malformed line skipped
  - disabled → 404
- AC6: `/health` with the DB up → `up`; DB unreachable → 200 with `down`
- AC7: `upgrade head` on an empty DB creates `vector` (integration, Docker Postgres)
- AC8: CI workflow file runs the check script; a deliberately failing test makes it red (verified once by hand)

**Done when:** a new developer can clone the repo, run `docker compose up -d db`, the migrations and the check script, and see everything green. `/health` and `/logs` answer, and CI is green on the PR.

**Depends on:** Task 0 (guardrails, PR #5).

---

## Task 2 — LLM adapter, provider choice and `FakeLlm` (`feat/02-llm-adapter`)

**User story:** As the **delivery team**, I want one LLM adapter that talks to NIM, OpenRouter and Ollama, always returns schema-checked output or a safe failure, and has a scripted fake for tests, so that the agent never crashes or acts on malformed AI output, and tests stay free and repeatable.

**Business context:** PRD FR-7 (parse failure → retry once, then human review) and FR-13 (record model and prompt version). Design D6 and §10. The free providers have rate limits and leak reasoning text, so the adapter must absorb both.

**Scope**
- **In:**
  - the `LlmClient` port and `OpenAICompatibleLlm`
  - provider order NIM → OpenRouter → Ollama from config
  - failover on 429 / 5xx / timeout only
  - a rate limiter per provider
  - structured output with Pydantic validation, reasoning stripping, and one retry then fail-safe
  - versioned prompts loaded from `prompts/`
  - `FakeLlm`
  - a live smoke-test script that picks a model per provider
- **Out:**
  - the actual criterion-evaluation prompt (Task 8)
  - embeddings (Task 3)
  - any paid provider

**Acceptance criteria**
1. **Valid output parses.** *Given* a model reply, *when* it contains valid JSON for the requested schema (bare, inside code fences, or after reasoning text), *then* a validated object comes back.
2. **Fail safe on bad output.** *Given* an invalid or empty reply, or JSON that fails the schema, *when* the call is made, *then* it is retried **once**, and if it fails again a `ParseFailure` result comes back. No exception reaches the workflow.
3. **Failover on capacity errors only.** *Given* NIM returns 429, 5xx or times out, *when* a call is made, *then* OpenRouter is tried, then Ollama. The result records the provider and model actually used. A 400 or 401 is a config error: no failover, and a clear error.
4. **All providers down.** *Given* every provider fails, *when* a call is made, *then* `ProviderUnavailable` comes back. A provider with no key configured is skipped (Ollama needs none).
5. **Rate limits respected.** *Given* a per-provider limit, *when* more calls than the limit arrive within a minute, *then* the extra calls wait.
6. **Versioned prompts.** *Given* `prompts/<id>.v<N>.md`, *when* a prompt is loaded, *then* its ID and version are available to the audit trail. A missing prompt is a clear error.
7. **Scripted fake for tests.** *Given* a test, *when* it uses `FakeLlm`, *then* replies are scripted by prompt ID and calls are recorded. No network.
8. **Models chosen by evidence.** *Given* live keys, *when* `scripts/llm_smoke.py` runs, *then* it reports JSON reliability and latency per provider and model. The chosen models are written to `config/settings.yaml` and the journal.

**Test cases**
- AC1:
  - valid JSON → parsed
  - fenced JSON → parsed
  - `<think>…</think>` or a free-text preamble → stripped, then parsed
- AC2:
  - invalid JSON → one retry → `ParseFailure`
  - schema failure (missing field, wrong enum) → same
  - empty reply → fail safe
- AC3:
  - 429 / 5xx / timeout → next provider, with the provider and model recorded
  - 400 / 401 → no failover, clear error
- AC4:
  - all fail → `ProviderUnavailable`
  - keyless provider skipped
- AC5: N+1 calls within a minute wait (fake clock)
- AC6: prompt ID and version loaded; missing file → clear error
- AC7: `FakeLlm` scripted replies and call log
- AC8: live only, not in CI; results recorded in the journal

**Done when:** the smoke test has picked a working free model for each provider (recorded in config and the journal), and every piece of code that needs an LLM can be unit-tested with `FakeLlm` and gets either a valid object or a safe failure.

**Depends on:** Task 1.

---

## Task 3 — Coverage registry, policy ingestion and hybrid retrieval (`feat/03-registry-rag`)

**User story:** As a **PA coordinator**, I want the system to know which insurer plans and drugs it supports and which version of which public policy it uses for each, and to find the exact policy wording, so that every answer cites a specific, current, unaltered policy document.

**Business context:**
- PRD FR-3 and FR-4 (policy citations with section, page, version, as-of date); PRD §12 (public documents, with source and date).
- Design D4, D7, §6.1–6.2 and §11: the coverage registry, hash-checked documents and hybrid search. Exact codes like "J9271" and "MSI-H" must be found by keyword, not only by meaning.
- Golden case G7: the policy is silent → "Not found in the policy".

**Scope**
- **In:**
  - registry tables: payers, plans, drugs, drug codes, policy documents, coverage, criteria sets, PA rules
  - `config/payers.yaml`
  - `scripts/sync_registry.py` (hash check against `data/sources.md`; refuses unreviewed criteria unless the demo switch is on)
  - `scripts/ingest_policies.py`: chunk by section with page numbers and stable IDs, local embeddings, Postgres full-text index
  - `PgPolicyRetriever` with hybrid ranking
  - the two planned new sources (Aetna CPB 0890 HTML, DailyMed FDA labels) downloaded and registered
- **Out:**
  - extracting criteria (Task 4)
  - PA lists (Task 5)
  - a policy-change monitor (production)

**Acceptance criteria**
1. **Registry loads, mistakes rejected.** *Given* `config/payers.yaml`, *when* the registry is synced, *then* the payers, plans, drugs and codes appear as rows. A code mapped to two drugs, or a duplicate code within a drug, is rejected.
2. **Only matching documents used.** *Given* a policy file whose SHA-256 doesn't match `data/sources.md`, *when* sync runs, *then* that document is refused and the others still load. A missing local file is marked `missing`.
3. **Unreviewed criteria refused.** *Given* a criteria file with `reviewed_by: null`, *when* sync runs, *then* it is refused. With the demo switch on, it is loaded and flagged `unreviewed`.
4. **Sync is idempotent.** *Given* sync runs twice, *then* the rows are the same.
5. **Stable chunks.** *Given* a policy document, *when* it is ingested, *then* it is split by section heading with page numbers kept, and each chunk gets a stable ID `doc_id#section#page#n`. Very long sections are split with overlap, and an empty document gives no chunks plus a warning.
6. **Hybrid search.** *Given* a query with an exact code or term, *when* retrieval runs, *then* the chunk containing it is found by keyword, even when the vector score is low. A paraphrased query finds the right section by meaning.
7. **Verbatim text and empty answers.** *Given* a chunk ID, *when* it is fetched, *then* the verbatim text comes back; an unknown ID returns none. *Given* nothing matches above the threshold, *then* an empty list comes back. This is the basis for "Not found in the policy".

**Test cases**
- AC1: YAML → rows; duplicate or conflicting codes rejected
- AC2: hash mismatch refused; missing file → `missing`; others load
- AC3: unreviewed refused; demo switch → loaded and flagged
- AC4: second sync → identical rows
- AC5:
  - section split with page numbers; same input → same IDs
  - long section with overlap keeps stable IDs
  - empty document → warning, no chunks
- AC6 (integration):
  - "J9271" and "MSI-H" found by keyword
  - a paraphrase finds the right section
- AC7: `get_chunk` verbatim; unknown → `None`; below threshold → `[]`

**Done when:** after sync and ingest, the registry lists every supported payer × plan × drug with its policy document, version and retrieval date. A search for "J9271" or "MSI-H" returns the verbatim section from the right document.

**Depends on:** Task 1.

---

## Task 4 — Policy criteria extracted for clinical review (`feat/04-criteria`)

**User story:** As the **clinical reviewer** (Maitri), I want each payer policy's coverage criteria extracted into a structured file, quoting the policy word for word, and refused by the system until I sign it off, so that the agent only ever checks patients against criteria a person has verified, never against wording the AI invented or paraphrased.

**Business context:** PRD FR-5 (never invent criteria) and FR-4a (the UHC → NCCN gap is covered by an FDA-label stand-in). Design D4, D5, D14 and §6.3. Human review of criteria is the main safety control on the AI's policy knowledge.

**Scope**
- **In:**
  - the `policy-analyst` subagent extracts `data/criteria/*.yaml` for Aetna CPB 0890 (pembrolizumab), Aetna CPB 0685 (bevacizumab) and the UHC oncology medication policy (both drugs)
  - every criterion has ID, verbatim text, section, page and evidence needed
  - indications carry `applies_when`
  - the UHC diagnosis criterion carries `defers_to: nccn` and an `fda_label_ref` to a committed FDA-label excerpt
  - `FileCriteriaStore` loads them and picks the matching indication
  - **Added from Maitri's criteria review (2026-11-30, `docs/criteria-review.md`):**
    - Keytruda Qlex (J9277) is its own catalog drug, `pembrolizumab-qlex`, with its own criteria files: Aetna's cite the Qlex sections of CPB 0890; UHC's NCCN stand-in cites the Keytruda Qlex FDA label (packet 3.2 #2, option b)
    - the Aetna Commercial Clinical Program Summary is a new source, and Aetna's preferred-product rules are extracted from it into `product_criteria` (packet 3.1 #5 and 3.2 #4; this pulls FR-19 forward from Task 16)
    - three optional criterion fields: `document` (the criterion quotes a document other than the file's policy), `human_review_if` (a verbatim policy exception that sends the criterion to human review; packet 3.2 #3) and `caution` (a reviewer's note shown with the result; packet 3.3 #3)
- **Out:**
  - **Maitri's review itself**, which is her action, not part of this task's code
  - evaluating patients against the criteria (Task 8), including acting on `human_review_if` and `caution` and fetching a criterion's `document` (Tasks 7 and 8)

**Acceptance criteria**
1. **Schema enforced.** *Given* a criteria file, *when* it loads, *then* every criterion has `id`, `text`, `section` and `evidence_needed`. A missing field or a duplicate criterion ID rejects the file.
2. **Verbatim text.** *Given* a criterion's `text`, *when* it is checked against the ingested policy chunks (after whitespace and case normalisation), *then* it is found word for word. A paraphrase or invented criterion fails the check.
3. **Unreviewed refused.** *Given* `reviewed_by: null`, *when* the store loads, *then* the file is refused (`UnreviewedCriteria`). With the demo switch on, it loads and every result from it is tagged `unreviewed_criteria`. `reviewed_by` without `reviewed_on` is also refused.
4. **Right indication or none.** *Given* a patient's cancer, histology and regimen, *when* the store selects an indication, *then* the matching one is picked; for example, NSCLC non-squamous + pemetrexed/platinum → the combination indication. No match → `NoMatchingIndication`, which becomes Unknown, not a guess.
5. **NCCN stand-in wired.** *Given* the UHC diagnosis criterion, *then* it has `defers_to: nccn` and an `fda_label_ref` that resolves to a committed FDA-label excerpt.
6. **Ready for sign-off.** *Given* the extracted files, *when* the PR opens, *then* `reviewed_by` and `reviewed_on` are null, and the PR asks Maitri to review each criterion. Claude never sets them.
7. **One file per product family.** *Given* J9277, *when* the catalog resolves it, *then* the drug is `pembrolizumab-qlex`, not `pembrolizumab`. Aetna and UHC each have a `--pembrolizumab-qlex` criteria file listing only J9277, and the `--pembrolizumab` files no longer list J9277.
8. **Criterion cites its own document.** *Given* a criterion with `document`, *when* its quotes are verified, *then* they are checked against that document, not the file's policy. Without `document`, the file's `policy_id` is used. A `document` the catalog doesn't know refuses the file in the registry sync (`refused_quote_not_found`) and fails `scripts/check_criteria.py`.
9. **Human-review exception is a real quote.** *Given* `human_review_if`, *when* quotes are verified, *then* it must be verbatim in the criterion's document, like `text`. An empty value rejects the file.
10. **Caution note.** *Given* `caution`, *then* it is a non-empty string carried on the loaded criterion. It is not a policy quote and is not quote-checked.
11. **Aetna preferred products recorded.** *Given* the Aetna bevacizumab file, *then* its `product_criteria` cite the Program Summary (`document`) and name Mvasi (Q5107) and Alymsys (Q5126) as preferred for the non-preferred products the summary lists.

**Test cases**
- AC1: missing field → rejected; duplicate ID → rejected
- AC2: automated verbatim check over every criterion in every file. The policy source files are gitignored, so this check runs in the registry sync (which refuses a file whose quotes don't match) and in `scripts/check_criteria.py` on a machine that has the policies, not in CI (Maitri's decision, 2026-11-29, PR #9 review).
- AC3: null → refused; demo switch → tagged; `reviewed_on` missing → refused
- AC4: NSCLC non-squamous combination picked; no match → `NoMatchingIndication`
- AC5: UHC `fda_label_ref` resolves to a committed excerpt
- AC6: a test asserts committed files have `reviewed_by: null`. Maitri updates that test in her sign-off commit.
- AC7: J9277 → `pembrolizumab-qlex`; J9271 → `pembrolizumab`; each `--pembrolizumab-qlex` file lists only J9277; no `--pembrolizumab` file lists J9277; a coverage row exists for both payers
- AC8: `document` given → checked against it (quote only in that document passes, quote only in the policy fails); omitted → the policy; unknown document → refused in sync
- AC9: `human_review_if` verbatim → passes; paraphrased → `refused_quote_not_found`; empty string → schema rejects
- AC10: `caution` loads; empty string → schema rejects; a `caution` that isn't in the policy doesn't fail the quote check
- AC11: Aetna bevacizumab `product_criteria` cite `aetna-clinical-program-summary` and prefer Q5107 and Q5126

**Done when:** the criteria files for all six policy × drug pairs are committed, pass the verbatim check and are waiting for Maitri's sign-off. Until she signs, the system refuses them (or, with her demo switch on, uses them and flags every result).

**Depends on:** Task 3.

---

## Task 5 — "PA needed?" per drug from each plan's PA list (`feat/05-pa-requirements`)

**User story:** As a **PA coordinator**, I want the system to tell me, for each drug in an order, whether this patient's plan requires prior authorization, citing the insurer's own list, so that I don't spend time on drugs that need no PA and don't miss one that does.

**Business context:**
- PRD FR-2 and §5.3: PA requirements depend on the specific plan, not only the drug (CLAUDE.md domain rule).
- Aetna lists drugs by name. UHC requires PA for every injectable chemo drug, bundled as one regimen request. Traditional Medicare has no PA for these drugs.
- Golden cases G9 (unsupported payer) and G15 (branded backbone drug). Design §6.4.

**Scope**
- **In:**
  - `data/pa-requirements/{aetna-commercial,uhc-commercial,medicare-traditional}.yaml`, with a citation (document, section, quote) for every rule
  - `FilePaRequirements`
  - the per-drug decision with confidence
  - UHC regimen bundling
  - code normalisation at the boundary
- **Out:**
  - criteria checks (Task 8)
  - site-of-care rules (PRD §4, out of scope)
  - Medicare Advantage

**Acceptance criteria**
1. **Aetna.** *Given* an Aetna commercial order, *when* PA is decided, *then* the following hold, each with its quote:
   - pembrolizumab (J9271, J9277) and bevacizumab products (J9035, Q5107, Q5118) → **PA required**
   - carboplatin, pemetrexed, oxaliplatin, fluorouracil and leucovorin → **"No PA needed (not on Aetna precert list, updated 12/01/2026)"**
2. **Branded backbone.** *Given* an Aetna branded backbone drug (G15, e.g. Pemfexy J9304), *then* the decision matches what the list actually says, with the quote.
3. **UHC.** *Given* a UHC commercial order, *then*:
   - every J9000–J9999 code and every Q-code → required
   - J0640 → required by name
   - a J-code outside the range (e.g. J1100) → not required
   - all required drugs share **one regimen request**
4. **Traditional Medicare.** *Given* a traditional Medicare order, *then* every drug → no PA, citing the CMS PA initiatives page, with **Medium** confidence (a citation of absence).
5. **Unsupported plan.** *Given* an unsupported payer or plan type, *then* the result is `Unsupported`, which leads to Needs human review (G9).
6. **Bad codes handled.** *Given* a malformed code (`"J92"`, `""`) or a lower-case one (`"j9271"`), *then* it is rejected or normalised at the boundary. Range edges are exact: J9000 and J9999 are in, J8999 is out.

**Test cases**
- AC1: each Aetna code above, with its quote
- AC2: Pemfexy pinned to the list's actual wording
- AC3: range, J0640, out-of-range J-code, shared bundle
- AC4: all codes → no PA, Medium, CMS citation
- AC5: unsupported payer and plan type
- AC6: malformed, empty and lower-case codes; J8999 / J9000 / J9999

**Done when:** for each of the 5 demo orders, "PA needed?" per drug matches PRD §5–6, with a quote from the plan's own list for every answer.

**Depends on:** Task 3.

---

## Task 6 — Synthetic patients for every scenario (`feat/06-patients`)

**User story:** As the **delivery team**, I want a reproducible set of realistic synthetic patient charts, one per demo and golden case, so that we can demonstrate and test every path without ever touching real patient data.

**Business context:** PRD FR-16 (Synthea FHIR plus scripted overlays, time-boxed to 2 hours) and the CLAUDE.md data rule (synthetic only). Design D11 and §6.5. Also the mocked EHR and eligibility ports (PRD §10), including the plan-in-program flag (FR-12).

**Scope**
- **In:**
  - `scripts/build_patients.py`: selects about 15 adults from the Synthea 100-patient FHIR R4 sample, applies one overlay YAML per case and writes `data/patients/build/`
  - `MockChart` and `MockEligibility` behind their ports
- **Out:**
  - real EHR / FHIR integration (production)
  - running Synthea at demo time (patients are prepared ahead)

**Time box:** 2 hours. The fallback is hand-written FHIR JSON, noted in the journal.

**Acceptance criteria**
1. **Reproducible.** *Given* the same inputs, *when* the build runs, *then* the output is byte-identical.
2. **Clean selection.** *Given* the Synthea sample, *when* patients are selected, *then* minors, deceased patients and anyone with another cancer are skipped.
3. **Overlays applied.** *Given* an overlay, *when* it is applied, *then*:
   - `Coverage` is **replaced**, leaving exactly one active Coverage
   - the scenario's `Condition` (ICD-10 with stage), biomarker `Observation`s, treatment-plan `MedicationRequest`s and `DocumentReference` notes are added
   - an overlay for a missing base patient is a clear error
4. **Valid FHIR.** *Given* any output bundle, *then* it is valid FHIR R4 (resource types and required fields), with unique IDs, and carries a synthetic marker.
5. **Chart port.** *Given* a patient ID, *when* `MockChart` is asked, *then* the bundle comes back; an unknown patient → `PatientNotFound`.
6. **Eligibility port.** *Given* a patient, *when* `MockEligibility` is asked, *then* payer, plan type and the plan-in-program flag come from `Coverage`. No Coverage → `Unsupported`.
7. **Every scenario has a patient.** *Given* demo cases 1–5 and golden cases G6–G15, *then* each has a patient whose chart contains exactly the evidence the scenario needs. That includes what is deliberately missing (G2's outside-lab MSI result), conflicting (G8) or disqualifying (G11, G12).

**Test cases**
- AC1: build twice → identical bytes
- AC2: minors, deceased and other-cancer patients excluded
- AC3: one active Coverage; added resources present; missing base → error
- AC4: FHIR shape, unique IDs, synthetic marker on every bundle
- AC5: get by ID; unknown → `PatientNotFound`
- AC6: payer, plan, flag; no Coverage → `Unsupported`
- AC7: a scenario index maps each case to its patient; spot checks on G2, G8, G11, G12

**Done when:** `scripts/build_patients.py` produces one synthetic chart per demo and golden case, and the chart and eligibility ports serve them.

**Depends on:** Task 1.

---

## Task 7 — Decision rules: citations, confidence, routing, case states (`feat/07-domain`)

**User story:** As a **PA coordinator**, I want every "Met" to be backed by a policy quote and a chart quote that the system has checked word for word, every decision to carry a confidence with reasons, and every case to land in the right queue state, so that I can trust a "Ready for review" case and know exactly why any other case needs me.

**Business context:**
- PRD FR-4, FR-5, FR-6 and FR-7 (citations, confidence, routing to human review), FR-4a (stand-in counts as met but needs the NCCN box), and FR-10 (the right recipient for a document request).
- Design D10, D14, §8 and §9.
- Golden case G8 (conflicting chart data).
- These are plain functions with no AI, so they can be tested exhaustively.

**Scope**
- **In:**
  - the citation verifier
  - confidence rules and score
  - conflict detection
  - drug-outcome and case-routing rules
  - the case state machine with its guards
  - the document-request recipient rule
- **Out:**
  - running these inside the workflow (Task 8)
  - storing transitions (Task 8)

**Acceptance criteria**
1. **Strict citations.** *Given* a criterion result, *when* its citations are verified (D10), *then* it stays verified only if the policy quote is found in the cited chunks (AC8) and the chart quote is found at the cited FHIR resource and field (after whitespace and case normalisation). Otherwise it becomes **Unknown**, with the reason. An empty quote fails. A "Met" without a chart citation is Unknown (FR-4).
2. **Confidence by rule.** *Given* the results, *when* confidence is computed (§9), *then*:
   - structured evidence only → **High**
   - free-text notes, an FDA stand-in or a citation of absence → **Medium**
   - a parse retry, conflicting evidence or the model's own low rating → **Low**
   - the model's self-rating can only lower the level, never raise it
   - the score is 0–1, and the thresholds come from config
3. **Conflicts.** *Given* the chart has two results for the same marker that disagree, *then* it is detected as a conflict, leading to Low and Needs human review (G8).
4. **Drug outcome.** *Given* one drug's results, *then*:
   - any Not met or exclusion hit → `NOT_MET`
   - otherwise any Missing evidence → `NEEDS_DOCS`
   - otherwise any Unknown, Low confidence or parse failure → `NEEDS_HUMAN_REVIEW`
   - otherwise → `READY_FOR_REVIEW`
   - an FDA stand-in counts as met
5. **Case outcome.** *Given* several drugs, *then* the case takes the most cautious outcome: `NEEDS_HUMAN_REVIEW` > `NOT_MET` > `NEEDS_DOCS` > `READY_FOR_REVIEW` > `NO_PA_REQUIRED`. An empty drug list → `NEEDS_HUMAN_REVIEW`.
6. **State machine.** *Given* a case, *when* a transition is requested, *then* every transition in design §8 succeeds and any other is refused. `READY_FOR_REVIEW → SUBMITTED` is refused while any stand-in is unconfirmed, or if the case used unreviewed criteria (D14).
7. **Document-request recipient.** *Given* a missing-evidence result, *then*:
   - an outside-lab note → **outside lab**
   - a referral note → **referring provider**
   - otherwise → **internal staff**

**Added 2026-11-30 (Maitri's PR #12 review decision, option (i), and the Task 4 criterion fields):**

8. **A citation names its policy chunks.** *Given* a criterion's text and its document's chunks in order, *when* the citing chunks are chosen, *then* they are the shortest run of 1–3 consecutive chunks, all in one section, whose joined text (overlap between neighbours removed) contains the criterion text. If no such run exists, none are chosen. `PolicyCitation.chunk_id` becomes `chunk_ids`. *When* a policy citation is verified, *then* the quote must be found in the joined text of its cited chunks **and** in the reviewed criterion text. No chunk IDs, an ID not in the document, chunks that aren't consecutive or span two sections, or more than 3 chunks → **Unknown**, with the reason.
9. **Policy exception → human review.** *Given* a criterion with `human_review_if`, *when* the result reports that the chart shows the exception, *then* the result is **Unknown** (so the case goes to human review), with the exception quoted in the reason. This holds even for a verified Met. A criterion without `human_review_if` ignores the report.
10. **Caution travels with the result.** *Given* a criterion with `caution`, *then* the verified result carries it unchanged, whatever its status. It doesn't change the status or the confidence.

**Test cases**
- AC1:
  - quote found → verified
  - quote absent, unknown chunk, unknown resource or wrong path → Unknown with the reason
  - empty quote fails
  - Met without a chart citation → Unknown
- AC2: each level's triggers; the self-rating only lowers; score range; thresholds from config
- AC3: two disagreeing EGFR results → conflict → Low
- AC4: each rule, including the stand-in counting as met
- AC5: every combination of drug outcomes; empty list
- AC6: every allowed transition passes; every other raises; both hand-off guards
- AC7: the three recipient cases
- AC8:
  - text in one chunk → that chunk only; text across two or three neighbours (with overlap) → that run; the shortest run wins
  - text that needs 4 chunks, crosses a section boundary or isn't in the document → no chunks
  - empty document → no chunks
  - verify: quote in the cited chunks and the criterion text → verified; quote in the chunks but not the criterion text → Unknown; quote across the boundary of two cited chunks → verified; no IDs, unknown ID, gap between IDs, two sections, 4 IDs → Unknown
- AC9: verified Met + exception reported → Unknown with the quote; no report → unchanged; report on a criterion without `human_review_if` → unchanged
- AC10: caution carried on Met, Not met, Unknown; no caution → none; status and confidence unchanged

**Done when:** the rules that decide trust and routing exist as tested functions that cover every outcome in PRD §5 and design §8–9, ready for the workflow to call.

**Depends on:** Tasks 4 and 5 (for the shapes of criteria and PA decisions).

---

## Task 8 — The agent workflow: from order event to routed case (`feat/08-workflow`)

**User story:** As a **PA coordinator**, I want every new treatment-plan order to be checked automatically (eligibility, PA needed per drug, each criterion against the chart, with citations) and land in my queue already routed, with any message drafted, so that **by the time I open a case, the research is done and I only need to review and decide.**

**Business context:**
- PRD §3 "With the agent" and §5.
- FR-1 (one case per event), FR-3, FR-5, FR-7, FR-10 and FR-11 (drafts), FR-13 (audit of every step).
- Design D2, D3 and D8, and §7: LangGraph for orchestration only; the LLM is used only to judge criteria and word drafts.
- Golden cases G7, G9, G10 and G13. Demo cases 1–4.

**Scope**
- **In:**
  - case tables and migrations
  - the job table and worker (`SKIP LOCKED`, retries, never stuck)
  - idempotent event intake
  - the LangGraph nodes `load_chart` → `eligibility` → `split_regimen` → `pa_requirements` → `evaluate_criteria` → `verify_citations` → `score_confidence` → `route` → `build_packet` / `draft_doc_request` / `draft_care_team_note` → `finalize`
  - the criterion-evaluation and drafting prompts
  - an audit step per node
- **Out:**
  - the HTTP API (Task 9)
  - human actions (Task 10)
  - drift (Task 11)
  - the clinical summary (Task 16)

**Acceptance criteria**
1. **Demo cases route correctly.** *Given* the orders for demo cases 1–4, *when* the workflow runs (with `FakeLlm`), *then* they reach **Ready for review**, **Needs documents**, **Not met** and **No PA required** respectively.
2. **One case per event.** *Given* the same event ID twice, *when* it is accepted, *then* there is one case and one job (G13). *Given* two workers, *then* each job runs once.
3. **Unsupported input stops early.** *Given* an unsupported payer (G9) or drug (G10), *then* the case goes to Needs human review **without calling the LLM**. *Given* no drug needs PA, *then* it goes to No PA required without calling the LLM.
4. **No invented criteria.** *Given* the LLM returns a criterion ID that isn't on the reviewed list, *then* it is dropped and logged (FR-5). *Given* the policy is silent on a detail (G7), *then* the answer is "Not found in the policy", not an invented criterion.
5. **Fail safe.** *Given* the LLM output fails to parse twice, *then* the case goes to Needs human review. *Given* a job throws, *then* it is retried up to the configured maximum, and then the case goes to Needs human review. **A case is never left stuck in Checking.**
6. **Drafts ready, never sent.** *Given* a case routes to Needs documents or Not met, *then* a document request (with the recipient chosen by rule) or a care-team note (with reasons and alternatives: preferred product, peer-to-peer) is saved **unsent** for review. *Given* Ready for review, *then* the case packet is assembled by code from verified facts only.
7. **Every step audited.** *Given* any node runs, *then* an audit step is stored with its inputs (references, not raw PHI), retrieved chunk IDs, provider, model, prompt ID and version for LLM nodes, output, confidence and score.

**Added 2026-11-30 (Task 7's chunk citations, Maitri's option (i), and the Task 4 criterion fields):**

8. **Citations name real chunks.** *Given* a criterion is evaluated, *when* its citation is built, *then* code (never the model) chooses its chunks with `citing_chunks` from the cited document's chunks in order, fetched through the policy port (`document_chunks(document_id)`), and passes those chunks to the verifier. The `evaluate_criteria` audit step lists them as `retrieved_chunk_ids`. *Given* the document has no chunks (not ingested), *then* the criterion is **Unknown** and the case goes to Needs human review. It never crashes.
9. **The cited document supplies the citation details.** *Given* a criterion with `document` (e.g. Aetna's preferred-product rules, quoted from the Program Summary), *then* it is cited from that document, not the file's policy. Every citation's document ID, version, URL and retrieval date come from the cited document's source-register row. Its section label comes from the reviewed criterion. Aetna's preferred-product rules work like UHC's: an ordered preferred product meets the rule by code; a non-preferred one is judged by the model.
10. **Policy exceptions and cautions.** *Given* a criterion with `human_review_if`, *when* the model is asked, *then* the prompt shows the exception and asks whether the chart shows it. A "yes" makes the criterion **Unknown** (human review), with the exception in the reason. *Given* `caution`, *then* it is on the saved result. The prompt is a new version file; the old one stays.
11. **The criterion's own section is preferred** (Task 7 refinement, found on real data; both rules decided by Maitri, 2026-11-30). *Given* the same wording appears in two sections of a policy (e.g. Aetna CPB 0890's Keytruda IV and Keytruda Qlex sections), *then* `citing_chunks` prefers runs whose chunk heading is the start of the criterion's section, and falls back to the whole document when no own-section run holds the text (PDF headings are unreliable). A citation's section label comes from the reviewed criterion and is never compared with or replaced by a chunk heading (this replaces PR #12's section check); its document is checked against the chunks, and its page is checked when both are known and filled from the first chunk when missing.

**Test cases**
- AC1: demo cases 1–4 end to end with `FakeLlm`
- AC2 (integration): duplicate event → one case and one job; two racing workers → each job once
- AC3: G9 and G10 → review with zero LLM calls; no-PA order → `NO_PA_REQUIRED` with zero LLM calls
- AC4: invented ID dropped and logged; G7 → "Not found in the policy"
- AC5: double parse failure → review; a throwing job → retries → review, never stuck in Checking
- AC6: drafts saved as `draft` with the right recipient; the packet contains only verified results
- AC7: every node writes a step with the listed fields; no names or notes in it
- AC8: demo cases' verified results carry the chunk IDs `citing_chunks` picks; the audit step lists them; a document with no chunks → Unknown → review, no exception, even when the model gives no policy quote (missing evidence, exclusion cleared by absence); a criterion whose text is in none of its document's chunks → Unknown; the model's own section/page are never used
- AC9: an Aetna preferred-product rule cites `aetna-clinical-program-summary`; ordered Mvasi → met by code with chunk IDs; ordered Zirabev → judged; version, URL and retrieval date match the cited document's register row
- AC10: prompt v3 shows the exception text only for criteria that have one; model "yes" → Unknown with the exception quoted; "no" or omitted → unchanged; caution saved on the result
- AC11: same text in two sections → the run in the criterion's own section; no heading matches → first in the document; section label kept from the criterion; page mismatch → Unknown; missing page → filled

**Done when:** an order event placed in the queue is picked up by the worker and becomes a fully evaluated case in the right state, with drafts waiting and a complete audit trail, for every demo case 1–4 and golden cases G7, G9, G10 and G13.

**Depends on:** Tasks 2, 3, 4, 5, 6 and 7.

---

## Task 9 — API for events, the work queue, cases and the audit trail (`feat/09-api`)

**User story:** As a **PA coordinator** (through the UI), I want an API that accepts EHR orders, lists my work queue, shows each case in full, explains every step the agent took, and records who I am on every action, so that the screens can show everything I need, and **every decision can be explained afterwards**.

**Business context:**
- PRD FR-1, FR-12 (plan-in-program flag + note), FR-13 (audit trail), §8 (demo experience).
- Design D9 ("Acting as"), §12 (API) and §13.1 (simulated EHR order through the real event path).
- The compliance reviewer's question "why did the agent do that?" is answered by the audit endpoint.

**Scope**
- **In:**
  - `POST /events/ehr-order`
  - `GET /cases` and `GET /cases/{id}`, with the plan-in-program note
  - `GET /cases/{id}/audit` and `/outbox`
  - `GET /simulation/scenarios` and `POST /simulation/ehr-order` (scenario or custom order, labelled as simulation)
  - `GET /registry/coverage` and `GET /users`
  - the `X-Acting-User` header on writes
- **Out:**
  - the action endpoints (Task 10)
  - regimen change (Task 11)
  - real login (production: SSO)

**Acceptance criteria**
1. **Event intake.** *Given* a valid order event, *when* it is posted, *then* the response is 202 with the case ID. A duplicate event ID returns 200 with the **same** case ID. Missing fields or an empty drug list → 422.
2. **Queue and case detail.** *Given* cases exist, *when* the queue or a case is requested, *then* status, insurer, drugs and confidence are returned. The case includes the per-drug PA decision with its citation, each criterion with policy and chart citations, version and as-of date, the plan-in-program flag, and the note *"Based on standard plan rules; confirm against the member's benefit document."* An unknown case → 404.
3. **Audit trail.** *Given* a processed case, *when* its audit is requested, *then* the agent's steps come back in order, with provider, model and prompt version, plus every human action and status change.
4. **Acting user.** *Given* any write, *when* `X-Acting-User` is missing → 401; unknown → 403. `/users` lists the demo users for the picker.
5. **Simulated orders.** *Given* the simulation endpoints, *then* the 5 demo scenarios are listed first, each with patient, cancer, plan, regimen and **expected path**. Simulating a scenario or a custom order (any prepared patient, a supported regimen, the payer) posts a **real** order event with a new event ID through the same intake. An unknown scenario → 422.
6. **Coverage matrix.** *Given* the registry, *when* coverage is requested, *then* payer × plan × drug comes back with document, version, retrieved date and reviewed by/on.
7. **No secrets.** *Given* any response, *then* it never includes API keys or secret settings.

**Test cases**
- AC1: 202, duplicate → 200 with the same ID, 422 cases
- AC2: queue fields; detail fields including the FR-12 flag and note; 404
- AC3: steps in order with model and prompt fields; human actions and transitions present
- AC4: 401, 403, users list
- AC5: demo scenarios first with expected path; scenario and custom order create events with fresh IDs; unknown scenario → 422
- AC6: matrix fields
- AC7: a response scan for key values and secret names
- AC8: each demo scenario's `cancer` and `expected_path`; a non-demo scenario's `expected_path` is null; a demo overlay without `expected_path` fails the build; the build is still deterministic
- AC9: case detail shows `caution`, `policy_citation.chunk_ids` and `url`; the audit step shows `retrieved_chunk_ids`; the unreviewed-criteria flag is shown True for a run on unsigned criteria with the demo switch on

**Added 2026-11-30 (PR #14 review against the current task list):**

8. **Scenario cards are complete (AC5 gap).** *Given* the scenario list, *then* each of the 5 demo scenarios includes its `cancer` (the first condition's name) and its `expected_path` in plain words, e.g. "Ready for review". These come from the patient overlay files through the patient build, so the scenario list and the golden cases share one source. A demo overlay without an expected path fails the build.
9. **Task 8's new fields reach the API.** *Given* a processed case, *then* each criterion result in the case detail includes its `caution` and its policy citation's `chunk_ids` and `url`, and the audit trail's evaluation step includes `retrieved_chunk_ids`.

**Done when:** every screen in PRD §8 can be built on this API, and a case's full history, from the order event to its current state, can be read back through it.

**Depends on:** Task 8.

---

## Task 10 — Coordinator actions: hand-off, NCCN check, messages, insurer decision (`feat/10-actions`)

**User story:** As a **PA coordinator**, I want to:
- confirm NCCN listings
- approve a complete case and hand it off to CoverMyMeds
- send the drafted messages
- mark documents received
- resolve cases that need me
- resubmit a pended request
- record the insurer's decision

so that **no PA request leaves the practice without a person's approval**, nothing unsafe can be handed off, and every action is on record with my name.

**Business context:**
- PRD FR-4a (the NCCN box gates the hand-off), FR-8 (hand-off only after approval; auto-submit off), FR-9 (simulated insurer decision), FR-10 and FR-11 (messages through the notification port, no real email), FR-13 (who approved what).
- Design D14 (unreviewed criteria never handed off), §8 (transitions, including resubmission of a pended case).
- CLAUDE.md: we hand off to CoverMyMeds and don't rebuild submission.

**Scope**
- **In:**
  - `MockCoverMyMeds` and `MockNotifier` (writing to the outbox)
  - these endpoints:
    - `POST /cases/{id}/nccn-confirmations`
    - `approve-handoff`
    - `docs-received`
    - resolve a Needs-human-review case
    - resubmit a pended case
    - `simulate-decision`
    - `POST /outbox/{id}/send`
  - an approval record for approved decisions (used by drift)
- **Out:**
  - real CoverMyMeds, email or fax
  - appeals and tracking after the decision (PRD §4)
  - auto-submit (flag stays off)

**Acceptance criteria**
1. **Hand-off.** *Given* a Ready-for-review case with every NCCN box ticked and reviewed criteria, *when* a coordinator approves it, *then* it becomes **Submitted**, the packet goes to `MockCoverMyMeds`, and a reference number is returned and stored with who approved it.
2. **Refused hand-offs.** *Given* a case with an unticked NCCN box, unreviewed criteria (D14), or any result that isn't met and verified, *when* someone approves it, *then* it is refused (409) with the reason, and nothing is sent. From any other state → 409.
3. **NCCN box.** *Given* a "Met (FDA-label stand-in)" result, *when* the box is ticked, *then* who and when are recorded. Ticking twice changes nothing. Any other kind of result → refused.
4. **Messages.** *Given* a drafted message, *when* the coordinator sends it, *then* it goes through the notification port only, is marked sent with who and when, and a second send is refused.
5. **Documents received.** *Given* a Needs-documents case, *when* documents are marked received, *then* the case goes back to Checking and is re-evaluated.
6. **Resolve.** *Given* a Needs-human-review case, *when* the coordinator resolves it to Checking, Ready for review or Not met with a reason, *then* the transition and reason are recorded.
7. **Insurer decision.** *Given* a Submitted case, *when* the insurer decision is simulated (labelled as simulation), *then*:
   - Approved records the approval (codes, products, dates)
   - Denied and Pended are recorded
   - only Submitted cases accept a decision
8. **Resubmit.** *Given* a Pended case, *when* the coordinator resubmits with more information, *then* it returns to Submitted under the same hand-off guards (design §8).
9. **Verified facts only.** *Given* any hand-off, *then* the packet contains only verified facts (FR-8). A result that failed verification is never in it.

**Test cases**
- AC1: Ready → Submitted with a reference; the approver is recorded
- AC2: unticked box, unreviewed criteria, unmet or unverified result → 409 with the reason; wrong state → 409
- AC3: tick recorded; idempotent; non-stand-in → refused
- AC4: draft → sent with `sent_by`; resend → 409; only the `Notifier` port used
- AC5: Needs docs → Checking → re-run
- AC6: each resolution target, with the reason stored; from a wrong state → 409
- AC7: Approved writes the approval row; Denied and Pended recorded; from a wrong state → 409
- AC8: Pended → Submitted with the guards applied
- AC9: an unverified result never appears in the packet
- All: a missing or unknown acting user → 401 / 403

**Done when:** on demo cases, a coordinator can tick the NCCN box, approve, see the CoverMyMeds reference, send drafts, resolve, resubmit and record a decision, with every step in the audit trail and nothing handed off that the rules forbid.

**Depends on:** Task 9.

---

## Task 11 — Authorization drift: catch regimen changes the approval doesn't cover (`feat/11-drift`)

**User story:** As a **PA coordinator**, I want to be alerted when an oncologist changes an already-approved regimen in a way the existing authorization doesn't cover, with the insurer's rule cited, and to have a new case opened for the new regimen, so that **the patient isn't treated under an authorization that no longer applies**, which would lead to a denied claim after treatment.

**Business context:**
- PRD FR-14 (Should), §5.6, demo case 5 (UHC FOLFOX + Mvasi → FOLFIRI + Mvasi) and golden case G6 (Aetna Keytruda IV → Keytruda Qlex, J9271 → J9277).
- Design §7 (a separate, deterministic drift graph).
- Production KPI: "drift caught before the infusion".

**Scope**
- **In:**
  - seeded approvals as clearly marked test data (`data/seeds/`) for demo case 5 and G6
  - regimen-change events
  - the deterministic comparison of the new regimen with the approval
  - `APPROVED → DRIFT_DETECTED` with the cited reason
  - a coordinator alert in the outbox
  - a new case for the new regimen
  - a "Simulate regimen change" control (labelled as simulation)
- **Out:**
  - comparing doses, units or dates of service (production)
  - automatic re-submission

**Acceptance criteria**
1. **UHC drug added (demo case 5).** *Given* an approved UHC case for FOLFOX + Mvasi, *when* the regimen changes to FOLFIRI + Mvasi, *then*:
   - the approved case becomes **Drift detected**
   - it cites *"Adding a new injectable chemotherapy drug… will require new authorization"*
   - the coordinator is alerted
   - a new case is opened and evaluated for the new regimen
2. **Aetna product code changed (G6).** *Given* an approved Aetna case with Keytruda J9271, *when* it changes to Keytruda Qlex J9277, *then* it is drift (the approval doesn't cover the new code), and the new case's criteria are still met.
3. **No drift without change.** *Given* the same regimen re-sent, *then* there is no drift.
4. **No approval yet.** *Given* a regimen change for a patient with no approved case, *then* it is handled as a normal new order.
5. **Seeds.** *Given* the seed loader runs twice, *then* the seeded approvals are the same, and they are visibly marked as test data.

**Test cases**
- AC1: demo case 5 end to end: drift, quote, alert, new case
- AC2: G6: drift, new case still meets criteria
- AC3: same regimen → no drift
- AC4: no approval → a normal order
- AC5: idempotent seeds, marked as seeded
- **Proposal, for Maitri to decide in the PR:** a change that only *removes* a drug isn't drift, because no new drug needs authorization.

**Done when:** in the demo, an approved case for demo case 5 can be changed with one simulation click, and the coordinator sees the drift flag with UHC's own wording and a new case for the new regimen. G6 behaves the same for Aetna.

**Depends on:** Task 10.

---

## Task 12 — The coordinator's screens (`feat/12-ui`)

**User story:** As a **PA coordinator**, I want a clear, polished work queue and case screen that show each case's state, per-drug "PA needed?", criteria with citations, confidence and reasons, the drafted messages, the audit trail and the actions I can take, with simulations clearly labelled, so that **I can review and act on a case in minutes and always see why the agent decided what it did.**

**Business context:**
- PRD FR-12, FR-15 (polished UI) and §8.
- Design §13 and §13.1 (the Simulate EHR order dialog), D9 ("Acting as") and D14 (the red banner).
- The demo is how the interview audience will judge the product.

**Scope**
- **In:**
  - React + TypeScript + Vite + Tailwind + shadcn/ui + TanStack Query
  - the work queue
  - case detail: per-drug "PA needed?" with citation; criteria checklist with policy and chart citations, version and as-of date; confidence and reasons; the plan-in-program flag and note; NCCN boxes
  - actions by state
  - **Outbox**, **Audit trail** and **Logs** tabs
  - the "Acting as" picker
  - the **Simulate EHR order** dialog: demo scenario cards with the expected path; a custom order with patient, regimen, payer and **Randomise**; **Resend last event**
  - Simulate regimen change and Simulate insurer decision
  - the **Coverage** page
  - the demo-switch banner
- **Out:**
  - an oncologist or nurse screen (PRD §3, later phase)
  - login
  - mobile layouts beyond basic responsiveness

**Acceptance criteria**
1. **Work queue.** *Given* cases exist, *when* the queue opens, *then* each shows status, insurer, drugs and confidence. An empty queue shows an empty state that points to Simulate EHR order, not a blank page.
2. **Case detail.** *Given* a case, *when* it opens, *then* it shows:
   - per-drug "PA needed?" with the PA-list citation
   - each criterion with status, policy citation (section, page, version, as-of date) and chart evidence
   - confidence and reasons
   - the **plan-in-program flag and note** (FR-12)
3. **Hand-off gating.** *Given* a Ready-for-review case, *then* the Approve button is disabled, with the reason shown, until every NCCN box is ticked. It is disabled for any case that used unreviewed criteria.
4. **Demo banner.** *Given* the API reports the demo switch on, *then* the red **"UNREVIEWED CRITERIA — DEMO ONLY"** banner shows on every screen. It never shows otherwise.
5. **Simulations labelled.** *Given* any simulation control (EHR order, custom order, Randomise, Resend last event, regimen change, insurer decision), *then* it is visibly labelled **"Simulation"**.
6. **Simulate EHR order.** *Given* the dialog:
   - demo scenarios show patient, cancer, plan, regimen and expected path
   - a custom order lets the coordinator choose patient, regimen and payer, or Randomise
   - after sending, **Resend last event** shows that no duplicate case was created (G13)
7. **Tabs.** *Given* a case, *then*:
   - the Outbox tab lists drafted and sent messages, with Send
   - the Audit trail tab lists status changes, agent steps (model, prompt version) and human actions
   - the Logs tab lists the case's log lines
8. **Acting as.** *Given* the coordinator picks a user, *then* every action is sent as that user.
9. **Robust.** *Given* the API fails, *then* an error message is shown, not a crash. *Given* a case is Checking, *then* the screen updates by itself until the case settles.
10. **Coverage page.** *Given* the registry, *then* the Coverage page shows payer × plan × drug with document, version, retrieved date and review state.

**Added 2026-11-30 (PR #18 review against Tasks 8–11 as built):**

11. **Scenario cards show cancer and expected path.** *Given* the Simulate EHR order dialog, *then* each demo scenario card shows its `cancer` and `expected_path` from `/simulation/scenarios` (Task 9 AC8), not only the title.
12. **Resubmit a pended case.** *Given* a Pended case, *then* the actions panel shows **Resubmit** with a required "Information for the insurer" text box (Task 10 AC8, `POST /cases/{id}/resubmit`); the Resubmit button is disabled while the text is blank or only spaces. Approve is shown only for Ready-for-review cases.
13. **Cautions shown.** *Given* a criterion result with a `caution`, *then* the case detail shows it next to that result, labelled as the reviewer's note (Task 8 AC10). A result without one shows nothing extra.

**Test cases (Vitest + Testing Library)**
- AC1: queue fields; empty state
- AC2: PA needed? with citation; criterion citations with version and as-of date; plan-in-program flag and note
- AC3: disabled until the boxes are ticked; disabled for unreviewed criteria
- AC4: banner on when on; absent when off or unknown
- AC5: each simulation control asserted by name to carry the label
- AC6: scenario cards with expected path; custom order with payer and Randomise; resend shows the same case
- AC7: each tab's content; Send calls the API
- AC8: the acting user is sent on writes
- AC9: API error → message; Checking polls until it settles
- AC10: coverage rows
- AC11: each demo card shows its cancer and expected path from `/simulation/scenarios`
- AC12: the information box is required; Resubmit disabled while blank or only spaces; the POST body and acting user; a 409 shown as an alert; Approve not shown on a Pended case, and Resubmit not shown on a Ready one
- AC13: a caution is shown and labelled as the reviewer's note (also on a Not met result); nothing extra without one

**Done when:** the whole demo (PRD §8) can be run in the browser: simulate an order, watch it settle, review the case and its citations, act on it, and read the audit trail, with every simulation clearly labelled.

**Depends on:** Tasks 9, 10 and 11.

---

## Task 13 — Golden set and eval runner (`feat/13-evals`)

**User story:** As the **delivery team**, and for the interview audience, I want a fixed set of synthetic cases with expected outcomes written **before** prompts are tuned, and a runner that scores the agent against them, so that we can show with evidence that the agent behaves correctly, and catch any regression when prompts, models or retrieval change.

**Business context:**
- PRD §9: correct path 100%, valid citations on every Met 100%, 0 invented facts, correct "Unknown" 100%, PA-needed correct 100%, about 60 s per case.
- Golden cases G1–G15.
- Design §15. CLAUDE.md: any prompt or retrieval change reruns the golden set.

**Scope**
- **In:**
  - `evals/golden/G1…G15.yaml`: input event, patient, and the expected outcome per case, per drug and per criterion
  - `evals/run.py --provider nim|openrouter|ollama`
  - results saved in `evals/results/`
  - about 3 live runs, NIM first
- **Out:**
  - the test report (`docs/04-test-report.md` is written by the `evaluator` in phase 04)
  - prompt tuning beyond what the live runs show is needed

**Acceptance criteria**
1. **Expected outcomes first.** *Given* the golden cases, *then* every case states its expected path, per-drug "PA needed?" and per-criterion status, and these are committed **before** any prompt tuning. A case file missing an expected outcome is rejected.
2. **Runner scoring.** *Given* a run, *then* the runner reports every PRD §9 metric, with the failing cases named.
3. **Scoring is honest.** *Given* a fixture set with a deliberately wrong result, *when* scored with `FakeLlm`, *then* the failure is counted, not hidden.
4. **Live runs recorded.** *Given* live keys, *when* the golden set runs on NIM, *then* the scores and timings are saved to `evals/results/` and the journal.

**Test cases**
- AC1: schema check on every golden file; a missing expectation → rejected
- AC2: each metric computed correctly on a tiny fixture set
- AC3: a deliberately wrong case is counted as a failure
- AC4: live only, not in CI; results files and a journal entry

**Done when:** one command runs all 15 golden cases against a chosen provider and prints the PRD §9 scorecard, and at least one live NIM run is recorded.

**Depends on:** Tasks 8–11.

---

## Task 14 — End-to-end smoke test of the demo path (`feat/14-e2e`)

**User story:** As the **delivery team**, I want an automated browser test that walks through the demo exactly as a coordinator would, so that **the demo is guaranteed to work** before every presentation and after every change.

**Business context:** Design §15: the Playwright smoke test is required, not a stretch goal. It runs deterministically against `FakeLlm` / recorded responses, so it is free and repeatable.

**Scope**
- **In:**
  - Playwright tests against the running app in `FakeLlm` / recorded mode
  - a documented command
  - an optional live run with the configured provider
- **Out:**
  - visual-regression testing
  - cross-browser coverage beyond one browser

**Acceptance criteria**
1. **Core scenarios.** *Given* the app in recorded mode, *when* each of the 4 core demo orders is simulated, *then* each reaches its expected status in the queue.
2. **Case detail.** *Given* a case detail, *then* citations and the plan-in-program note are visible.
3. **NCCN gate.** *Given* a UHC stand-in case, *then* approval is blocked until the NCCN box is ticked, and allowed after.
4. **Hand-off and decision.** *Given* a ready case, *when* it is approved and an insurer decision is simulated, *then* the case reaches the decided state.
5. **Drift.** *Given* the seeded approval, *when* the regimen change is simulated, *then* drift is shown and a new case appears.

6. **Recorded mode. Proposal (added by Claude 2026-11-30, Task 14; awaiting Maitri):** how design §15's "recorded responses" works. *Given* `PRIOR_AUTH_RECORDED_LLM` names a recordings file, *then* the workflow's model calls are answered by `MockRecordedLlm` from that file, keyed by a hash of the exact prompt (prompt ID and messages), with no network call. A prompt that isn't recorded raises a provider error, so the case fails safe (human review or a template draft), never an invented answer. The recordings are generated by `scripts/record_e2e_llm.py` from the reviewed workflow test scripts (no live calls) and committed.
7. **Its own database. Proposal (added by Claude 2026-11-30, Task 14; awaiting Maitri).** *Given* `scripts/e2e_setup.py`, *then* it creates and migrates a separate `priorauth_e2e` database in the project's Postgres, loads the registry, ingests the policies and seeds the approvals, so the smoke test never touches the dev database. Running it twice gives the same result.

**Test cases (added):** AC6 unit tests: a recorded prompt returns its reply; an unrecorded prompt raises a non-retryable provider error; the key ignores nothing that changes the prompt; the setting selects recorded mode in `build_deps`. AC7: covered by running the smoke test on a fresh setup.

**Test cases:** one Playwright test per AC, run with `npx playwright test` in `frontend/`.

**Done when:** `npx playwright test` passes on a fresh setup and walks the full demo path without manual steps.

**Depends on:** Tasks 12 and 13 (recorded responses).

---

## Task 15 — Documentation for collaborators, production and the demo (`feat/15-docs`)

**User story:** As **Maitri preparing for the interview**, and as **any new collaborator**, I want an accurate README, an honest production-readiness document and a step-by-step demo script, so that **anyone can run the prototype, understand what is real and what is mocked, and present the demo confidently.**

**Business context:** CLAUDE.md (keep the README current; keep `docs/05-production-readiness.md` current) and PRD §10–11 (mocked vs real; production work: HIPAA/BAA, auth/RBAC, hosting, monitoring, payer connectivity).

**Scope**
- **In:**
  - README: setup, run, check, status, decisions
  - `docs/05-production-readiness.md`: what's mocked, what's real, what production needs, known risks
  - `docs/demo-script.md`: the demo path, with what to say at each step
- **Out:** the phase 04 test report (`evaluator`)

**Acceptance criteria**
1. **README works.** *Given* a new machine with the prerequisites, *when* someone follows the README, *then* they reach a running app and green checks without asking anyone.
2. **Production readiness is honest.** *Given* the production-readiness doc, *then* every mocked port, every known gap and every risk is listed with what production needs.
3. **Demo script.** *Given* the demo script, *then* each of the 5 demo cases has its steps, its expected screen and the point it makes.

**Test cases:** a checklist run by following the README on a clean clone. Links in the docs are checked.

**Done when:** a person who has never seen the project can set it up, run the demo from the script, and explain what production would need.

**Depends on:** Tasks 1–14.

---

## Task 16 — Could items (only if time allows, in this order)

Each item below becomes its own task, with its own test list and PR, if it is started.

1. **Clinical summary (FR-20).** As a **PA coordinator**, I want a short draft letter of medical necessity built **only** from the verified criteria results and chart citations, which I review and edit before it joins the packet, so that I save time on the narrative without risking unverified claims reaching the insurer.
   - **AC:** every sentence carries the citation IDs it relies on; a sentence with no valid citation is dropped; the draft is unsent until approved; it is attached only at hand-off.
2. **CMS Coverage API (FR-17).** As a **PA coordinator**, I want Medicare coverage context from the real CMS Coverage API, so that the "No PA required" answer for traditional Medicare carries live coverage context.
   - **AC:** a CMS response is cited; when the API is unavailable, the answer falls back to the plan rule.
3. **Aetna preferred biosimilar (FR-19).** *Moved into Task 4 by Maitri, 2026-11-30 (criteria review).* The rules are extracted there; Task 8 applies them like UHC's.
4. **Cigna backup (FR-18).** As a **PA coordinator**, I want a second commercial policy that states its oncology criteria directly, so that the UHC → NCCN gap has a payer comparison without the stand-in.
   - **AC:** the criteria are extracted and reviewed like Task 4, and a scenario runs end to end.

**Done when** (for each item started): it meets the shared Definition of Done, plus its AC.

---

## Task 17 — Show progress while a case is checking (`feat/18-checking-progress`)

*Added 2026-11-30 at Maitri's request ("can we add something on the UI side that makes this visible to the user if it takes longer than 10-15 seconds?"; approved: "yes, go ahead"). The details below are Claude's proposal, approved with it.*

**User story:** As a **PA coordinator**, I want to see what the assistant is doing, and for how long, while a case is checking, so that **a slow case doesn't look frozen** and I know when something is actually stuck.

**Business context:** a case takes about 1–3 minutes on the free model (phase 04 test report: mean 89 s, max 150 s). Today the case page shows one fixed sentence, and the queue shows only "Checking". The worker already saves each step as it finishes, and the UI already re-reads a working case every 2 s, so this is a UI-only change.

**Scope**
- **In:** the case page's working panel; the queue's status badge for working cases; two thresholds in `frontend/src/config.ts`.
- **Out:** backend or API changes; per-drug progress inside the AI step; making cases faster (a separate proposal, REVIEW_QUEUE 2m).

**Acceptance criteria**
1. **Elapsed time.** *Given* a case in *New* or *Checking*, *then* its case page shows how long it has been in that status, as m:ss, counted from the case's `updated_at` and ticking every second.
2. **Step list.** *Given* a case in *Checking*, *then* the case page lists the steps in order: Read the chart (`load_chart`), Check insurance (`eligibility`), Split the order into drugs (`split_regimen`), Check which drugs need PA (`pa_requirements`), Check the policy rules with the AI model (`evaluate_criteria`), Draft requests or notes (any `draft_*` step). Every step up to the furthest one recorded since `updated_at` is marked done, and the step after it is marked current. `evaluate_criteria` stays current (not done) until a later step is recorded, because one is recorded per drug. The audit trail is re-read while the case is working.
3. **Slow notice.** *Given* a working case older than `SLOW_AFTER_MS` (15 s), *then* a note says it's taking longer than usual, that the free model can take 1–3 minutes, and that the page updates by itself. Not shown before 15 s.
4. **Stuck warning.** *Given* a working case older than `STUCK_AFTER_MS` (3 min), *then* a warning says it may be stuck and to check that the worker is running.
5. **Queue.** *Given* a working case in the queue, *then* its status badge also shows the elapsed time (e.g. "Checking · 0:42"). Finished cases show no timer.
6. **Done.** *Given* the case leaves *New*/*Checking*, *then* the progress panel disappears and the case details show, as today.

**Test cases** (component tests with the mocked API and fake timers):
- each AC above
- edge cases:
  - *New* case: no steps yet, the first step is current, and the text says it's waiting for the worker
  - steps recorded before `updated_at` (an earlier run, before a re-check) are ignored
  - unknown step names are ignored
  - a missing or unparseable `updated_at` shows no timer and doesn't crash
  - a clock ahead of the server (negative elapsed) shows 0:00
  - the audit request fails: the timer and notices still show, without the step list
  - the thresholds are exclusive (exactly 15 s shows no slow notice)

**Done when:** the tests pass, lint and typecheck are clean, and a live slow case shows the panel in the running app.

**Depends on:** Task 12.

---

## Task 19 — Speed cascade: fast pass, careful re-check where it matters (`feat/21-speed-cascade`)

*Added 2026-11-30 at Maitri's request ("go ahead and build Task 19, the speed cascade"). It turns the proposal of the same name in the to-do list below into a full task. The rules A–C and the details below were Claude's proposal, built on her go-ahead; Maitri confirmed rules A–C on 2026-11-30 ("risk rules A-C confirmed").*

**User story:** As a **PA coordinator**, I want a case checked in seconds rather than minutes, **without** losing the careful judgement on the answers that are easy to get wrong, so that the queue keeps up with orders and a fast answer is never a wrong "Ready".

**Business context:** with the model's thinking on, a case takes 89 s on average (docs/04-test-report.md). With thinking off it took 6 s, but two golden cases went wrong: G12 was wrongly *Ready for review* (an exclusion was cleared although the chart shows progression on a prior PD-1 drug), and G02 came out *Not met* instead of *Needs documents* (the MSI/MMR result is still at the outside lab). A cascade asks the fast model first, and then **code, not AI,** picks the risky answers and re-checks only those with thinking on. FR-4/FR-5 and the citation rules are unchanged: every re-checked answer is verified by the same code.

**Scope**
- **In:**
  - the cascade in `evaluate_criteria`
  - a `llm.cascade` config block, off by default
  - a fast provider chain (thinking off)
  - risk rules as a pure function
  - parallel re-checks
  - audit records for both passes
  - an eval flag `--cascade`
  - one live golden run with the cascade
- **Out:**
  - turning it on by default: Maitri decides after the live run
  - a new prompt: both passes use `criterion_eval v3`
  - UI changes: the progress panel already shows the AI step
  - re-checking PA-needed or drafting steps

**Acceptance criteria**
1. **Off by default, unchanged when off.** *Given* `llm.cascade.enabled` is false (the committed default), *then* each target drug is evaluated exactly as today: one call through the normal provider chain, with no `pass` field in its audit step.
2. **Config.** `llm.cascade` has these fields; an unknown key or a bad value is a config error:
   - `enabled` (bool, default false)
   - `fast_reasoning_effort` (`none` | `low`, default `none`)
   - `max_parallel` (1–8, default 4)
3. **Fast pass.** *Given* the cascade is on, *then* each drug's criteria go in one call through a **fast chain**: the same providers in the same failover order, each sent `reasoning_effort` = `fast_reasoning_effort`. Its audit step has `inputs.pass = "fast"`. *Given* the recorded-LLM test mode, *then* no fast chain is built and the cascade is off.
4. **Risk rules (code decides).** After the fast answers are verified, a criterion is re-checked only if one of these holds:
   - **Rule A, exclusion cleared with related history:** an exclusion's result is `not_met`, its `evidence_needed` lists `prior_therapy`, and the chart has at least one MedicationStatement.
   - **Rule B, "not met" with the test result missing:** a criterion's result is `not_met`, it lists a biomarker group, and the chart has no Observation for any marker in that group.
   - **Rule C, unsure:** the result is `unknown` (model unknown, failed citation, no result, parse failure), or the fast pass rated itself `low`. In that last case every criterion is re-checked.

   These are **never** re-checked:
   - a verified `met`
   - a result decided by rule (preferred product)
   - a criterion whose text isn't in the policy chunks
   - an Unknown caused by a policy exception (`human_review_if`)
5. **Careful pass.** *Given* risky criteria, *then* each is re-checked **alone**: the same prompt with only that criterion, through the normal chain (thinking on), up to `max_parallel` at a time. The careful answer goes through the same citation checks and **replaces** the fast one. There is one audit step per re-check, with `inputs.pass = "careful"`, `inputs.rule` (A/B/C) and the criterion id. Steps are recorded in criterion order, whatever order the calls finish in.
6. **Fail safe.** *Given* a careful call fails (provider error or parse failure after its retry), *then* that criterion is **Unknown** with the note "careful re-check failed", and never falls back to the fast answer. A careful answer that omits the criterion is also Unknown. Confidence uses the parse retries and self-ratings of the calls whose answers were kept. A fast-pass parse failure that every re-check repaired doesn't count as a parse failure.
7. **Eval.** `uv run python -m evals.run --provider nim --cascade` runs the golden set with the cascade on, without editing config. The results file name contains `cascade`, and the payload records `cascade: true` and the fast setting.
8. **Adoption evidence.** One live golden run with the cascade is recorded in `docs/04-test-report.md`, next to the thinking-on and thinking-off runs: mean and max time, path, invented facts, cited "met" results, and G12/G02. The default stays off until Maitri decides.

*Decided 2026-11-30 after the AC8 run (15/15 correct paths, mean 47 s): Maitri: "yes turn it on by default". `config/settings.yaml` now sets `llm.cascade.enabled: true`. AC1 still holds whenever the flag is false; the code default stays off.*

**Test cases** (unit tests with `FakeLlm`-style backends, no network)
- AC1: cascade off → one call on `llm_backend`, the fast backend is never called, and the audit inputs have no `pass`.
- AC2:
  - the defaults
  - `max_parallel` 0 and 9 refused
  - `fast_reasoning_effort: high` refused
  - an unknown key refused
- AC3:
  - the fast chain carries the providers in order, each with `reasoning_effort` set to the fast value
  - `build_deps` builds it only when enabled and not in recorded mode
- AC4, each rule fires and doesn't fire:
  - A with and without a MedicationStatement, and for a criterion (not an exclusion)
  - B with the marker's Observation present / absent, and for a `not_met` with no biomarker group
  - C for each Unknown cause, and for a low self-rating
  - the never-list
  - nothing risky → no careful calls
- AC5:
  - G12-shaped: a fast `not_met` exclusion re-checked to `met` → drug NOT_MET
  - G02-shaped: a fast `not_met` re-checked to `missing_evidence` → NEEDS_DOCS
  - the careful prompt holds only the one criterion
  - `max_parallel` = 1 still works
  - the audit order is stable when calls finish out of order
- AC6:
  - a careful provider error → Unknown "careful re-check failed", not the fast answer
  - a careful answer for a different id → Unknown, and the extra id is dropped
  - fast parse failure + all re-checks OK → no parse failure
  - fast parse failure + one re-check failed → that criterion Unknown → NEEDS_HUMAN_REVIEW
  - self-rating and retry from the kept calls only
- AC7: `--cascade` builds the fast chain and sets the payload fields and file name; without it the run is unchanged.

**Done when:** the tests pass, lint and typecheck are clean, and the live cascade golden run is recorded with its scores next to the earlier runs.

**Depends on:** Task 8 (the workflow and criterion evaluation), Task 13 (golden-set runner).

---

## Task 21 — Plain-language case screen (`feat/23-plain-case-screen`)

*Added 2026-11-30 at Maitri's request ("This screen is extremely healthcare technical and too much for a prototype, we need to simplify this so it's easy to understand"). She chose "plain first, proof folded" from Claude's options. The details below are Claude's proposal.*

**User story:** As a **PA coordinator or demo viewer**, I want each drug's result in plain words, with the proof one click away, so that **I can understand the case at a glance and still check the evidence**.

**Business context:** today each criterion card shows the policy's legal wording, document IDs, FHIR paths and billing codes all at once. The proof must stay available, because every "met" needs a citation, but it doesn't need to be on screen all the time.

**Scope**
- **In:** the drug section of the case page (PA-needed block, criterion cards, NCCN box); a display file of plain rule names; one new API field.
- **Out:** the AI, the criteria files and their review status, case logic, the queue, the Outbox/Audit/Logs tabs.

**Acceptance criteria**
1. **Plain rule names.** `config/criteria-labels.yaml` maps `<policy_id>` + `<criterion_id>` to a short plain-English name. `GET /cases/{id}` returns it on each result as `plain_label`, or `null` when there's no entry. A test checks that every criterion in `data/criteria/` has a label and that no label is orphaned. The criteria files themselves don't change.
2. **Card, at a glance.** Each criterion card shows a plain verdict, the plain name (or the policy's own wording when `plain_label` is null, never an invented one), and the agent's `reasons` as "Why: …" when present. The reviewer's note stays visible. Verdict words: Meets the rule · Meets: check NCCN · Doesn't meet · Information missing · A person needs to check. *Added during the build (Claude's proposal):* an exclusion's "met" means it applies and blocks coverage, so exclusion cards say **Rules this out** (red) for met and **Doesn't apply** (green) for not met.
3. **Proof folded.** The policy citation (document, section, page, version, as-of), the policy's exact wording and the chart evidence sit under a **Show proof** toggle, collapsed by default. Its label says what's inside (e.g. "Show proof: policy p. 2, 1 chart item").
4. **Fail-safe warnings stay visible.** "Citation not verified" and "No policy citation, so this can't count as met" are never folded away. *Added during the build:* the reason a citation failed shows next to its badge. The "No policy citation" warning isn't shown on a *not met* result, because an exclusion or preferred-version rule that doesn't apply may pass with no citation, and "can't count as met" would contradict it. A result with neither a policy citation nor chart evidence has no Show proof toggle.
5. **PA-needed block.** It reads "Does this plan need approval for this drug? Yes / No / Unknown", and its PA-list citation moves under its own Show proof.
6. **NCCN box.** Plain wording: the insurer follows a paid cancer-drug guide (NCCN) that we can't access, so we checked the FDA-approved uses instead, and a person confirms in NCCN before approval. The checkbox works as today.

**Test cases** (API test; component tests with the mocked API):
- each AC above
- edge cases:
  - a result with no `plain_label` shows the policy wording
  - `reasons` null: no "Why" line
  - no chart citations: the toggle says "policy only"
  - no policy citation: the warning shows outside the toggle and there's no policy proof inside it
  - an unverified citation shows its badge while collapsed
  - an unknown policy or criterion id in the API gives `plain_label: null`, not an error
  - the labels file is missing or malformed: the API fails at startup with a clear message (config error), not per request

**Done when:** the tests pass, lint and typecheck are clean, the Playwright smoke test passes with any label changes, and a screenshot of a case is in the PR.

**Depends on:** Task 12.

---

## Task 22 — See the simulated EHR order and the patient chart (`feat/24-order-and-chart`)

*Added 2026-11-30 at Maitri's request ("I need to be able to see the exact EHR order that is simulated, patient chart"). She chose "readable, with a raw toggle" from Claude's options. The details below are Claude's proposal.*

**User story:** As a **PA coordinator or demo viewer**, I want to see the order the agent received and the chart it read, so that **I can check its answer against its inputs**.

**Business context:** the order event is already stored with each case (`ehr_events`), and the synthetic chart is a FHIR bundle behind the chart port (`MockChart`). Neither is visible in the UI today.

**Scope**
- **In:** two read-only endpoints; an **Order & chart** tab on the case page.
- **Out:** editing the order or the chart; the AI and case logic; charts for patients without a case.

**Acceptance criteria**
1. **Order API.** `GET /cases/{id}/order` returns the case's stored EHR order event (event id, kind, patient, order date, drugs with billing code and dose), with each drug's product name from the registry (null if unknown). 404 for an unknown case.
2. **Chart API.** `GET /cases/{id}/chart` returns the patient's chart bundle **through the chart port**, not by reading files directly. 404 for an unknown case, and 404 with "patient chart not found" when the port has no chart. Logs carry the case ID only, never chart content.
3. **Tab.** The case page gets an **Order & chart** tab next to Outbox, Audit trail and Logs, labelled "Simulated EHR order" and "Synthetic patient chart: not real data".
4. **Readable order.** Order date, whether it's a new order or a regimen change, and one line per drug: product name, billing code, dose.
5. **Readable chart.** Sections for Patient (age, sex), Insurance (insurer, plan, member ID), Diagnoses (name, stage, onset), Medication orders (drug, code, dose, status) and Notes (decoded note text). Other resource types are counted under "Other records".
6. **Raw view.** A **View raw FHIR** toggle shows the exact order and chart JSON the agent received.

**Test cases** (API tests; component tests with the mocked API):
- each AC above
- edge cases:
  - an empty section shows "None in the chart"
  - a resource missing a field shows "—" and doesn't crash
  - a note whose data can't be decoded shows "(couldn't read this note)"
  - a drug code missing from the registry shows the code without a name
  - a regimen-change case shows its own event
  - an API error shows an error box; loading shows "Loading…"
  - unknown case ID: 404 from both endpoints

**Done when:** the tests pass, lint and typecheck are clean, and a screenshot of the tab is in the PR.

**Depends on:** Task 9 (case API), Task 12 (case screen).

---

## Task 23 — Case header shows only what blocks the case (`feat/25-case-header-reasons`)

*Added 2026-11-30 at Maitri's request. She asked why "part of the regimen request; decided with the target drug" appeared 3 times at the top of a case. She chose "only case-level reasons in the header" and then, when Claude raised that some drug notes are the only explanation for a human-review case, "blockers only". The details below are Claude's proposal.*

**User story:** As a **PA coordinator**, I want the case header to list only what needs my attention, so that **repeated per-drug notes don't hide the real reason**.

**Business context:** `run_case` builds the case's `reasons` from the workflow's own reasons plus every note of every drug, with no drug name. For a regimen request, each backbone drug adds "part of the regimen request; decided with the target drug", so the header repeats it once per drug. The same notes already show on each drug's card.

**Scope**
- **In:** which drug notes go into the case's `reasons` (the case header).
- **Out:** the drug cards and their notes; the audit transition's reason text (unchanged, so the audit keeps every note); cases already stored (they keep their old reasons until rerun); the UI component.

**Acceptance criteria**
1. **Case-level reasons kept.** Workflow reasons, such as a halt ("unsupported insurer/plan …"), still appear in the case's `reasons`.
2. **Blocker notes kept, labelled.** The notes of a drug whose outcome is `NEEDS_HUMAN_REVIEW` appear in the case's `reasons`, each prefixed with the drug's product name: `"<product>: <note>"`.
3. **Other drug notes left out.** Notes of drugs with any other outcome, or no outcome (a regimen drug decided with its target), don't appear in the case's `reasons`. They stay in that drug's `notes`.
4. **Audit unchanged.** The end transition's reason still contains every drug note, as before.

*AC5 and AC6 added 2026-11-30 at Maitri's request on PR #40: "remove the old lines from old cases as well" and, for the parse-failure question, "yes add the note". She kept "blocker = needs human review" as is.*

5. **Old cases cleaned.** A data migration (`0006`; `0005` was taken) rewrites each stored case's `reasons` the way a new run would build them. Any entry equal to one of its drugs' stored `notes` is removed. In its place, at the position of the first removed entry, go the labelled notes (`"<product>: <note>"`) of its `NEEDS_HUMAN_REVIEW` drugs, in drug order. Other entries, such as halt and drift reasons, keep their order. Running it on already-clean data changes nothing. Downgrade is a no-op: the old text stays in the audit transitions. The audit trail itself isn't touched.
6. **A note when the model gives no usable answer.** When a target drug's criteria call gets no usable answer, the drug gets a note:
   - **Parse failure** (unreadable even after the retry): "the model's answer couldn't be read, even after a retry; its criteria are marked unknown".
   - **Provider error or unavailable:** "the model couldn't be reached; its criteria are marked unknown".
   - **Refused prompt:** it already has its own note, so it gets no second one.
   - **With the cascade on:** a re-check that fails is already noted on its criterion, so only a failed first pass that leaves criteria unanswered gets the note.
   With AC2, the note appears labelled in the case header.

**Test cases** (workflow tests with `FakeLlm`; migration tests against the test database):
- each AC above
- edge cases:
  - a regimen request (bundled target that needs PA, backbone drugs) gives no "decided with the target drug" line in `reasons`, and each backbone drug still has the note
  - unreviewed criteria with the demo switch off: `reasons` contains "<product>: … not yet reviewed …"
  - a drug that meets its criteria but has a conflicting-biomarker note: the note isn't in `reasons`
  - no PA required at all: `reasons` is empty
  - two drugs needing review: one labelled line per note, in drug order
  - migration: a regimen case loses the 3 repeated lines; a human-review case gets labelled lines; a drift reason appended after the notes stays, after them; a halted case (no drug rows) is unchanged; a second run changes nothing
  - parse failure (two bad replies): the note is on the drug and, labelled, in `reasons`
  - provider error: the "couldn't be reached" note
  - refused prompt (delimiter in chart text): only its existing note, not a second one

**Done when:** the tests pass and lint and typecheck are clean.

**Depends on:** Task 8 (workflow), Task 21 (case screen).

---

## Task 24 — No developer references outside the developer tabs (`feat/27-friendly-labels`)

*Added 2026-11-30 at Maitri's request. She asked what `DocumentReference/… · content[0].attachment.data` and `aetna-precert-list` meant on the case screen. Then she said: "make it show the friendlier label… include the policy title too… review all developer references like id's… the only developer related stuff I want in is the order and patient chart and logs tabs". Her choices: the Audit trail becomes plain with the raw details folded; a case is named by its drugs and plan, with a short reference; the patient shows by their synthetic name. The rest below is Claude's proposal.*

**User story:** As a **PA coordinator**, I want every screen to speak in plain words, so that **I never need to know the system's internal IDs, field paths or code names to read a case**.

**Scope**
- **In:** the work queue, the case page (header, drug cards, Next step panel, progress), the Outbox and Audit trail tabs, the Coverage page, the Simulate EHR order dialog. Backend: plan names and policy document titles in the API, and the drug notes that carry internal IDs.
- **Out:** the Order & chart and Logs tabs (developer views by design, unchanged); log lines; stored data (no migration; old cases keep their old note text); `aria-label`s that tests use to find elements.

**Acceptance criteria**
1. **Chart evidence label.** Each chart citation shows a plain label built from the chart resource it cites, in place of `resource · path`:
   - a document: its type and date, e.g. "Pathology report, 2026-08-20"
   - a test result: the test name and date, e.g. "EGFR mutation test, 2026-10-06"
   - a diagnosis field: "Diagnosis", "Stage" or "Histology"
   - a drug order: "Drug order"; prior therapy: "Prior treatment"
   - a resource not found in the chart, or while the chart loads: "Patient chart"

   The raw `resource · path` stays reachable only as a tooltip (`title`).
2. **Policy document title.** The "PA needed" proof and each rule's proof show the cited document's title from the registry (e.g. "Aetna participating provider precertification list"), never its ID. If the title is unknown, they show "Insurer document". The API adds `document_title` to `pa_citation` and `policy_citation`.
3. **No rule IDs on screen.** The "rule II.U.1-stage" line is removed. The hand-off blockers name a rule by its plain label (or its text, shortened to 80 characters) and its verdict words, e.g. "Keytruda: No EGFR, ALK, ROS1 or RET driver: Information missing". They never show a criterion ID or a raw status like `met_fda_stand_in`.
4. **Case name.** The case page title is the case's products and plan name, e.g. "carboplatin, pemetrexed, Keytruda · Aetna Commercial". Beside it is a short reference: "Ref" plus the case ID without `case-`, in upper case (`case-2dc9c694be5a` → "Ref 2DC9C694BE5A"). The queue's Case column shows the same reference. Links to a case (after a regimen change, after Simulate EHR order) read "Open the new case" / "Open the case", not the ID.
5. **Plan name.** The plan shows by its registry name ("Aetna Commercial") in the queue, case header, Coverage page and Simulate dialog. The API adds `plan_name` to queue items, case detail, coverage rows and scenarios. An unknown plan shows its ID, since that's all we know.
6. **Patient name.** The case header shows the chart's official patient name with Synthea's digit suffixes stripped, plus "(synthetic)", e.g. "Gabriel Turner (synthetic)". With no name, or while the chart loads, it shows "Synthetic patient". The patient ID no longer appears outside the developer tabs.
7. **Plain drug role and verification notes.** Role `target` shows "main drug" and `backbone` shows "regimen partner". "Why not verified" shows a plain reason: "the quoted chart text wasn't found in the patient's chart", "the quoted policy text wasn't found in the policy", or otherwise "the citation couldn't be checked". The raw note is in a tooltip.
8. **Plain Outbox.** The message kind shows "Document request" or "Care-team note" (else the kind in words). The status shows "Draft" or "Sent". The send button reads "Send (simulated)". The sender shows by name.
9. **Plain Audit trail, details folded.**
   - **Status changes:** they use the status words ("Needs documents → Checking"). The actor shows by name, with "Assistant" for `agent`.
   - **People's actions:** they use plain verbs (e.g. "approved the hand-off", "sent a message").
   - **Agent steps:** each has a plain name (e.g. `evaluate_criteria` → "Checked the policy rules"; unknown names → the name in words). The prompt, model, timing, inputs, output and retrieved chunk IDs are under a "Technical details" fold.
10. **No developer instructions.** The progress notice and the Coverage empty state no longer show commands or script paths. "Worker" becomes "the background service". "v1" and "golden case G13" leave the UI text.
11. **Backend notes without internal IDs.** A drug note no longer contains a plan ID, criteria file name or patient ID:
    - "no criteria policy covers aetna-commercial × X" → "no policy for this plan covers <product>"
    - a missing criteria file → "no reviewed rules are on file for <product>"
    - a criteria file that fails its check → "<product>'s rules file failed its integrity check"
    - unreviewed criteria → "<product>'s rules haven't been reviewed by a person yet"
    - a patient not found → "the patient's chart couldn't be found"
    - a dropped extra result → "the AI answered a rule that isn't on the reviewed list; that answer was ignored"

    The raw exception goes to a structured log line (no PHI).

*AC12–14 added 2026-12-01 at Maitri's request on PR #42: "yes fix the remaining IDs and drop the repeated drug name". The wording is Claude's proposal.*

12. **Plain halt reasons.** A case stopped for its insurance shows no payer or plan ID:
    - an unsupported insurer or plan → "this patient's insurance plan isn't supported yet"
    - a plan with no PA list → "there's no list yet of which drugs need PA under this plan"

    The payer and plan IDs go to a structured log line with the case ID (no PHI). The unsupported drug code reason keeps its HCPCS codes, since a coordinator uses those.
13. **Scenario names.** The Simulate EHR order dialog names scenarios in words, never by ID, both on the cards and in the custom-order patient list:
    - `demo-N` → "Demo case N"
    - `gN-…` → "Test case GN"
    - `spare-N` → "Spare patient N"
    - any other ID → its words without dashes
14. **No repeated drug name.** The drug notes from AC11 no longer name the drug, because the drug card and the header's "<product>: " label already do:
    - "no policy for this plan covers this drug"
    - "no reviewed rules are on file"
    - "the rules file failed its integrity check"
    - "the rules haven't been reviewed by a person yet"
    - "the rules review is incomplete: it needs both a reviewer and a date"
    - "none of the uses the policy covers matches this patient"
    - "more than one use the policy covers could match; a person must choose"

    A header line then reads e.g. "Keytruda: the rules haven't been reviewed by a person yet".

**Test cases** (frontend: Vitest with the recorded fixtures; backend: API tests against the test database, workflow tests with `FakeLlm`):
- each AC above
- edge cases:
  - AC12: neither halt reason contains the payer or plan ID, and the log line for the case carries them
  - AC13: no scenario ID is visible anywhere in the open dialog
  - AC14: no header reason contains the product name twice
  - a chart citation whose resource isn't in the chart → "Patient chart"
  - a DocumentReference with no type or date → "Clinical document"
  - a Patient with no `official` name → the first name entry; with no name at all → "Synthetic patient"
  - the chart fails to load → labels fall back and the case page still renders
  - a document ID missing from the registry → "Insurer document"
  - an unknown plan → its ID; a null plan → "—"
  - a case ID without the `case-` prefix → the reference is the whole ID in upper case
  - a step name not in the map → readable words, no underscores
  - a long criterion text in a blocker → cut to 80 characters with "…"
  - no visible text on the queue or case page (Order & chart and Logs tabs closed) matches `case-[0-9a-f]`, a UUID, `DocumentReference/`, `attachment.data` or a document ID such as `aetna-cpb-0890`

**Done when:** the tests pass and lint, typecheck and the end-to-end smoke test are clean.

**Depends on:** Task 21 (case screen), Task 22 (chart endpoint).

---

## Task 25 — Show the sent packet (`feat/30-sent-packet`)

*Added 2026-12-01 at Maitri's request. In the review-queue walkthrough she asked "where is the packet, what does it look like?" and chose "Add a 'Sent packet' view". Then: "start build task 25". Her choices: a new "Sent packet" tab, and all packets newest first. The rest is Claude's proposal.*

**User story:** As a **PA coordinator**, I want to see exactly what was sent to CoverMyMeds for a case, so that **I can answer the insurer's questions and trust that only verified evidence went out**.

**Business context:** on hand-off (and on each resubmit), `submit_case` builds the packet from verified facts and stores it in `submissions`, with the CoverMyMeds reference, the sender, the time and later the insurer's decision. No screen shows it today.

**Scope**
- **In:** a read-only `GET /cases/{id}/packets`; a "Sent packet" tab; the raw packet JSON in the Order & chart tab.
- **Out:** a preview before approving; any change to how the packet is built or sent; editing a packet.

**Acceptance criteria**
1. **API.** `GET /cases/{id}/packets` returns the case's sent packets, newest first. Each has `reference`, `submitted_by`, `submitted_at`, `decision` (null until the insurer decides), `decided_at` and `packet`.
   - Each `pa_citation` and `policy_citation` inside the packet gets `document_title` from the registry, as in Task 24 (null when unknown).
   - A case with no submissions returns `[]`; an unknown case returns 404.
2. **Tab.** The case page has a "Sent packet" tab beside Outbox and Audit trail.
   - With no packet yet, it says "Nothing sent yet", plus a line explaining that the packet appears after "Approve and hand off".
3. **One card per packet, newest first.** Each card shows:
   - the CoverMyMeds reference
   - who sent it, by name (Task 24's `useUserName`), and when
   - the insurer's decision in plain words ("Approved by insurer", "Denied by insurer", "Pended by insurer"), or "Waiting for the insurer's decision"
   - "First hand-off" or "Resubmission"; a resubmission shows its additional information
4. **What was sent, in plain words:**
   - the plan by name and the member ID
   - the diagnoses (ICD-10 code and name)
   - each drug with its product name, billing code (HCPCS) and dose, and whether PA was needed
   - each rule with its plain name and verdict words, matched to the case's results; the policy title, section and page; and each chart quote with its Task 24 chart label

   No internal IDs are visible, the same rule as Task 24: no patient ID, case ID, document ID, criterion ID, FHIR reference or field path.
5. **Raw JSON.** The Order & chart tab gets a "Sent packets (raw JSON)" block, one per packet, shown only when packets exist.

**Test cases** (API tests against the test database; Vitest with recorded fixtures):
- each AC above
- edge cases:
  - a case handed off, pended, then resubmitted: two packets, the resubmission first, with its additional information
  - the insurer's decision is shown on the packet it belongs to
  - a document missing from the registry gives `document_title: null`, shown as "Insurer document"
  - a packet rule with no matching case result (the case was re-checked later) is named by its policy text, not its ID
  - a drug that needs no PA (a regimen partner) is listed with "PA not needed" and no rules
  - the chart fails to load: chart labels fall back to "Patient chart" and the tab still renders
  - an unknown case gives 404, and the tab shows an error, not a blank
  - the developer-text sweep from Task 24 finds nothing in the open tab

**Done when:** the tests pass and lint, typecheck and the end-to-end smoke test are clean.

**Depends on:** Task 10 (hand-off and resubmit), Task 24 (plain labels).

---

## Task 36 — Fingerprint policy web pages by their text (`feat/32-policy-text-fingerprint`)

*Added 2026-12-01. Claude's README fresh-clone test found that the two Aetna HTML pages never download byte-identical: Aetna embeds an anti-bot script with a random path, while the policy text stays the same. Maitri chose "Fingerprint the page text" and then "All of 26–36". The details are Claude's proposal.*

**User story:** As a **new collaborator**, I want to download the public policy pages myself and have the registry accept them, so that **I can set up the project without asking Maitri for her copies**.

**Business context:** `registry/sync.py` (`_document_status`) and `ingest/ingest.py` compare the SHA-256 of the whole file with `data/sources.md`. For HTML that includes scripts that change on every download.

**Scope**
- **In:** one shared fingerprint function; the registry sync and the ingest use it; the HTML rows in `data/sources.md`; the README known-issue note.
- **Out:** PDF and XML documents (they keep the whole-file hash and were reproducible); criteria file hashes; how chunks are parsed.

**Acceptance criteria**
1. **One fingerprint function.** `document_fingerprint(path, format)` returns:
   - for `html`: the SHA-256 of the page's readable text. `script`, `style` and `noscript` elements are removed, then the text is extracted and its whitespace collapsed.
   - for any other format: the SHA-256 of the whole file, as today.
2. **Used everywhere a document hash is checked:** the registry sync's document status and the ingest's "changed since sync" check. They can't disagree.
3. **Scripts don't matter, text does.**
   - Two copies of a page that differ only in a `<script>` (its `src` or its body) get the same fingerprint.
   - A change to the visible policy text (one word) gives a different fingerprint, and the sync marks the document `hash_mismatch`.
4. **`data/sources.md`:** the HTML rows hold the new text fingerprint, and a note says that HTML rows are text fingerprints. The registry sync over Maitri's current files marks every document `current`.
5. **Fresh download works:** a fresh download of both Aetna pages has the same fingerprint as the recorded one. This is checked once by hand and noted in the journal, because unit tests don't call the internet.
6. **README:** the known-issue note about the two Aetna pages is removed. The PDF note stays.

**Test cases** (unit tests with small synthetic HTML files in `tmp_path`; registry sync tests against the test database):
- each AC above
- edge cases:
  - an empty HTML file has a stable fingerprint and gives no error
  - an HTML file with only scripts fingerprints the same as an empty page
  - whitespace-only differences (indentation, line breaks) give the same fingerprint
  - a missing file still gives the status `missing`
  - a PDF changed by one byte still gives `hash_mismatch` (whole-file hash unchanged)
  - non-UTF-8 bytes in HTML are read with replacement, as the parser does today, with no crash

**Done when:** the tests pass, lint and typecheck are clean, and the registry sync and ingest over the real `data/policies/` report every document `current`.

**Depends on:** Task 3 (registry and ingest).

---

## Tasks 26–35: specs written 2026-12-01

*Maitri: "All of 26–36", then "First write all the tasks user stories so they can be picked up by test author agent 1 by 1". Each spec quotes her choices (from the 2026-12-01 review-queue walkthrough and her popup answers). Everything else is Claude's proposal and is labelled as such. Branch names are suggestions; the number is the next free one when the task starts.*

**Build order and parallel tracks (from the handoff plan):**
- **Main session, in order (they change AI outcomes, so they stay sequential):** 26 → 27 → 28 → 29 → 32 → 33 → 35. Task 35 comes last because it also edits `evaluate_target_drug`. Then one live golden-set run covers 33 and 35 together, to stay within about 3 live runs per session.
- **Builder 2:** 30, then 31 (both change the Simulate dialog).
- **Last:** 34, once everything else is merged.
- *This changes the handoff plan, which had Builder 1 build 35 in parallel. The tech-lead's spec review found it would conflict with 26–33 in `evaluate.py`. This is Claude's proposal.*

---

## Task 26 — Conflicting test results force Unknown (`feat/NN-conflict-unknown`)

*Maitri chose "Force Unknown" for G08 (2026-12-01), and for which rules: "Any rule about it" (popup, 2026-12-01). The rest is Claude's proposal.*

**User story:** As a **PA coordinator**, I want a rule to show "A person needs to check" whenever the chart has test results that disagree about the biomarker it depends on, so that **the assistant never picks one result over the other for me**.

**Business context:** a biomarker is a gene or protein test result, such as EGFR, that decides whether a drug fits. `find_conflicts` (`app/domain/conflicts.py`) already detects disagreeing results, and the drug goes to human review. The model can still mark the rule itself "met" from the result that suits it, so the screen shows "Meets the rule" next to a conflict.

**Scope**
- **In:** a pure domain function that forces Unknown on the affected results; it is called from `evaluate_target_drug`; plain wording on the case screen.
- **Out:** detecting conflicts in free-text notes (a known limitation in `conflicts.py`); any change to how conflicts are detected; product rules decided by code (they use no biomarker).

**Acceptance criteria**
1. **Which rules.** A criterion or exclusion result becomes Unknown when the chart has a conflict for a biomarker and either:
   - the criterion's `evidence_needed` names that biomarker (`biomarker:EGFR`, including inside an `a|b` group), or
   - one of the result's chart citations is one of the conflicting Observations.
2. **What Unknown looks like.**
   - `status` is `unknown` and `verified` is false. This covers `met`, `met_fda_stand_in`, `not_met` and `missing_evidence` answers.
   - `verification_note` is `conflicting <MARKER> results in the chart` (e.g. `conflicting EGFR results in the chart`).
   - The model's `reasons` and its citations are kept, so a person can see what it claimed.
   - It runs after the cascade and verification, and before confidence and routing. Product-kind results are not touched.
3. **Only what the conflict touches.** Rules that neither name the biomarker nor cite a conflicting result keep their status. A conflict in a biomarker that none of the drug's rules use changes nothing (as today, `find_conflicts` is limited to the drug's markers).
4. **Routing and confidence.** The drug still goes to `NEEDS_HUMAN_REVIEW` with the conflict note, as today. Confidence is scored on the results after the change.
5. **Plain words, no Observation IDs on screen** (Claude's proposal):
   - `verificationReason` (`frontend/src/lib/format.ts`) shows the criterion's note as "the chart has results for EGFR that disagree".
   - The drug note (today `conflicting EGFR results: Observation/…, Observation/…`, `evaluate.py`) becomes "the chart has results for EGFR that disagree". This is the note the drug card and the case-header blockers show.
   - The Observation references stay in the audit step. A new `conflicting_results` WARNING log line records `case_id` and the marker, with no resource IDs.
6. **Lives in `app/domain/`** as a pure function (results + criteria markers + conflicts in, results out), so Task 34 has nothing to move.
7. **Eval: not a rejected citation.** The new note is added to `NOT_A_REJECTION` in `backend/evals/run.py`, so it isn't counted in `rejected_citations`. A test shows this.
8. **Golden set.** G08 already expects `II.U.1-drivers: unknown`; the expectation stays. G01 (the same patient without the conflict) is unchanged.
   - Known live risk: if the model cites the EGFR Observation for another rule (e.g. `II.U.1-stage`), AC1's second bullet makes that rule Unknown too, and G08's `met` expectations for it would fail. That's the intended fail-safe; the live golden run will show whether it happens.

**Test cases** (domain unit tests; workflow tests with `FakeLlm`; Vitest for the wording):
- each AC above
- the model answers "met" for the drivers rule on the G08 chart → Unknown with the conflict note
- edge cases:
  - the model answers `not_met` or `missing_evidence` on an affected rule → still Unknown
  - the model already answered `unknown` → stays Unknown; the note becomes the conflict note
  - an exclusion that names the biomarker → Unknown
  - a rule that cites a conflicting Observation but names a different biomarker → Unknown
  - a rule with an `EGFR|ALK` group where only ALK conflicts → Unknown
  - no conflict → every result unchanged (the function returns them as given)
  - a "mixed" single result ("exon 19 deletion detected; T790M not detected") counts as a conflict, as `find_conflicts` already treats it
  - an empty results list → empty list, no error
  - the forced Unknown is what the audit step and the saved results show
  - the drug card and the case header show no `Observation/` text (Task 24 sweep)

**Done when:** the tests pass, lint and typecheck are clean, and G08 passes with `FakeLlm` answering "met" for the drivers rule.

**Depends on:** Task 8 (criteria evaluation), Task 24 (plain wording).

---

## Task 27 — Product rules only for the ordered product (`feat/NN-ordered-product-rules`)

*Maitri chose "Only the ordered product's rule" (2026-12-01). For a preferred-product order she chose "Note, no rules" (popup, 2026-12-01). The rest is Claude's proposal.*

**User story:** As a **PA coordinator**, I want to see only the preferred-product rule written about the product that was ordered, so that **a Mvasi order doesn't list four "met" rules about Avastin, Jobevne, Vegzelma and Zirabev**.

**Business context:** a preferred product is the version of a drug the insurer wants used first (Mvasi, a biosimilar of Avastin). Every product rule in `data/criteria/` is written about non-preferred products (`applies_to_products`) and names the preferred ones (`preferred_products`). Today `_preferred_product_results` (`app/workflow/evaluate.py`) marks every rule that lists the ordered product as preferred "met, by code". The model is already asked only about rules whose `applies_to_products` include the ordered code.

**Scope**
- **In:**
  - remove the "met by code" results for rules about other products
  - add one plain note
  - update the golden expectations, and any existing tests that assert the old behaviour
  - update the PRD §9 G14 wording ("Preferred criterion met", `docs/01-prd.md`) to match Maitri's choice (proposed wording in the PR)
- **Out:** changes to the criteria files; how non-preferred orders are evaluated (unchanged).

**Acceptance criteria**
1. **Only the ordered product's rules.** A product rule appears on a drug, as a result, only when the ordered HCPCS code is in its `applies_to_products`. Those rules are evaluated as today.
2. **A preferred-product order gets a note, not rules.** When the ordered code is in some rule's `preferred_products` and in no rule's `applies_to_products`, the drug gets no product-rule results and one note: "<product> is the insurer's preferred product, so the preferred-product rules don't apply". The product name comes from the catalog (e.g. "Mvasi").
3. **A product no rule mentions** gets no product results and no note.
4. **Routing:** a preferred-product order is decided on its other criteria alone. G14 and G05 still reach `READY_FOR_REVIEW` (their stand-in criterion still needs the NCCN box). A test checks that their confidence, without the two removed "met" results, stays above Low; otherwise they would route to human review.
5. **Golden expectations updated** (expected outcomes written before any code, per CLAUDE.md):
   - G05 and G14: remove `PPC-intolerance` and `PPC-attestation`.
   - G07: remove the four `CPS-*` rules.
   - Each case's `notes:` is updated to say why.
   - G03 (Avastin, non-preferred) keeps its product rules.
6. **The packet and the screen** show no product rules for a preferred-product order; the note shows with the drug's other notes.

**Test cases** (workflow tests with `FakeLlm`; golden-set unit tests):
- each AC above
- edge cases:
  - UHC Mvasi order (G14): no `PPC-*` results, one note naming Mvasi
  - Aetna Mvasi order (G07): no `CPS-*` results, one note
  - UHC Avastin order (G03): both `PPC-*` rules evaluated as today
  - Aetna Avastin order: only `CPS-avastin` evaluated, not the Jobevne, Vegzelma or Zirabev rules
  - a code that is in one rule's `applies_to_products` and another rule's `preferred_products` (not in today's data): the `applies_to` rule is evaluated and no note is added
  - a criteria set with no product rules: no note
  - the note appears once per drug, however many rules name the product as preferred

**Done when:** the tests pass, lint and typecheck are clean, and G05, G07 and G14 pass their updated expectations with `FakeLlm`.

**Depends on:** Task 8.

---

## Task 28 — Decide PA for the known drugs when one code is unsupported (`feat/NN-unsupported-drug-pa`)

*Maitri chose "Decide PA for the known drugs" for G10 (2026-12-01), and "PA answers only" (popup, 2026-12-01): no criteria check while an unsupported drug is in the order. The rest is Claude's proposal.*

**User story:** As a **PA coordinator**, I want to see which of the drugs we know need PA even when the order includes a drug the assistant doesn't support, so that **I start the human review with part of the work done**.

**Business context:** `split_regimen` (`app/workflow/graph.py`) halts the case when any code isn't in the catalog (e.g. nivolumab, J9299), before `pa_requirements` runs. The case shows no drugs and no PA answers.

**Scope**
- **In:**
  - don't halt on unsupported codes
  - decide "PA needed?" for the supported drugs
  - list each unsupported code as a drug with an unknown PA answer
  - skip the criteria check
  - route to human review
  - update design §7 (`docs/02-design.md`), which says an unsupported drug halts straight to `finalize`
- **Out:** criteria checks for any drug in such an order; drift.

**Acceptance criteria**
1. **PA answers for the known drugs.** Each supported code gets its PA decision from the plan's PA list, with its citation, exactly as in a fully supported order.
2. **Each unsupported code is listed** once, as a drug row (Claude's proposal for the stored values):
   - `drug_id` is null, which needs a migration making `case_drugs.drug_id` nullable
   - `role` is `unsupported`
   - `hcpcs` is the code; the product name shown is the billing code ("J9299"), because the order event carries no product name
   - `pa_required` is null
   - `outcome` is `NEEDS_HUMAN_REVIEW`
   - the note is "this drug isn't supported yet, so no PA answer or rules check"

   A malformed code (e.g. "XYZ") isn't in the catalog either, so it's listed the same way. No separate check is added.
3. **No criteria check.** While any code is unsupported, no drug's criteria are evaluated and no model call is made.
   - A supported drug that needs PA gets `outcome: NEEDS_HUMAN_REVIEW` and the note "not checked: the order includes a drug that isn't supported".
   - A supported drug that needs no PA gets `NO_PA_REQUIRED`, as today.
4. **Case status** is `NEEDS_HUMAN_REVIEW`. The case header's blockers (from the `NEEDS_HUMAN_REVIEW` drugs' notes) name the unsupported drug in plain words, as Tasks 23 and 24 require, not as a raw list of codes.
5. **Audit:** the `split_regimen` step still records the unsupported codes, and the `pa_requirements` step records the decisions for the known drugs.
6. **No drafts** (document request or care-team note) are created for such a case.
7. **Golden set:** G10's expectation (J9045 and J9305 not needed, J9299 null, `NEEDS_HUMAN_REVIEW`) passes. Update its `notes:` if needed.

**Test cases** (workflow tests with `FakeLlm` that fail on any call; API and Vitest tests for the case screen):
- each AC above
- edge cases:
  - every code unsupported → only unsupported rows, still `NEEDS_HUMAN_REVIEW`, no PA list errors
  - the same unsupported code twice in the order → one row
  - an unsupported code plus a supported target drug that needs PA (e.g. J9299 + J9271) → J9271 shows "PA needed" with its citation and no criteria; no model call
  - lowercase or padded codes (" j9299 ") are normalised as today before the check
  - an unsupported code on a plan with no PA list → the plan halt wins, as today
  - a malformed code ("XYZ") → listed as an unsupported row, like any unknown code
  - the migration upgrades and downgrades on a database with existing case rows
  - the same order event sent twice → one case (idempotency unchanged)

**Done when:** the tests pass, lint and typecheck are clean, and G10 passes.

**Depends on:** Task 6 (PA decision), Task 23 (case header blockers).

---

## Task 29 — A missing attestation is "Information missing" (`feat/NN-attestation-missing`)

*Maitri chose "Information missing" for G03 (2026-12-01). Claude's rationale: asking for the statement is the more useful next step. Doing it with a code rule rather than a prompt change is Claude's proposal.*

**User story:** As a **PA coordinator**, I want a rule that needs a prescriber's statement to show "Information missing" when the chart has none, so that **the next step is to ask the prescriber for it, not to give up on the request**.

**Business context:** an attestation is a signed statement by the prescribing doctor (UHC `PPC-attestation`: the physician attests the intolerance wouldn't recur with the non-preferred product). Prompt v3 tells the model that an undocumented preferred-product rule is `not_met`, and `not_met_by_absence` lets that rest on no evidence. So a missing statement reads as "Doesn't meet".

**Scope**
- **In:** a domain rule applied after verification; the G03 expectation; plain wording.
- **Out:** prompt changes (so no golden rerun is needed for this task alone); other evidence types (an absent intolerance stays `not_met`, as G03 expects).

**Acceptance criteria**
1. **The rule.** A result whose criterion's `evidence_needed` is exactly `[prescriber_attestation]`, with status `not_met` and no chart citations (resting on absence), becomes `missing_evidence` with the verification note `no prescriber attestation found in the chart`.
2. **A documented refusal stays "Not met".** A `not_met` that cites chart evidence (e.g. a note that the physician declined to attest) is unchanged.
3. **Other answers unchanged:** `met`, `missing_evidence` and `unknown` are left as they are.
4. **Routing follows the existing rules.** On G03, `PPC-intolerance` is still `not_met`, so the drug and case stay `NOT_MET`. A case where the attestation was the only gap goes to `NEEDS_DOCS`, and its document request goes to internal staff (the prescriber is in the practice; `choose_recipient` already defaults to it).
5. **Golden set:** G03's `PPC-attestation` expectation changes from `not_met` to `missing_evidence`, written before the code.
6. **Plain words:** the case screen shows "Information missing" and `verificationReason` gives "no statement from the prescriber was found in the chart".
7. **Lives in `app/domain/`** as a pure function.

**Test cases** (domain unit tests; workflow tests with `FakeLlm`; Vitest for the wording):
- each AC above
- edge cases:
  - a criterion with `[prescriber_attestation, intolerance:preferred_product]` (two evidence types) → unchanged
  - an attestation rule answered `not_met` with a policy citation but no chart citation → `missing_evidence`
  - an attestation rule that is Unknown because its citation failed → stays Unknown
  - a case whose only unmet item is the attestation → `NEEDS_DOCS`, with one document request to internal staff. The fixture chart must have no outside-lab or referring-provider note, because with nothing cited `choose_recipient` scans the whole chart.
  - the G03 care-team note no longer lists the attestation as a "not met" reason

**Done when:** the tests pass, lint and typecheck are clean, and G03 passes its updated expectation with `FakeLlm`.

**Depends on:** Task 8, Task 9 (document requests).

---

## Task 30 — Custom order: choose the insurer, then its patients (`feat/NN-insurer-filter`)

*Maitri chose "Filter patients by insurer" (REVIEW_QUEUE 2c, 2026-12-01). How it works (insurer first, then only its patients, with no fake coverage data) is Claude's proposal.*

**User story:** As **a person running the demo**, I want to pick the insurer first in the custom order, so that **I can build an order for a specific payer without guessing which synthetic patient has it**.

**Business context:** in `SimulateOrderDialog.tsx`, the custom order lists every prepared patient with their insurer in the label. A patient's insurer comes from their synthetic coverage (`GET /simulation/scenarios` gives `payer` per patient).

**Scope**
- **In:** an insurer select before the patient select; the patient list filtered to that insurer; Randomise respects it.
- **Out:** changing any patient's coverage; adding patients; the regimen list (Task 31).

**Acceptance criteria**
1. **Insurer first.** The custom order shows an "Insurer" select. It lists each insurer that at least one prepared patient has, by name (`payerName`), sorted alphabetically by that name: Aetna, Medicare (CMS), UnitedHealthcare.
   - *Maitri decided 2026-12-01 (popup, during the build): the Cigna patient (G09, an unsupported insurer) is listed too, as "Cigna". The list reads Aetna, Cigna, Medicare (CMS), UnitedHealthcare.*
2. **Patients filtered.** The patient select is disabled until an insurer is chosen, then lists only that insurer's patients.
3. **Changing the insurer** clears a chosen patient who doesn't have the new insurer.
4. **Randomise** picks an insurer, then one of its patients, then a regimen. With an insurer already chosen, it keeps that insurer.
5. **Send** works as today (`patient_id` + codes); the request body doesn't change.
6. **Wording:** the help text becomes: "Choose an insurer, then one of its prepared patients (insurance comes from each patient's synthetic coverage) and a supported regimen. A random mix often lacks the evidence its policy needs, so it usually lands in Needs documents or Needs human review."

**Test cases** (Vitest with recorded scenarios):
- each AC above
- edge cases:
  - scenarios that fail to load → the error shows and the selects are disabled
  - an insurer with one patient → that patient is the only option
  - no scenarios → no insurers, Send disabled
  - Send stays disabled until insurer, patient and regimen are all chosen
  - the Task 24 developer-text sweep finds no payer IDs in the dialog: a case-sensitive check for `aetna`, `uhc` and `cms` as whole words, so "Aetna" passes

**Done when:** the tests pass, and lint, typecheck and the end-to-end smoke test are clean.

**Depends on:** Task 12 (Simulate dialog).

---

## Task 31 — `GET /simulation/regimens` from config (`feat/NN-regimens-endpoint`)

*Maitri chose "Add the endpoint" (REVIEW_QUEUE 2d, 2026-12-01). Design §12 lists it. Putting the regimens in `config/payers.yaml` is Claude's proposal.*

**User story:** As **someone maintaining the demo**, I want the custom-order regimens to come from config, so that **adding a regimen is a data change, not a code change**.

**Business context:** `SimulateOrderDialog.tsx` hard-codes four regimens (`REGIMENS`). `config/payers.yaml` has the drugs and products, but no regimens.

**Scope**
- **In:** a `regimens:` section in `config/payers.yaml`, validated when it's loaded; a read-only endpoint; the dialog uses it.
- **Out:** serving payer names (the `payerName` map in `format.ts` stays a known gap); new regimens beyond today's four.

**Acceptance criteria**
1. **Config.** `config/payers.yaml` gets `regimens:`, each with a `name` and `codes`, holding today's four regimens in today's order.
2. **Validated on load:**
   - every code must be a product in `drugs:`
   - names must be unique
   - a regimen must have at least one code, with no duplicate codes

   A bad entry fails loudly wherever the catalog is loaded (`load_catalog`: the API and worker startup, and the registry sync), with a message naming the regimen.
3. **Endpoint.** `GET /simulation/regimens` returns the regimens in config order: `name`, `codes`, and `products` (each `{hcpcs, name}` from the catalog). It is read-only and needs no acting user, like `/simulation/scenarios`.
4. **Dialog.** The custom order's regimen select uses the endpoint (a `useRegimens` hook). The hard-coded list is removed. While loading, the select is disabled; on error, an error shows.
5. **Design §12:** the row's "(to be built)" becomes the built description.

**Test cases** (API tests; config-validation unit tests; Vitest):
- each AC above
- edge cases:
  - an unknown code in config → load fails, naming the regimen and the code
  - a duplicate regimen name → load fails
  - an empty `codes` list → load fails
  - no `regimens:` section → the endpoint returns `[]` and the dialog says no regimens are set up
  - the endpoint fails → the dialog shows an error and Send stays disabled
  - Randomise (Task 30) picks from the served regimens

**Done when:** the tests pass, and lint, typecheck and the end-to-end smoke test are clean.

**Depends on:** Task 30 (same dialog, so built after it).

---

## Task 32 — Save the reason for every Unknown (`feat/NN-unknown-reasons`)

*Maitri chose follow-up "(a) only" in REVIEW_QUEUE 2m (2026-12-01): save the model's reason for every Unknown. Which places to fix is Claude's proposal.*

**User story:** As **whoever reads an eval run**, I want every Unknown result saved with why it was Unknown and what the model said, so that **a one-off failure like G05's can be explained afterwards**.

**Business context:** in the phase 04 run, G05's DSC-crc came back Unknown once and passed on the rerun. The golden results file (`evals/results/*.json`) keeps only each criterion's status (`DrugOutcome.criteria`), so the cause was lost. In the workflow, `_verify_item` drops the model's reasons when the criterion text isn't in any chunk.

**Scope**
- **In:** the eval results file; the workflow paths that create an Unknown without the model's reasons.
- **Out:** the case screen (it already shows the verification reason and the model's "Why"); the eval scorecard and its metrics.

**Acceptance criteria**
1. **Eval results file.** Each drug outcome gains `unknown_reasons: {criterion_id: {"note": <verification_note>, "model_reasons": <the model's reasons, or "">}}`, with one entry per Unknown criterion. Drugs with no Unknown get `{}`.
2. **The model's reasons are kept on every Unknown the workflow creates:**
   - the "criterion text not found in the chunks" path keeps the model's reasons when a verdict exists
   - the FDA stand-in adjustment keeps them (as today)
   - the conflict override (Task 26) keeps them
   - the "policy exception may apply" path keeps them
3. **No verdict at all** (parse failure, provider failure, model gave no result): `model_reasons` is "" and the note is the existing one ("parse failure" or "the model gave no result"). The provider-failure wording changes in Task 33, not here.
4. **The scorecard is unchanged:** same metrics, same pass/fail.
5. **No PHI concerns are added:** the results file already holds synthetic data only. Model reasons are capped at the existing 2000 characters.

**Test cases** (eval runner unit tests with `FakeLlm`; workflow tests):
- each AC above
- edge cases:
  - a model "unknown" answer → note "model reported unknown" and its reasons
  - a citation that fails verification → the failure note and the model's reasons
  - a criterion whose text isn't in any chunk, with a model verdict → the chunk note and the model's reasons
  - a parse failure → the parse note and `model_reasons: ""`
  - a case with no Unknown → every `unknown_reasons` is `{}`
  - the results JSON still loads as before for the fields that existed

**Done when:** the tests pass, lint and typecheck are clean, and a `FakeLlm` eval run writes `unknown_reasons`.

**Depends on:** Task 13 (eval runner); after Task 26.

---

## Task 33 — Small fixes: preferred drug named, timeout label, log lines (`feat/NN-small-fixes`)

*Maitri chose these in REVIEW_QUEUE 2i, 2g, 2l and 2h (2026-12-01): the preferred drug named in the note, a timeout not called "parse failure", log lines for refused actions (hand-off, resubmit, decision, resolve) and drift steps, and a recorded-mode startup line. Shared eval reason codes were not chosen. Claude's proposals: the wording, the reason codes, and covering every `ActionError` (including NCCN confirmation, outbox send and documents received).*

**User story:** As a **PA coordinator** and as **whoever runs the system**, I want the care-team note to name the preferred drug, a timeout to say so, and every refused action to leave a log line, so that **messages are actionable and problems are traceable**.

**Business context:**
- `ALTERNATIVES` (`app/workflow/drafts.py`) says "Consider the insurer's preferred product if one applies" without naming it, although the criteria file records it.
- `_verify_item` labels criteria "parse failure" after any failed model call, including a timeout.
- `ActionError`s are turned into HTTP errors with no log line.
- Nothing at startup shows that recorded-LLM mode (`PRIOR_AUTH_RECORDED_LLM`) is on.

**Scope**
- **In:** the four fixes below.
- **Out:** other log or message changes; the eval reason codes.

**Acceptance criteria**
1. **Preferred drug named.** When a drug is `NOT_MET` and one of its unmet product rules lists `preferred_products`, the care-team note's alternatives say "Consider the insurer's preferred product, Mvasi (Q5107), or request a peer-to-peer review with the insurer's medical director."
   - Names come from the catalog. Several products are joined with "or".
   - This applies to both the model-written note (tested through the `alternatives` value passed to the prompt, as the `FakeLlm` input) and the template fallback.
   - With no unmet product rule, the current sentence stays.
2. **Timeout label.**
   - A criterion left Unknown because the model call failed for a reason other than an unreadable answer (timeout, provider error, provider unavailable) gets the note "the model couldn't be reached", not "parse failure".
   - A real parse failure keeps "parse failure". A refused prompt (`prompt_refused`) keeps its current label.
   - `verificationReason` shows "the assistant couldn't reach the AI model".
   - The new note is added to `NOT_A_REJECTION` in `backend/evals/run.py`, so a timeout isn't counted as a rejected citation. A test shows this.
3. **Refused actions log.** Every `ActionError` writes one `action_refused` WARNING line with:
   - `case_id`, or `message_id` when the request names a message rather than a case (outbox send)
   - `action`
   - `reason_code` (snake case, e.g. `not_all_met_and_verified`, `wrong_status`, `unreviewed_criteria`)
   - `actor`

   This covers hand-off, resubmit, simulated decision, resolve, NCCN confirmation, outbox send and documents received. The line has no patient data, and `ActionError` carries the reason code.
4. **Drift steps log.** The drift check writes one `drift_checked` INFO line with `case_id`, `drift` (true/false) and a `reason_code` (`new_drug`, `product_code_change`, `plan_changed`, `stopped_only`, `covered`).
5. **Recorded-LLM startup line.** When recorded responses are configured, the API and the worker each log one `recorded_llm_mode_on` WARNING at startup with the recordings file name. Nothing is logged when it's off.

**Test cases** (unit and API tests with `FakeLlm` and captured structlog output):
- each AC above
- edge cases:
  - two preferred products → both named, in catalog order
  - a preferred product code missing from the catalog → the code alone, no crash
  - the template fallback (model fails) also names the preferred drug
  - a parse failure followed by a successful retry → no note at all
  - an unknown case ID on an action → `action_refused` with `reason_code: case_not_found`
  - no log line contains a patient ID, member ID or name (checked against the synthetic fixtures)
  - recorded mode off → no `recorded_llm_mode_on` line

**Done when:** the tests pass, and lint, typecheck and the end-to-end smoke test are clean.

**Depends on:** Task 9 (drafts), Task 10 (actions), Task 11 (drift); after Task 27 (product rules).

---

## Task 34 — Code-structure cleanup (`feat/43-code-cleanup`)

*Who decided what:*
- *Maitri chose "Add a cleanup task" (REVIEW_QUEUE 2l, 2026-12-01).*
- *The Sent packet label fix (AC4) was added at her choice on PR #46 (2026-12-01).*
- *Informational notes out of the case header (AC6): Maitri chose "Yes, add to Task 34" (popup, 2026-12-01).*
- *Drift alerts store no `drug_id` and keep their codes in a new `codes` field (AC3): Maitri chose "Empty drug_id + codes list" (popup, 2026-12-01).*
- *The rest is Claude's proposal, including the session-audit follow-ups folded in on 2026-12-01 (REVIEW_QUEUE item 2: the last three AC1 moves, AC5 and AC7) and which notes count as informational (AC6).*

**User story:** As **a developer joining the project**, I want business rules in `app/domain/` and SQL in `app/db/`, so that **I can find and test each rule in one place**.

**Business context:** the review found business rules in `app/workflow/`, raw SQL in `api/simulation.py`, `workflow/drift_check.py` and `workflow/factory.py`, and `drug_id` used with three meanings: the catalog ID, a product name in seeded rows, and HCPCS codes in drift alerts (`outbox.drug_id`).

**Scope**
- **In:**
  - the moves, helpers and the rename below, with no behaviour change
  - two small behaviour fixes (AC4, AC6)
- **Out:** new features; prompt or retrieval changes.

**Acceptance criteria**
1. **Rules move to `app/domain/`** as pure functions:
   - the FDA stand-in adjustment (`_adjust_stand_in`, `workflow/evaluate.py`)
   - "criterion text in no chunk → Unknown, keeping the model's reasons" (`_verify_item`)
   - case confidence (`_case_confidence`, `workflow/graph.py`)
   - "PA needed but no criteria → review" (`evaluate_criteria` node)
   - "plan changed → drift" (`workflow/drift_check.py`)
   - which preferred products the care-team note names (`alternatives`, `workflow/drafts.py`)
   - the unsupported-code outcome loop (`pa_answers_only` node)
   - the provider-failure label (`_missing_note`)

   The preferred-product note rule (Task 27) is already in the domain (`CriteriaSet.preferred_product_note`), so it's dropped from this list. Each move keeps its tests green, and each rule gets a direct unit test where it now lives.
2. **SQL moves to `app/db/`** from `api/simulation.py`, `workflow/drift_check.py` and `workflow/factory.py`. A test checks that no module in `app/api/` or `app/workflow/` calls SQLAlchemy `text(`.
3. **`drug_id` means the catalog drug ID everywhere,** or null where no single catalog drug applies:
   - an unsupported code's row (Task 28): null, as today
   - seeded rows (`case_drugs`, role `seeded`): the catalog ID looked up from the code, not the lower-cased product name
   - drift alerts (`outbox`, kind `drift_alert`): null, with the codes the alert is about in a new `codes` list field (the added codes; for a plan change, every code of the new order, as stored today); other outbox rows keep their drug ID and an empty `codes`

   An Alembic migration converts existing rows, and its downgrade restores them. The design doc says what `drug_id` means.
4. **Sent packet label.** `GET /cases/{id}/packets` adds `kind` to every packet criterion, looked up from the criteria files, without changing the stored packet. The tab uses it when a rule is no longer on the case, so an unmet exclusion shows "Doesn't apply", not "Doesn't meet".
5. **Small helpers:**
   - one `Catalog.products_by_code()`, used wherever code builds that map today
   - the eval imports the verification-note texts from where they're defined, instead of copying them
   - the action refusal reason codes are typed as a `Literal`
6. **Informational notes stay out of the case header.** A note that only informs (the preferred-product note, Task 27) stays on its drug's card and in the audit transition, but isn't listed as a reason for review in the case header, even when that drug goes to human review.
7. **UI fixture:** `frontend/src/test/fixtures/case-after-drift.json` is re-recorded (it still shows Mvasi with "met by code" results the backend can no longer produce), and the caution tests that used it point at G03 Avastin instead.
8. **Nothing else changes:**
   - the full backend and frontend suites pass unchanged, apart from tests moved with their code and the new tests for AC3–AC7
   - the end-to-end test passes
   - a `FakeLlm` golden run gives the same outcomes as before the task

**Test cases:**
- each AC above
- edge cases:
  - the migration on a database with seeded rows, drift alerts and normal rows; downgrade restores them
  - a seeded code the catalog doesn't know → `drug_id` null, never a product name
  - a packet criterion whose criteria file is gone → no `kind`, and the tab falls back to ordinary wording as today
  - the "no `text(` outside `app/db/`" check fails if one is added back (the test's own fixture shows it)
  - a drug in human review with only the preferred-product note → that note isn't in the header; a blocker note on the same drug still is

**Done when:** the tests pass, lint and typecheck are clean, and the `FakeLlm` golden outcomes are identical.

**Depends on:** all of Tasks 25–33, 35 and 36 merged (done 2026-12-01).

---

## Task 35 — Policy ingest: rejoin split words; warn on a policy version change (`feat/NN-ingest-version-checks`)

*Maitri chose both reviewer follow-ups (REVIEW_QUEUE item 2, 2026-12-01). For a version change she chose "Warn only" (popup, 2026-12-01). The rest is Claude's proposal: the hyphen rule, the note wording, the audit step, the coverage-screen marker and the config key.*

**User story:** As a **PA coordinator**, I want policy quotes to read as the policy does and to be told when a policy has changed since its rules were reviewed, so that **citations match the policy text and I know when to double-check**.

**Business context:**
- PDF text keeps words split across lines ("treat-" / "ment"), so chunks and quotes contain "treat- ment".
- Each criteria file records the `policy_version` it was reviewed against. The registry records each document's current version (from `data/sources.md`). Nothing compares them.

**Scope**
- **In:**
  - the PDF parser
  - re-ingest
  - a version comparison
  - a warning note on the drug and the coverage screen
- **Out:** HTML and XML parsing; blocking or re-routing a case on a version change (Maitri chose warn only); automatic re-review.

**Acceptance criteria**
1. **Split words rejoined (PDF only).** Before chunking, two lines are **joined** when the first ends in a letter or digit followed directly by "-", and the next body line starts with a letter. Whether the hyphen stays:
   - **Dropped** when the character before the hyphen is a lowercase letter, the next line starts with a lowercase letter, the word before the hyphen isn't a listed prefix, **and the joined word appears unhyphenated elsewhere in the same document**: "treat-" + "ment" → "treatment" when "treatment" is written elsewhere in the document.
     - *Maitri decided 2026-12-01 (popup, "Drop only if word seen") after the reviewer found the first rule damaged real text: "ustekinumab-" + "aauz" → "ustekinumabaauz", "life-" + "threatening" → "lifethreatening", and two links. Those now keep the hyphen ("ustekinumab-aauz", "life-threatening"), because the joined word appears nowhere else in their documents.*
     - A word is "elsewhere in the document" when it appears as a whole word (case-insensitive) in the document's text outside this split (Claude's proposal for the detail); a hyphen ends a word, so "treatment" inside "pre-treatment" counts, but inside "pretreatment" it doesn't.
   - **Kept** in every other joined case:
     - the joined word appears nowhere else in the document: "bevacizumab-" + "awwb" → "bevacizumab-awwb"; "life-" + "threatening" → "life-threatening"; a split link keeps its hyphen
     - after a listed prefix: "non-" + "small" → "non-small"
     - after an uppercase letter: "PD-" + "L1" → "PD-L1"
     - after a digit: "HER2-" + "positive" → "HER2-positive"
   - The prefix list is config key `ingest.hyphen_keep_prefixes`, starting with `non`, `first`, `second`, `third`, `anti`.
   - **Not joined:** a spaced dash (" - "), or a next line that is blank or starts with a digit or a symbol.
   - **Across a page break:** after the running header and footer are removed, a hyphenated last line joins the first body line of the next page.
2. **Re-ingest:** the real documents are re-ingested. The registry sync still verifies every criterion's text in its chunks, and if any reviewed criterion's text no longer matches, that's reported, not hidden.
3. **Version check.** When a case cites a criteria file's own policy document, and that document's registry version differs from the file's `policy_version`:
   - the drug gets the note "the policy has changed since its rules were reviewed (reviewed: <old>; now: <new>)"
   - the case continues as normal
   - an audit step and a `policy_version_changed` WARNING log line record it
4. **Coverage screen:** the registry coverage matrix (`GET /registry/coverage` and its screen) marks a plan × drug whose rules were reviewed against a different version.
5. **Only the criteria file's own policy is compared.** FDA labels and program summaries cited from it have their own versions, and they aren't compared to `policy_version`.
6. **No false warnings on today's data.**
   - Versions are compared after collapsing whitespace, with no other normalisation.
   - The aetna-cpb-0890 HTML row in `data/sources.md` has the remark "(same version as the PDF)" inside its version cell. That remark moves to the note above the table (a data edit), so the version reads exactly as the criteria files record it. It doesn't go in the Document cell, which is the document's title on screen.
   - A test runs the comparison over today's registry and criteria files and finds no mismatch.
7. **Golden rerun:** retrieval changes, so per CLAUDE.md the golden set is rerun live. It's one run after this task, covering Task 33 too. The scores go in the journal.

**Test cases** (parser unit tests with a synthetic PDF from `tests.fixtures.pdf.make_pdf`; registry and workflow tests against the test database):
- each AC above
- edge cases:
  - "PD-" / "L1" → "PD-L1"
  - "non-" / "small" → "non-small"
  - "HER2-" / "positive" → "HER2-positive"
  - "treat-" at the end of a page, then a running header, then "ment" on the next page → "treatment" (with "treatment" written elsewhere in the document)
  - a line ending in " - " (a spaced dash) → not joined
  - a line ending in "-" followed by a blank line → not joined
  - a line ending in "-" followed by a line starting with "(" or a digit → not joined
  - versions equal → no note
  - the document has no registry version → no note, plus one log line
  - whitespace-only differences between versions → treated as equal

**Done when:** the tests pass, lint and typecheck are clean, the registry sync over the real files reports every document `current` with every criterion found, and the live golden rerun is recorded.

**Depends on:** Task 3 (ingest), Task 36 (fingerprint; same registry code), and Task 33 (it also edits `evaluate_target_drug`), so it's built after both merge.

---

## To do: proposed, not started (added 2026-11-30 at Maitri's request)

Maitri asked to put these on the to-do list ("Can you add this and speed cascade to todo list"). Neither is approved to build yet. Each becomes a full task (ACs, tests first, reviewer, tech-lead, its own PR) when she says go.

### Proposed Task 18: edit a drafted message before sending
*On hold: Maitri chose "Neither for now" for Tasks 18 and 20 (2026-12-01).*
- **Why:** drafts are saved "unsent for review" (Task 8 AC6), but the coordinator can only send them (Task 10 AC4), not fix them first.
- **Proposal:** an **Edit** button on draft messages in the Outbox, for the subject and body. Saving keeps the original AI text, and the audit trail records who edited it and when. Sent messages can't be edited, and a blank message is refused.
- **Size:** about 1½–2 h; backend (a save-edit endpoint and an audit record) plus UI. No change to the AI or case logic.

### Proposed Task 19: speed cascade (fast model, careful re-check where it matters)
*Promoted 2026-11-30: Maitri said go; it is now the full Task 19 above.*
- **Why:** with the model's thinking off, cases took 6 s instead of 89 s, but G12 came out wrongly *Ready for review* and G02 *Not met* (docs/04-test-report.md, 17:21 UTC experiment).
- **Proposal:** run every criterion with the fast setting first. Then code re-checks, with thinking on, one criterion per call and in parallel, only the risky answers:
  - **Rule A:** an exclusion cleared ("doesn't apply") when the chart holds related history, such as prior therapy or progression
  - **Rule B:** a "not met" when the chart has no result for the test the criterion needs, which should be *missing evidence* instead
  - **Rule C:** Unknown, parse failure or low confidence
- **Behind a config switch, off by default.** Adopted only if a live golden run matches or beats the thinking-on scores.
- **Size:** about 2–3 h plus one live golden run.

## To do: from the review-queue walkthrough (added 2026-12-01)

Maitri answered every open REVIEW_QUEUE item on 2026-12-01 ("Ask me one by one everything that is left in review queue"). These are the items she chose to add. On 2026-12-01 she approved building all of them ("All of 26–36"). Each is now a full task (ACs, tests first, reviewer, tech-lead, its own PR). The numbering continues after Task 24. Task 20 (a care-team note after an insurer denial) was proposed in PR #35, which Maitri closed; it isn't in this file.

### Task 25: promoted 2026-12-01, now the full Task 25 above the to-do list.

### Tasks 26–35: promoted 2026-12-01, now full specs above the to-do list ("Tasks 26–35: specs written 2026-12-01").

### Task 36: promoted 2026-12-01, now the full Task 36 above the to-do list.
