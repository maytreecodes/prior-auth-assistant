# 02 — Design: Prior-Auth Agent

| | |
|---|---|
| Phase | `02-design`, **approved by Maitri on 2026-11-29**, including the items labelled "Proposal" |
| Owner (decisions) | Maitri |
| Author | Claude, drafted from Maitri's design-interview answers on 2026-11-29 |
| Inputs | [01-prd.md](01-prd.md) (approved), the public sources in [data/sources.md](../data/sources.md) |

Labels used in this doc:
- **Decided** marks a decision Maitri stated in the design interview.
- **Proposal** marks a detail Claude added to make the design complete. Proposals become decisions when the design is approved.

---

## 1. Summary

A Python backend runs a **LangGraph workflow** for each EHR order event. The workflow:
1. checks eligibility (mocked)
2. decides **per drug** whether PA is needed, from each plan's real PA list
3. evaluates every policy criterion against a synthetic **FHIR** chart, using a **reviewed, checked list of criteria** plus RAG for verbatim policy quotes
4. branches into one of the PRD paths

Every AI answer is parsed against a schema and every citation is **verified by code**. Anything uncertain goes to human review. A React UI gives the PA coordinator a work queue, case detail, actions, an outbox and an audit trail.

AI calls go to **free open-source models**: NVIDIA NIM first, OpenRouter as the backup, Ollama on the laptop as the fallback. Every outside system sits behind a port with a `Mock*` adapter.

## 2. Key decisions

| # | Topic | Decision | Status |
|---|---|---|---|
| D1 | Stack | **Python + FastAPI** backend; **Postgres + pgvector in Docker**; **React + TypeScript + Vite + Tailwind + shadcn/ui** frontend | Decided (Option B; no Java needed) |
| D2 | Agent shape | **Workflow**: code runs fixed steps and calls the LLM only for criterion evaluation and drafting | Decided |
| D3 | Orchestration | **LangGraph for orchestration only**, with business logic in plain typed functions. LLM calls go through our own port, **not LangChain model wrappers**. Our case tables are the official record. **No checkpointer** (updated 2026-12-01, approved by Maitri): a crashed job simply re-runs from the event. Human approvals are UI actions, not graph interrupts. Exact versions are pinned and **LangSmith is off**. | Decided |
| D4 | Policy knowledge | **Checked criteria list** (extracted by the `policy-analyst`, reviewed by Maitri) **plus RAG for verbatim quotes** | Decided |
| D5 | Criteria format | **One YAML file per policy** in `data/criteria/`. Files without `reviewed_by` are refused at runtime. | Decided |
| D6 | LLM providers | **NVIDIA NIM primary, OpenRouter backup, Ollama fallback**, all through one OpenAI-compatible adapter. The model per provider is set in config and chosen by golden-set score. | Decided |
| D7 | Embeddings | **Local open-source embedding model** on the CPU, stored in pgvector, combined with Postgres full-text (keyword) search | Decided |
| D8 | Background work | **Postgres job table + one worker process**, with a unique key on the EHR event ID for idempotency. No Redis or Celery. | Decided |
| D9 | Identity | **"Acting as" picker** with demo users. Every human action records the selected user. No login. | Decided |
| D10 | Citation checks | **Strict.** The quote must appear (after normalising whitespace and case) in the cited policy chunks or FHIR resource, and the cited IDs must exist. Otherwise the result is **Unknown**. A policy citation names 1–3 consecutive chunks of one section, and its quote is checked against their joined text (Maitri's PR #12 decision, option (i), 2026-11-30). Code chooses the chunks, preferring the criterion's own section; the citation's document and page are checked against them, and its section label comes from the reviewed criterion, not a chunk heading (Maitri, 2026-11-30, PR #13). A criterion whose text is in none of its document's chunks is Unknown (Claude's rule, Task 8; Proposal, REVIEW_QUEUE 2j). | Decided |
| D11 | Patients | Synthea **100-patient FHIR R4 sample** download, about 15 trimmed patients plus a scripted overlay committed; the raw download is gitignored | Decided |
| D12 | Database host | **Docker**, memory capped at about 4 GB through `.wslconfig`. Fallbacks: Podman, then native Postgres. | Decided |
| D13 | Delivery (decided 2026-11-29, at build start) | **Stacked feature PRs**, one per feature: `feat/00-guardrails` → `main`, then `feat/01-…` → `feat/00-…`, and so on. Claude pushes `feat/*` and opens PRs labelled "Opened by Claude Code on Maitri's behalf". **Only Maitri merges**, bottom-up, with merge commits. **GitHub Actions CI** runs lint, typecheck and unit tests on every PR. | Decided |
| D14 | Unreviewed-criteria demo switch (decided 2026-11-29, Maitri's choice "1b") | `DEMO_ALLOW_UNREVIEWED_CRITERIA` env var, **default `false`**. When `true`: a red "UNREVIEWED CRITERIA — DEMO ONLY" banner on every screen, affected cases and audit steps are tagged `unreviewed_criteria`, and **handoff is blocked** for any case that used unreviewed criteria (Claude's proposed safeguard). Must be removed before production. | Decided (handoff block: Proposal) |

## 3. Architecture

```mermaid
flowchart LR
  subgraph UI["React UI (Vite)"]
    Q[Work queue] --> CD[Case detail<br/>criteria · citations · confidence<br/>tabs: Outbox, Audit trail]
    SIM[Simulate EHR order /<br/>Simulate insurer decision]
    ACT["Acting as" picker]
  end

  subgraph API["FastAPI (api/)"]
    R[REST endpoints] --> J[(jobs table)]
  end

  subgraph W["Worker (worker/)"]
    G[LangGraph case workflow] --> BL[Business logic<br/>plain typed functions]
  end

  subgraph Ports["Ports → adapters"]
    EHR[EHR + chart<br/>MockEhr: FHIR files]
    ELIG[Eligibility<br/>MockEligibility]
    PAL[PA requirement lists<br/>YAML from public lists]
    POL[Policy source + RAG<br/>pgvector + full-text]
    CRIT[Criteria store<br/>reviewed YAML]
    LLM[LLM<br/>OpenAI-compatible: NIM → OpenRouter → Ollama]
    EMB[Embeddings<br/>local model]
    SUB[PA submission<br/>MockCoverMyMeds]
    NOTE[Notifications<br/>MockNotifier → outbox]
  end

  DB[(Postgres + pgvector:<br/>cases, transitions, results,<br/>audit, outbox, chunks)]

  UI <--> R
  J --> G
  BL --> Ports
  BL --> DB
  R --> DB
```

**Process layout:** three processes, started together:
- `api`: FastAPI. Receives events and user actions and serves the UI's data.
- `worker`: picks jobs from the jobs table and runs the LangGraph workflow.
- `web`: the Vite dev server for the React UI.

Postgres runs in Docker.

## 4. Repository layout (Proposal)

```
backend/
  pyproject.toml            # uv-managed, versions pinned
  app/
    api/                    # FastAPI routers, request/response schemas
    worker/                 # job polling loop
    workflow/               # LangGraph graph definition only (nodes call domain/)
    domain/                 # business logic: pa_requirements, criteria_eval, citations,
                            #   confidence, drift, state_machine, packet
    ports/                  # interfaces (Protocol classes)
    adapters/               # Mock* adapters + real adapters (llm/, embeddings/, rag/)
    db/                     # SQLAlchemy models, Alembic migrations
    config.py               # loads config/*.yaml + env vars
  tests/                    # unit tests (one per task), integration tests
frontend/                   # React + TS + Vite + Tailwind + shadcn/ui
  e2e/                      # Playwright end-to-end smoke test
logs/                       # app.jsonl rotating log file (gitignored)
config/
  settings.yaml             # thresholds, model names, provider order, auto_submit: false
  payers.yaml               # supported payers, plan types, drugs, HCPCS map, custom-order regimens
  criteria-labels.yaml      # plain rule names shown on the case screen (display only; API field `plain_label`, Task 21)
prompts/                    # versioned prompt files, e.g. criterion_eval.v1.md
data/
  policies/                 # source documents (gitignored)
  sources.md                # source register: URL, retrieval date, SHA-256
  criteria/                 # reviewed criteria YAML (committed)
  pa-requirements/          # per-plan PA requirement YAML with citations (committed)
  fda-labels/               # FDA label excerpts for the NCCN stand-in (committed)
  patients/
    raw/                    # Synthea 100-patient download (gitignored)
    base/                   # ~15 trimmed Synthea bundles (committed)
    overlays/               # per-case overlay YAML (committed)
    build/                  # generated final bundles (committed, reproducible)
  seeds/                    # seeded approvals, e.g. the drift case
evals/
  golden/                   # 15 golden cases (G1–G15) with expected outcomes
  run.py                    # eval runner
  results/                  # per-run JSON results
scripts/                    # ingest_policies.py, build_patients.py, …
docker-compose.yml
.env.example
```

## 5. Ports and adapters

Each outside system is a Python `Protocol` in `app/ports/`. Business logic depends only on these interfaces, so swapping an adapter never touches business logic.

| Port | Prototype adapter | Production adapter |
|---|---|---|
| `EhrEventSource` | `MockEhr`: the "Simulate EHR order" endpoint, which posts a treatment-plan event | iKnowMed / FHIR subscription or HL7 feed |
| `ChartRepository` | `MockChart`: reads `data/patients/build/*.json` FHIR bundles | FHIR R4 API (mCODE profiles) |
| `EligibilityService` | `MockEligibility`: reads the patient's FHIR `Coverage` and returns payer, plan type and **plan-in-program flag** | X12 270/271 via a clearinghouse |
| `PaRequirementSource` | `FilePaRequirements`: `data/pa-requirements/*.yaml` | Payer APIs (Da Vinci CRD-style) or a clearinghouse |
| `CriteriaStore` | `FileCriteriaStore`: reviewed YAML in `data/criteria/` | Same, plus a review UI and versioning service |
| `PolicyRetriever` | `PgPolicyRetriever`: pgvector + full-text over chunked policies | Same, plus policy-change monitoring |
| `LlmClient` | `OpenAICompatibleLlm`: NIM → OpenRouter → Ollama | Any BAA-covered provider, or self-hosted NIM |
| `Embedder` | `LocalEmbedder`: a small open-source model on the CPU | Same, or a hosted embedding API under a BAA |
| `PaSubmission` | `MockCoverMyMeds`: accepts the packet, returns a reference number; decisions come from "Simulate insurer decision" | CoverMyMeds handoff and status |
| `Notifier` | `MockNotifier`: writes to the outbox table | Secure messaging / fax / EHR inbox |
| `MedicareCoverage` (Could) | `ConfigMedicareRule` | CMS Coverage API (FR-17) |

## 6. Data and knowledge

### 6.1 Policy documents and the source register

The source documents live in `data/policies/`, which is gitignored. The **source register moves to [data/sources.md](../data/sources.md)** (committed). It lists every document's URL, retrieval date and SHA-256 hash, and is updated whenever a document is added. It is also loaded into the `policy_documents` table (§11), so the app can query it.

Added in design:
- the CMS PA initiatives page and the CMS outpatient PA list (retrieved 2026-11-29)
- confirmation that the UHC policy URL serves the same file

During the build (Proposal), two more are added:
- the **Aetna CPB 0890 HTML** page, replacing the image-only PDF as the source of record
- **FDA labels** (DailyMed) for pembrolizumab and bevacizumab

### 6.2 Ingestion and RAG (Proposal for the details)

1. `scripts/ingest_policies.py` parses each document: PDF text for the UHC policy and the Aetna precert list, HTML for the Aetna CPBs, the UHC PA page and the CMS page.
2. It splits each document **by section heading**, keeping page numbers where the source has them. Each chunk gets a stable ID: `doc_id#section#page#n`.
3. It stores each chunk with its document version and "as of" date, a local-model **embedding** (pgvector), and a **full-text index** (Postgres `tsvector`).
4. **Hybrid search:** vector similarity plus keyword match, merged by rank. Keyword search matters because policy text is full of exact codes like "J9271" and "MSI-H".

**At runtime, RAG has three jobs:**
- **(a)** fetch the verbatim text of each criterion's cited section, for display and for the citation check
- **(b)** find relevant text when a question has no criterion on the list (golden case G7), so the agent can answer "Not found in the policy"
- **(c)** help the `policy-analyst` while it extracts criteria

RAG never adds new criteria at runtime.

### 6.3 Criteria files (`data/criteria/*.yaml`)

```yaml
policy_id: aetna-cpb-0890
payer: aetna
plan_types: [commercial]
drug: pembrolizumab
hcpcs: [J9271]                 # Keytruda Qlex (J9277) has its own file, drug pembrolizumab-qlex
policy_version: "Last review 10/27/2026"
as_of: 2026-11-28
source_url: https://www.aetna.com/cpb/medical/data/800_899/0890.html
reviewed_by: null              # human sign-off: Maitri sets this after checking each criterion; runtime refuses the file while null
reviewed_on: null
indications:
  - id: nsclc-nonsquamous-combo
    applies_when: {cancer: nsclc, histology: nonsquamous, regimen_includes: [pemetrexed, platinum]}
    criteria:
      - id: II.U.1.c
        text: "...used in combination with pemetrexed and either carboplatin or cisplatin for nonsquamous cell histology"
        section: "II. Criteria for Initial Approval, U.1.c"
        page: 11
        evidence_needed: [histology, regimen]
      - id: II.U.1-drivers
        text: "...no EGFR exon 19 deletions or exon 21 L858R mutations or ALK, RET or ROS1 gene fusions (unless testing is not feasible...)"
        section: "II.U.1"
        page: 11
        evidence_needed: [biomarker:EGFR, biomarker:ALK, biomarker:RET, biomarker:ROS1]
exclusions:
  - id: I.B
    text: "...disease progression while on PD-1 or PD-L1 inhibitor therapy..."
    evidence_needed: [prior_therapy]
```

**Demo switch (D14):** with `DEMO_ALLOW_UNREVIEWED_CRITERIA=true`, `FileCriteriaStore` loads unreviewed files instead of refusing them, and marks every result from them `unreviewed_criteria: true`. The UI then shows the red banner, and `approve-handoff` is refused for those cases.

For UHC, the diagnosis criterion is marked `defers_to: nccn` and carries an `fda_label_ref`. This produces the **"Met (FDA-label stand-in)"** result (PRD FR-4a).

**Added 2026-11-30 (Maitri's criteria review, PR #9):**
- **One file per product family.** Keytruda Qlex (J9277) is its own catalog drug, `pembrolizumab-qlex`, so its files (`aetna-cpb-0890--pembrolizumab-qlex.yaml`, `uhc-oncology-medication--pembrolizumab-qlex.yaml`) cite the sections and FDA label for the product actually ordered. File naming and loading are unchanged.
- **Optional criterion fields:**
  - `document`: the criterion quotes a catalog document other than the file's `policy_id` (e.g. Aetna's preferred products, quoted from the Aetna Commercial Clinical Program Summary). Quote checks and citations use it.
  - `human_review_if`: a verbatim policy exception (e.g. "unless testing is not feasible due to insufficient tissue"). If the chart shows it, the criterion is Unknown and the case goes to human review. Quote-checked like `text`.
  - `caution`: a reviewer's note shown with the result (e.g. "a patient already on therapy may be treated differently"). Not a policy quote, so not quote-checked.
- **Who may be cited.** A criterion's `document` must be the same payer's `criteria_policy` or `preferred_drug_list`; the registry sync refuses anything else (`refused_invalid_citation`). FDA labels are cited only through `fda_label_ref`, so a stand-in can never look like payer policy.
- **Citation metadata comes from the cited document.** A citation shows the version, URL and retrieval date of the document it quotes (its `policy_documents` row, from `data/sources.md`), never the criteria file's header, which describes the file's own policy.

### 6.4 PA requirement lists (`data/pa-requirements/*.yaml`)

One file per payer and plan type. Each row gives the HCPCS code, whether PA is required, and a citation to the public list (document, section and quote). Examples:
- **Aetna:** `J9271` → required ("PD1/PDL1 drugs"); `J9045` carboplatin → not listed, so "No PA needed (not on Aetna precert list, updated 12/01/2026)".
- **UHC:** a range rule, `J9000–J9999` and `Q-codes` → required, plus `J0640` by name. It also carries a **`bundle: regimen`** flag so UHC drugs are submitted as one regimen request.
- **Traditional Medicare:** no codes on any CMS PA program list. Cites the CMS PA initiatives page, with **Medium confidence** because it is a citation of absence.

### 6.5 Synthetic patients

1. `scripts/build_patients.py` selects about 15 adults from the Synthea 100-patient FHIR R4 sample. It skips anyone with a conflicting history, such as another cancer.
2. It applies one **overlay YAML** per case. The overlay **replaces** `Coverage` with the case's plan and adds the details the scenario needs:
   - `Condition` (ICD-10 C34.x lung / C18–C20 colorectal, with stage)
   - biomarker `Observation`s
   - the treatment-plan `MedicationRequest`s
   - `DocumentReference` notes, such as an intolerance note or a pending outside-lab note
   - for G12, prior-therapy `MedicationStatement`s
3. It writes the final bundles to `data/patients/build/`.

The same inputs always produce the same output. The 2-hour time box applies; the fallback is hand-written FHIR JSON, noted in the journal.

**Chart citations** use `ResourceType/id` plus the field path and a verbatim value, e.g. `Observation/egfr-1 · valueCodeableConcept.text · "EGFR mutation not detected"`.

## 7. The case workflow (LangGraph)

```mermaid
stateDiagram-v2
  [*] --> load_chart
  load_chart --> eligibility
  eligibility --> split_regimen
  split_regimen --> pa_requirements
  pa_requirements --> no_pa: no drug needs PA
  pa_requirements --> evaluate_criteria: ≥1 drug needs PA
  pa_requirements --> pa_answers_only: an unsupported code in the order
  evaluate_criteria --> drafts
  no_pa --> finalize
  pa_answers_only --> finalize
  drafts --> finalize
  finalize --> [*]
```

*(Updated 2026-12-01 to match the build; Maitri approved the change: "Accept, update the design doc".)* The graph has fewer nodes than first designed. Citation checks, confidence scoring and routing run as plain functions **inside** `evaluate_criteria`. `drafts` writes the document request (NEEDS_DOCS) or the care-team note (NOT_MET). Any step that halts (unsupported insurer or plan) goes straight to `finalize`. An unsupported drug code doesn't halt (Task 28): the known drugs get their PA answers, the code is listed as an unsupported drug row, and `pa_answers_only` routes the case to human review with no criteria check and no model call. The case packet is built when the coordinator approves the hand-off (Task 10), not by a graph node. The rows below describe the work, wherever it runs.

| Node | What it does | LLM? |
|---|---|---|
| `load_chart` | Load the FHIR bundle for the patient in the event | No |
| `eligibility` | Payer, plan type, plan-in-program flag. Unsupported payer → NEEDS_HUMAN_REVIEW (G9) | No |
| `split_regimen` | Map ordered drugs to HCPCS codes from `config/payers.yaml`. An unsupported code is listed once as its own drug row (`drug_id` null, role `unsupported`, the code shown as its name); the run continues (Task 28, G10) | No |
| `pa_requirements` | Per drug, look up the plan's PA list and attach the citation. Apply UHC regimen bundling. | No |
| `pa_answers_only` | Runs when an unsupported code is in the order (Task 28): drugs that need PA → NEEDS_HUMAN_REVIEW ("not checked…"), the others → NO_PA_REQUIRED. No criteria check, no drafts. | No |
| `evaluate_criteria` | For each drug needing PA, select the matching indication from reviewed criteria and ask the LLM to judge **each criterion** against the chart. The output schema allows only: criterion ID, status, policy quote, chart resource ID + quote, reasons. | **Yes** |
| `verify_citations` | Strict code check (D10). A failed check downgrades the result to **Unknown** and records why. | No |
| `score_confidence` | Rule-based High/Medium/Low plus a numeric score (§9) | No |
| `route` | Decide the case outcome (§8) | No |
| `build_packet` | Assemble the CoverMyMeds case packet (PRD FR-8) from data that is **already verified**: patient and plan, drugs with HCPCS/ICD-10, dose and schedule, criteria results with their checked citations, attached documents | **No, on purpose.** Copying verified facts into a fixed structure is exact work for code. Using an LLM here could reword or drop something after the citation check, letting unverified content reach the insurer. |
| `draft_clinical_summary` (**Could**, PRD FR-20) | After `build_packet`, draft a short clinical summary (letter-of-medical-necessity style) from **only** the verified criteria results and chart citations. Every sentence must carry the IDs of the citations it relies on. Code checks each cited ID exists in the case's verified results, and **drops any sentence with no valid citation**. Saved as an **unsent draft**. The coordinator reviews and edits it, and it joins the packet only when the handoff is approved. | **Yes** (wording only, constrained to verified facts) |
| `draft_doc_request` | Draft the request and pick the recipient (outside lab, referring provider or internal staff). Saved **unsent** for coordinator review. | **Yes** (the wording only; the recipient is chosen by rule) |
| `draft_care_team_note` | Draft the reasons and alternatives (preferred product, peer-to-peer). Saved **unsent**. | **Yes** (the wording only) |
| `finalize` | Persist the state transition and audit step | No |

**After the graph finishes**, everything else happens through UI actions on the case state machine, not graph interrupts:
- approve handoff
- tick the NCCN box
- send a document request
- notify the care team
- simulate the insurer decision

**Drift** is a plain function (`app/workflow/drift_check.py`, with its rules in `app/domain/drift.py` and its SQL in `app/db/approvals.py`; updated 2026-12-01, approved by Maitri), started when a regimen-change event arrives for a patient with an `APPROVED` case. It is deterministic code that compares the new regimen's HCPCS codes and products with the approved packet:
- **UHC, drug added:** cite *"Adding a new injectable chemotherapy drug… will require new authorization"*.
- **Aetna, product code changed** (J9271 → J9277): the approval doesn't cover the new code.

It sets `DRIFT_DETECTED`, notifies the coordinator and opens a new case for the new regimen.

## 8. Case state machine

Every transition is a row in `case_transitions`: from, to, reason, actor (agent or acting user) and timestamp.

| From | To | Trigger |
|---|---|---|
| — | `NEW` | Event accepted (idempotent on event ID) |
| `NEW` | `CHECKING` | Worker picks up the job |
| `CHECKING` | `NO_PA_REQUIRED` | No drug needs PA |
| `CHECKING` | `READY_FOR_REVIEW` / `NEEDS_DOCS` / `NOT_MET` / `NEEDS_HUMAN_REVIEW` | Routing rule below |
| `NEEDS_DOCS` | `CHECKING` | Coordinator marks the documents received (re-check) |
| `NEEDS_HUMAN_REVIEW` | `CHECKING` / `READY_FOR_REVIEW` / `NOT_MET` | Coordinator resolves it |
| `READY_FOR_REVIEW` | `SUBMITTED` | Coordinator approves the handoff. **Blocked until every "Met (FDA-label stand-in)" box is ticked.** |
| `SUBMITTED` | `APPROVED` / `DENIED` / `PENDED` | "Simulate insurer decision" (labelled as a simulation) |
| `PENDED` | `SUBMITTED` | Coordinator resubmits with more information |
| `APPROVED` | `DRIFT_DETECTED` | Drift graph finds the regimen no longer covered |

**Routing rule (Proposal):** one order can contain several drugs. The case outcome is the most cautious drug outcome, in this priority order:
`NEEDS_HUMAN_REVIEW` > `NOT_MET` > `NEEDS_DOCS` > `READY_FOR_REVIEW` > `NO_PA_REQUIRED`.

A drug's own outcome:
- any **Not met** criterion or exclusion hit → `NOT_MET`
- otherwise, any **Missing evidence** → `NEEDS_DOCS`
- otherwise, any **Unknown**, Low confidence or parse failure → `NEEDS_HUMAN_REVIEW`
- otherwise → `READY_FOR_REVIEW`. **"Met (FDA-label stand-in)" counts as met**, but requires the checkbox before approval.

**Auto-submit:** `auto_submit: false` in `config/settings.yaml`. Even if it were enabled, it would apply only to High-confidence cases with no stand-in results. That path is not built in v1.

## 9. Confidence (Proposal for the rules)

Confidence is computed by **rules in code**, not taken from the model's own opinion. The model's self-rating is stored but only ever lowers the result.

| Level | When |
|---|---|
| **High** | Every criterion is met with verified citations to **structured** FHIR fields (codes, Observation values) |
| **Medium** | Relies on free-text notes, an FDA-label stand-in, or a citation of absence (traditional Medicare) |
| **Low** | A parse retry was needed, the chart has conflicting evidence (G8), or the model self-reported low confidence |

The **numeric score** (0–1) is the share of criteria resolved with verified structured evidence, with penalties for each condition above. It is stored in the audit trail. **Thresholds live in `config/settings.yaml`.**

## 10. The LLM layer

- **One adapter, `OpenAICompatibleLlm`**, for NVIDIA NIM, OpenRouter and Ollama, which all speak the OpenAI-compatible chat API. It uses the official `openai` Python client with each provider's base URL and the API key from env vars.
- **Provider order:** NIM → OpenRouter → Ollama, set in config. **Automatic failover (Proposal)** happens only on rate limits (HTTP 429), server errors or timeouts. The provider and model used are recorded on **every** audit step, so a failover is visible.
- **A client-side rate limiter per provider**, starting at about 40 requests/minute for NIM and 20/minute for OpenRouter (config), with backoff on 429.
- **Structured output:**
  1. Request JSON matching a Pydantic schema, using the provider's JSON/schema mode where the model supports it.
  2. Validate with Pydantic.
  3. **On failure, retry once, then fail safe to NEEDS_HUMAN_REVIEW** (CLAUDE.md).
- **Prompts are versioned files** in `prompts/`, e.g. `criterion_eval.v1.md` or `doc_request.v1.md`. The prompt ID and version are stored with each audit step.
- **Prompt-injection defence:** policy and chart text are passed as clearly delimited **data**. The system prompt says to treat them as data, never instructions. The output schema permits only criterion IDs from the reviewed list.
- **Model choice:** the exact NIM, OpenRouter and Ollama models are **chosen in the LLM-adapter task** by a short smoke test (rate limits, JSON reliability), then confirmed by the golden set. Ollama needs a small model of about 3–8B parameters that fits in the laptop's memory.
- **Observed during setup (2026-11-29):**
  - **NIM:** the key works, with 30 models listed (e.g. `nvidia/nemotron-3.5-lightning-30b-a3b`). That model returns its **reasoning text inside the reply**, so the adapter must strip reasoning before parsing JSON.
  - **Ollama:** `qwen3:4b` (2.5 GB) is downloaded. It took about 28 s for a one-word reply and also leaks its reasoning, so it is the slow last-resort fallback only.
- **Speed cascade (added in build Task 19; on since 2026-11-30, Maitri's decision after the live golden run):** a fast pass with the model's thinking off answers each drug's criteria. Code-defined risk rules then pick answers to re-check one criterion per call with thinking on, in parallel. The same citation checks apply to both passes. Config: `llm.cascade`; see `docs/03-tasks.md` Task 19.

## 11. Persistence (Postgres tables, Proposal)

| Table | Purpose |
|---|---|
| `ehr_events` | Raw events. **Unique `event_id`** for idempotency (G13). |
| `jobs` | Queue: `status`, `attempts`, `locked_at`. The worker uses `SELECT … FOR UPDATE SKIP LOCKED`. |
| `cases` | One per order. Patient ref, payer, plan, status, current confidence. |
| `case_drugs` | One per ordered drug. `drug_id` (the catalog drug ID; null for a code the catalog doesn't support), HCPCS, PA-required result + citation, drug outcome. |
| `criterion_results` | Status, policy citation (chunk IDs, quote, version, as-of), chart citation (resource ID, path, quote), reasons, verification result |
| `case_transitions` | Every state change, with actor and reason |
| `agent_steps` | **Audit:** node, inputs (references, not raw PHI), retrieved chunk IDs, provider, model, prompt ID/version, raw output, parsed output, validation result, confidence, numeric score, latency, tokens |
| `human_actions` | Acting user, action (approve handoff, NCCN checkbox, send request…), timestamp, details |
| `outbox` | Drafted and sent messages: recipient type, `drug_id` (the catalog drug ID; null for a drift alert, which is about the regimen), `codes` (the codes a drift alert is about; empty otherwise), body, status (draft/sent), sent_by |
| `submissions` | Case packets handed to MockCoverMyMeds: reference number, simulated decision |
| `approvals` | Approved authorizations (codes, products, dates), used by drift. Seeded for demo case 5 and G6. |
| `policy_chunks` | Chunk text, embedding (`vector`), `tsvector`, document, section, page, version. Links to `policy_documents`. |
| **Coverage registry** (from PR #3 review) | |
| `payers` | Payer (UHC, Aetna, CMS/Medicare), active flag |
| `plans` | Plan type per payer (commercial, traditional Medicare…), `supported` flag |
| `drugs` | Generic name, brand/biosimilar products, therapeutic class, `supported` flag |
| `drug_codes` | Product → HCPCS code, effective dates (e.g. Keytruda J9271, Keytruda Qlex J9277, Mvasi Q5107) |
| `policy_documents` | **The source register in the database**: payer, document type (criteria policy / PA list / CMS page), title, version, URL, retrieved date, SHA-256, local file, status (current / superseded) |
| `policy_coverage` | Which document covers which payer × plan × drug (e.g. Aetna commercial × bevacizumab → CPB 0685) |
| `criteria_sets` | One row per reviewed criteria YAML: policy document, file hash, `reviewed_by`, `reviewed_on`, active flag, and `policy_version`: the policy version the rules were reviewed against (Task 35, migration 0008) |
| `pa_requirement_rules` | Loaded from `data/pa-requirements/*.yaml`: payer, plan, code or code range, required, bundle rule, citation |

Migrations use Alembic. The README's reset block (`docker compose down -v`, migrations, registry sync, ingest, `seed_demo`) resets the database to its seeded state for demos; there is no `scripts/reset_demo.py` (updated 2026-12-01, approved by Maitri).

**How the coverage registry works (Proposal, from Maitri's PR #3 comment):**
- **In the prototype, the reviewed files in git stay the source of truth**: `config/payers.yaml`, `data/sources.md`, `data/criteria/`, `data/pa-requirements/`. Changes to them go through a PR, which is how Maitri reviews them.
- A `scripts/sync_registry.py` loads them into the registry tables at startup. It **refuses** a criteria file without `reviewed_by`, and **refuses** a document whose fingerprint (page text for HTML, whole file otherwise; Task 36) doesn't match `data/sources.md`.
- The app then reads payers, drugs and coverage **from the database**:
  - every criterion result records the `policy_documents` row it relied on, so the audit trail keeps the exact version even after a policy changes
  - adding an insurer or drug becomes a data change, not a code change
  - the UI can show a **coverage matrix** (payer × drug × policy, version, retrieved date)
- **In production** the direction flips: an admin screen with a review-and-approve workflow writes to these tables directly, and policy-change monitoring marks documents `superseded`.

## 12. API (Proposal)

| Method + path | Purpose |
|---|---|
| `GET /simulation/scenarios` | List the prepared scenarios for the "Simulate EHR order" dialog (§13.1) |
| `POST /simulation/ehr-order` | Build an EHR order event from a chosen scenario (or a custom patient + regimen) and post it to `/events/ehr-order` |
| `POST /events/ehr-order` | Receive an EHR order or regimen-change event (idempotent on `event_id`). In production this is where the real EHR integration delivers events. |
| `GET /registry/coverage` | Coverage matrix: payer × plan × drug → policy document, version, retrieved date, criteria reviewed by/on, `reviewed_version`, and `version_changed` (the rules were reviewed against a different version, whitespace ignored; Task 35) |
| `GET /logs?case_id=…&level=…&since=…` | Recent structured log lines, filtered. **Dev/demo only**: enabled by `expose_logs_api` in config (on by default in the prototype, off in production). See §14. |
| `GET /cases`, `GET /cases/{id}` | Work queue and case detail (drugs, criteria, citations, confidence, plan-in-program note) |
| `GET /cases/{id}/outbox`, `GET /cases/{id}/audit` | Outbox tab and audit trail tab |
| `GET /cases/{id}/order`, `GET /cases/{id}/chart` | Order & chart tab (Task 22): the stored EHR order event with registry product names, and the patient's chart through the chart port. Read-only. |
| `GET /cases/{id}/packets` | Sent packet tab and the raw JSON in Order & chart (Task 25): the case's stored `submissions` packets, newest first, with registry document titles added on read. Read-only. |
| `POST /cases/{id}/nccn-confirmations` | Tick the NCCN checkbox for one criterion result |
| `POST /cases/{id}/approve-handoff` | Approve and hand off to MockCoverMyMeds (blocked while a stand-in is unconfirmed) |
| `POST /outbox/{id}/send` | Coordinator sends a reviewed draft |
| `POST /cases/{id}/simulate-decision` | Simulated insurer decision |
| `POST /cases/{id}/docs-received` | Re-check after documents arrive |
| `POST /cases/{id}/resubmit` | After the insurer pends a request: resubmit with the information it asked for (Task 10) |
| `POST /cases/{id}/resolve` | A person decides the next step for a case in human review, with a reason (Task 10) |
| `POST /simulation/regimen-change` | Simulate the oncologist changing an approved regimen (drift, Task 11) |
| `GET /simulation/regimens` | Supported regimens for the custom-order dialog (Task 31): the `regimens:` section of `config/payers.yaml`, in config order, each with its `name`, `codes` and `products` (`{hcpcs, name}` from the catalog). The catalog is loaded and validated at API startup, so an edit to `regimens:` needs an API restart. Read-only, no acting user. |
| `GET /users` | Demo users for the "Acting as" picker; the chosen user goes in an `X-Acting-User` header |

All request and response bodies are Pydantic models. Inputs are validated at the boundary.

## 13. UI

The screens are those in PRD §8:
- the work queue
- case detail, with the per-drug "PA needed?", the criteria checklist with citations, version and "as of" date, and the plan-in-program note
- action buttons
- **Outbox** and **Audit trail** tabs inside case detail
- the "Acting as" picker in the header, plus clearly labelled **simulation** controls

Built with React + TypeScript + Vite + Tailwind + shadcn/ui, using TanStack Query for data fetching. The UI polls a case while it is `CHECKING`. The frontend-design plugin will guide the visual polish; Maitri installs it before the build.

Two more views (from PR #3 review, Proposal):
- a **Coverage** page showing the registry matrix
- a **Logs** tab in case detail showing that case's structured log lines from `GET /logs`, next to the Audit trail tab

### 13.1 How "Simulate EHR order" works (from PR #3 review, Proposal)

**Synthea doesn't run when the button is clicked.** The patients are prepared once, ahead of time, by `scripts/build_patients.py`: about 15 base Synthea patients plus their overlays, written to `data/patients/build/`. The button picks from those prepared patients and sends an order event, exactly as the EHR would when an oncologist signs a treatment plan.

1. The coordinator clicks **Simulate EHR order** (labelled as a simulation). A dialog opens with two choices:
   - **Demo scenarios.** One-click cards for the 5 demo cases, each showing patient, cancer, plan, regimen and the expected path. The 4 core cases are listed first, then drift.
   - **Custom order.** Pick any prepared patient, a supported regimen and the payer, plus an optional **Randomise** button. A random combination often lacks the evidence its policy needs, so it will usually (realistically) land in *Needs documents* or *Needs human review*.
2. The backend builds a treatment-plan event: a new `event_id`, the patient reference, the ordered drugs and the timestamp. It posts the event to `/events/ehr-order`, the same endpoint a real EHR integration would use. That proves the event path end to end.
3. A case appears in the work queue as `NEW` → `CHECKING`, and the worker runs the workflow.
4. **Regimen change (drift):** on an `APPROVED` case, a **Simulate regimen change** button sends a regimen-change event for the same patient, e.g. FOLFOX + Mvasi → FOLFIRI + Mvasi.
5. **Idempotency demo:** a **Resend last event** control sends the same `event_id` again, and the queue shows no duplicate case (golden case G13).

## 14. Configuration, secrets and logging

- **`config/settings.yaml`:** confidence thresholds, provider order, model names, rate limits, `auto_submit: false`, golden-set paths.
- **`config/payers.yaml`:** payers, plan types, supported drugs, drug → HCPCS map, and the custom-order regimens (Task 31). Loaded into the coverage registry tables (§11).
- **`ingest.hyphen_keep_prefixes`** (in `config/settings.yaml`, optional): prefixes whose hyphen is kept when a PDF line split is rejoined (default `non`, `first`, `second`, `third`, `anti`; Task 35). Otherwise the hyphen is dropped only when the joined word is written unhyphenated elsewhere in the same document (Maitri's decision, 2026-12-01), so names like "bevacizumab-awwb" keep theirs. The ingest, the registry sync and the criteria scripts all read it.
- **Policy version check (Task 35, warn only):** a case whose criteria file was reviewed against an older version of its own policy gets a drug note, a `policy_version_check` audit step and a `policy_version_changed` warning; the case carries on.
- **Secrets:** env vars only (`NVIDIA_API_KEY`, `OPENROUTER_API_KEY`, `DATABASE_URL`, `OLLAMA_BASE_URL`). `.env.example` is committed and `.env` is gitignored.
- **Logging:** structured JSON logs (structlog) with `case_id` on every line. **No PHI in logs.** Even though the data is synthetic, logs carry IDs and statuses only, never names, notes or chart text.
- **Viewing logs (from PR #3 review, Proposal).** The API and worker both write JSON log lines to the console and to a rotating file, `logs/app.jsonl` (gitignored). `GET /logs` reads that file and filters by `case_id`, level and time, so logs can be seen in the UI without a terminal. Because logs contain no PHI by design, exposing them is safe in the prototype. The endpoint is still controlled by `expose_logs_api` and **off in production**, where logs go to a central log platform with access control.
- **Logs vs audit trail:** the **audit trail** (`agent_steps`, `human_actions`) is the permanent record of *what was decided and why*. **Logs** are operational detail (timings, retries, provider failovers, errors) for debugging.

## 15. Testing and evaluation

- **Test-driven development (Decided, from PR #3 review).** Every task in `docs/03-tasks.md` lists its test cases and edge cases first. Tests are written and seen failing (**red**), then the code makes them pass (**green**), then it is cleaned up (**refactor**). The failing run is recorded in the journal. The minimum edge cases for every task are listed in CLAUDE.md. The `reviewer` checks that the listed cases exist and test behaviour.
- **Unit tests (pytest).** LLM-dependent code is tested with a **`FakeLlm`** that returns fixed outputs, so tests are free, fast and deterministic.
- **Integration tests** run against the Docker Postgres, covering idempotency, the state machine and the citation verifier on real chunks.
- **Frontend:** Vitest for components.
- **Playwright end-to-end smoke test (Decided, from PR #3 review: required, no longer a stretch goal).** A real browser runs the demo path:
  1. simulate an order for each of the 4 core scenarios and wait for the expected status
  2. open case detail and check that citations and the plan-in-program note show
  3. on a UHC stand-in case, check that approval is blocked until the NCCN box is ticked
  4. approve a handoff and simulate an insurer decision
  5. simulate the drift regimen change

  It runs against the **`FakeLlm` / recorded-response mode** so the result is deterministic and free. An optional live run uses the configured provider.
- **Lint/typecheck:** `ruff`, `mypy` (backend) and `eslint`, `tsc` (frontend). Run before every commit.
- **CI (D13):** a GitHub Actions workflow runs on every PR:
  - backend: ruff, mypy, pytest against a Postgres + pgvector service container
  - frontend: eslint, tsc, vitest

  It uses `FakeLlm` only, so no secrets are needed. The golden set and live LLM calls never run in CI.
- **Pinned versions** (pre-fetched into local caches on 2026-11-29; the lockfiles pin them in the build):
  - Python 3.12.16, FastAPI 0.165.0, Pydantic 2.14.4, SQLAlchemy 2.1.9, Alembic 1.20.1, psycopg 3.3.9, pgvector 0.5.1
  - **LangGraph 1.2.24** (no checkpointer, see D3), openai 3.60.0, fastembed 0.9.1 (`BAAI/bge-small-en-v1.5`, 384 dimensions), structlog 26.1.0, pypdf 7.2.0, beautifulsoup4 4.15.0
  - pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, Playwright 1.65.1
  - Helpers added in Task 1 (approved 2026-12-01): uvicorn, pyyaml, httpx, types-pyyaml
  - Docker image `pgvector/pgvector:pg17`
- **Golden set:** `evals/golden/G1…G15.yaml`, each with the input event, patient and expected outcome per drug and per criterion. `evals/run.py --provider nim|openrouter|ollama` reports the PRD §9 metrics:
  - correct path
  - valid citations
  - invented facts
  - correct "Unknown"
  - PA-needed accuracy
  - time per case

  Results go to `evals/results/`, and the `evaluator` subagent writes `docs/04-test-report.md`. Any change to prompts or retrieval reruns the golden set.

## 16. Subagents (`.claude/agents/`)

Added in this phase, because they didn't exist yet:
- **`reviewer`:** reviews each task's diff for correctness, security, PHI leaks and CLAUDE.md adherence. Read-only.
- **`policy-analyst`:** extracts criteria YAML from `data/policies/` into `data/criteria/`, unreviewed.
- **`evaluator`:** runs tests and the golden set, then writes `docs/04-test-report.md`.

## 17. Production mapping

See [05-production-readiness.md](05-production-readiness.md). Additions from design:
- a BAA-covered or self-hosted LLM (NIM can be self-hosted)
- a managed Postgres
- a real queue if volume needs it
- SSO with role-based access in place of "Acting as"
- OpenTelemetry tracing
- secrets in a vault

## 18. Risks

| Risk | Mitigation |
|---|---|
| Free-tier limits change or vanish (as happened with Cerebras and GitHub Models) | One adapter with three providers, Ollama always available offline, eval results saved per run |
| Small/free models paraphrase instead of quoting, causing more human-review cases | Strict verification fails safe; the golden set measures it; prompt tuning |
| 12 GB laptop running Docker + Postgres + Ollama + browser | `.wslconfig` memory cap; Ollama only as fallback; small model |
| LangGraph / LangChain API churn | Pinned versions; LangGraph limited to orchestration |
| The Synthea overlay is slower than expected | 2-hour time box, then hand-written FHIR JSON |
| UHC NCCN gap | FDA-label stand-in plus the coordinator checkbox (FR-4a) |

## 19. Build plan outline (becomes `docs/03-tasks.md` at the start of the build)

Every task in `docs/03-tasks.md` will list its **test cases and edge cases first** (TDD, §15).

0. Guardrails (PR `feat/00-guardrails`): the CLAUDE.md git and unattended-work rules, the permission settings, `docs/REVIEW_QUEUE.md`, these doc updates
1. Project skeleton: uv, FastAPI, Docker Postgres, Alembic, config loading (including `DEMO_ALLOW_UNREVIEWED_CRITERIA`), logging (+ `GET /logs`), a single check script that runs tests + lint for backend and frontend (Windows has no `make`), **GitHub Actions CI**
2. LLM adapter + provider smoke test (choose models); `FakeLlm`
3. Coverage registry tables + `sync_registry.py`; source ingestion, chunking, embeddings, hybrid retrieval
4. `policy-analyst` extracts criteria YAML → **Maitri reviews**
5. PA requirement YAML + `pa_requirements` logic
6. Synthea selection + overlay script → patient bundles
7. Domain logic: citation verifier, confidence, routing, state machine
8. LangGraph workflow + worker + jobs/idempotency
9. API endpoints + audit trail
10. MockCoverMyMeds, notifier/outbox, simulated decision, NCCN checkbox
11. Drift graph + seeded approval
12. UI: queue, case detail, tabs (Outbox, Audit trail, Logs), actions, "Acting as", Simulate EHR order dialog (§13.1), Coverage page
13. Golden set (G1–G15) + eval runner + test report
14. **Playwright end-to-end smoke test** of the demo path (required)
15. README, production-readiness update, demo script
16. **Could** (only if time allows, in this order): `draft_clinical_summary` (FR-20), CMS Coverage API (FR-17), Aetna preferred-biosimilar rule (FR-19), Cigna backup (FR-18)

## 20. Terms used in this doc

- **Port / adapter:** an interface (port) and an implementation of it (adapter). Swapping the adapter, mock or real, doesn't change business logic.
- **LangGraph:** a library for writing workflows as a graph of steps. A **checkpointer** saves progress so a run can resume.
- **pgvector:** a Postgres add-on for storing and searching embeddings.
- **Embedding:** a list of numbers representing a text's meaning, used for similarity search.
- **Hybrid search:** meaning-based (vector) search combined with keyword search.
- **OpenAI-compatible API:** a common request format that many providers (NIM, OpenRouter, Ollama) accept.
- **Pydantic:** a Python library that validates data against a schema.
- **Idempotent:** doing the same thing twice has the same effect as doing it once.
- **Alembic:** database schema migrations for SQLAlchemy.
- **WSL2:** Windows Subsystem for Linux, which Docker Desktop uses to run containers on Windows.
