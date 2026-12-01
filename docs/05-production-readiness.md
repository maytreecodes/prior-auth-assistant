# 05 — Production readiness

This is a living document. It was seeded from [01-prd.md §11](01-prd.md#11-production-work-seeds-05-production-readinessmd) on 2026-11-29, updated in the design phase ([02-design.md](02-design.md)), brought up to date with the build (Tasks 1–15) on 2026-11-30, and updated on 2026-12-01 for everything on `main` at the phase 04 approval (Tasks 1–17, 19 and 21–36).

## What's mocked vs real

| Component | Prototype | Production needs |
|---|---|---|
| Payer policies and PA lists | Real public documents with URL, date and hash ([data/sources.md](../data/sources.md)); criteria extracted to reviewed YAML | Automated policy-change monitoring, re-extraction, re-review, and flagging of affected open cases |
| NCCN Compendium | Public FDA labels as a stand-in; coordinator confirms NCCN by checkbox | Licensed NCCN feed |
| Medicare Advantage | Out of scope | Per-insurer MA policies and PA lists |
| EHR events and charts | `MockChart` (Synthea FHIR R4 patients plus overlays); EHR order events are simulated through `/simulation/ehr-order`, which uses the production event path | iKnowMed / FHIR R4 (mCODE) integration |
| Eligibility | `MockEligibility` with a plan-in-program flag | X12 270/271 or a clearinghouse |
| PA submission and status | `MockCoverMyMeds`, simulated insurer decision; the mock is called inside the DB transaction. The **Sent packet** tab (Task 25) shows what was sent | CoverMyMeds handoff and status feed, with an **idempotency key** (case + transition) and an outbox pattern so a failed commit can't leave a duplicate or orphaned submission. The Sent packet tab would show what CoverMyMeds accepted, and its status |
| Notifications | `MockNotifier` → in-app outbox | Secure messaging, fax or EHR inbox |
| LLM | Free tiers (NVIDIA NIM, OpenRouter) and local Ollama, via an OpenAI-compatible adapter | A provider that signs a **BAA**, or self-hosted models (e.g. self-hosted NIM). **Free tiers must never receive PHI.** |
| Policy retrieval | `PgPolicyRetriever` (Postgres + pgvector, real) for the app; `MockPolicyRetriever` (in memory) in unit tests | Same Postgres store, plus a document parser that keeps real headings |
| Embeddings | Local open-source model on the CPU | Same (self-hosted), or a hosted API under a BAA |
| Database | Postgres + pgvector in Docker on a laptop | Managed Postgres with pgvector, backups, encryption at rest |
| Background jobs | Postgres job table + one worker | Same pattern at modest volume; a managed queue if volume grows |
| Identity | "Acting as" demo picker (`X-Acting-User`, trusted as asserted); **all GET endpoints are unauthenticated**, and the audit trail returns raw model output that quotes chart text (synthetic here) | SSO + role-based access (coordinator, care team, admin) on **reads as well as writes**; raw model output and step inputs visible only to privileged roles; access logging |
| Observability | Structured JSON logs with case ID at the workflow and worker steps, plus refused coordinator actions (`action_refused`), drift checks (`drift_checked`), provider failover (`llm_failover`) and recorded-model mode at startup (Task 33); audit tables | Central log store, OpenTelemetry tracing, alerting, eval dashboards |
| Secrets | Local `.env` (gitignored) | Secrets manager / vault, key rotation |
| Unreviewed-criteria demo switch | `DEMO_ALLOW_UNREVIEWED_CRITERIA` (default false; banner; handoff blocked) | **Remove entirely.** Production must only ever use criteria that passed a review workflow. |
| CI | GitHub Actions: lint, typecheck, unit and integration tests with `FakeLlm`; a check that the recorded smoke-test answers are current | Same, plus scheduled golden-set evals against the production model, and deployment gates |
| Model in the smoke test | `MockRecordedLlm` replays committed answers keyed to the exact prompt (on only via `PRIOR_AUTH_RECORDED_LLM`); Playwright runs against its own `priorauth_e2e` database | A staging environment with seeded test data, smoke-tested on every deploy |
| Golden-set evals | `uv run python -m evals.run --provider …`: 15 cases, PRD §9 metrics, run by hand (about 3 live runs per session on free tiers) | Scheduled runs on a pinned model version, with score history and alerts on regressions |
| Policy text for citations | Chunks from a simple HTML/PDF parser. PDF section headings are unreliable (UHC's whole policy is one "section" named after its footer), so the section label shown comes from the reviewed criteria file | A document parser that keeps real headings, and chunks versioned with the document, so an old case's citation still resolves after a re-ingest |

## Production work list

- [ ] Licensed NCCN feed
- [ ] Medicare Advantage policies
- [ ] Real integrations: iKnowMed/FHIR, eligibility, CoverMyMeds
- [ ] HIPAA compliance and BAAs with every vendor that touches PHI (including the LLM provider)
- [ ] Authentication and role-based access (coordinator, care team, admin)
- [ ] Policy-change monitoring. The prototype only warns: when a policy's registry version differs from the version its criteria were reviewed against, the drug and the Coverage screen show a note (Task 35, Maitri chose "Warn only").
- [ ] Hosting: managed Postgres, containerised API and worker, secrets vault
- [ ] Monitoring: tracing, alerting, scheduled golden-set evals
- [ ] Case progress without heavy polling: the progress panel (Task 17) re-reads the full audit trail every 2 s while a case is checking. Production needs a small `/cases/{id}/progress` endpoint or server-sent events.

## Criteria coverage gaps (accepted for the prototype, Maitri's criteria review 2026-11-30)

These are known limits of the committed criteria files. Each one sends the case to a person, or leaves a rule unchecked, rather than giving a wrong automatic answer.

- [ ] **Reauthorization rules aren't evaluated.** The files record `continuation` criteria, such as Aetna CPB 0890 III.B's "up to 24 months of continuous use" cap, but the workflow checks only initial PA requests. Production needs continuation logic and a treatment-start-date evidence tag.
- [ ] **Aetna CPB 0890 NSCLC routes not extracted:** II.U.1.a (single agent, PD-L1 positive), II.U.1.b (maintenance), II.U.1.d (squamous), II.U.2 (before surgery) and II.U.3 (after surgery), plus the matching Keytruda Qlex sections. These orders match no indication and go to human review.
- [ ] **Aetna CPB 0685 continuation II.A.2** (bevacizumab with erlotinib) isn't recorded.
- [ ] **UHC "FDA-authorized test"** for MSI-H/dMMR colorectal cancer isn't checked. The agent asks for the result, not for the test used.
- [ ] **UHC preferred-product rule for patients already on therapy.** The policy covers only members new to therapy. The agent applies the rule to everyone and shows a caution so the coordinator checks. Production needs a PA specialist's rule.
- [ ] **Preferred-drug lists change.** Aetna's preferred products come from the October 2026 Commercial Clinical Program Summary, a separate document from the clinical policy bulletins (CPBs). Policy-change monitoring has to watch both.
- [ ] **UHC's under-19 rule** ("will cover all chemotherapy agents for individuals under the age of 19") isn't extracted. All synthetic patients are adults.
- [ ] **Products with no specific HCPCS code** (e.g. Avzivi) aren't matched automatically.
- [ ] **No age check for Keytruda Qlex.** Its FDA label says "adult patients"; the UHC stand-in doesn't check age (round-2 review 6.7 #3).
- [ ] **Aetna's checkpoint-inhibitor list** has rows only for some settings (e.g. metastatic NSCLC, no colorectal row) and doesn't name Keytruda Qlex. The Qlex criteria carry a caution; a later list may add rows the files don't know about.

## Simplifications in the workflow (known, accepted for the prototype)

- [ ] **Resubmitting a pended PA request (Task 10):** the prototype sends a new packet with the extra information. A real resubmission goes through CoverMyMeds' "respond to request for information" flow, with the attachments the insurer asked for.
- [ ] **Drift compares billing codes (Task 11).** A new code for the same medicine (Keytruda → Keytruda Qlex, Avastin → Mvasi) is a "product code change" and still drift. Real authorizations also name units and dates; payers differ on whether a product change needs a new request or an amendment.
- [ ] **Drafts in recorded mode** use the plain template (the smoke test doesn't record model-written drafts).
- [ ] **Chart view (Task 22):** `GET /cases/{id}/chart` returns the whole chart to any caller, as every read does in the prototype. In production, chart reads need role-based access and an access audit (HIPAA "minimum necessary"). The prototype logs a `chart_viewed` line with the case ID only.
- [ ] **Plain rule names on the case screen (Task 21)** are display text in `config/criteria-labels.yaml`, written by Claude and outside the reviewed criteria. Production needs them reviewed clinically, together with the criteria they describe.
- [ ] **Free-tier model speed:** the free models took 61–196 s per case in the early live runs (mean 71 s, max 147 s in the final run with thinking on), and sometimes time out on the longest prompt (Aetna Keytruda IV); the case then fails safe to human review. Production needs a faster model or a provider with an SLA, and a timeout set from measured latency.
  - **Decided 2026-12-01 (Maitri):** the ~60 s target counts as met for the prototype, because the speed cascade's golden run averaged 47 s (typical case 8 s). The slow tail is a production item: 3 of 15 cases took over 2 minutes. Options are a faster or paid model, or checking each drug in parallel.
- [ ] **Conflicting test results (Task 26)** are detected only in structured results (Observations). A conflict written only in a free-text note isn't caught, so the rule isn't forced to Unknown.
- [ ] **Custom-order regimens (Task 31)** come from `regimens:` in `config/payers.yaml`. The API reads them once at startup (a restart is needed after an edit); the worker reads the catalog per job.
- [ ] **The Sent packet tab labels each rule's kind** from the criteria file as it is today (Task 34), which may differ from the version used when the packet was sent. Display only; production should store the kind with the packet.
- [ ] **An unexpected error inside the model adapter** is shown as "the model couldn't be reached", like a timeout (Task 33). The `llm_unexpected_error` log line tells them apart.

## Known risks

See [01-prd.md §14](01-prd.md#14-risks-and-challenges-a-revenue-cycle-expert-would-raise) and [02-design.md §18](02-design.md#18-risks). Added during the build:
- **Progress after a worker crash:** a case retried while already *Checking* keeps its start time, so the progress panel can show the crashed attempt's steps as done and the timer counts from the first attempt (Task 17 `reviewer`). The stuck warning still appears. Fix with a run ID on each step.
- **Quotes are checked against the cited chunks and the reviewed criterion text**, not a whole-document search. A policy that repeats the same wording in two sections (Aetna's Keytruda IV and Qlex sections) can still be cited from the wrong section when the criterion's own section doesn't hold the text (Maitri's decision: fewer Unknowns).
- **The evaluator's "invented" and "rejected citation" counts** read notes written by the app. Since Task 34 the eval imports the app's note constants instead of copying the text, so a reworded note can't silently shift a metric; a newly added note still has to be classified by hand. Shared eval reason codes were not chosen (2026-12-01).
- **Edited migrations:** two unmerged migrations (0004, 0005) were edited in place during the build, so a local database that already ran them needs a one-time reset. Production migrations must be append-only.
- **Speed cascade (Task 19, `llm.cascade`, on by default since 2026-11-30):**
  - **The careful pass is only as careful as the provider that answers it.** If NIM and OpenRouter fail over to Ollama, which is set to `reasoning_effort: none`, a re-check runs with thinking off but still replaces the fast answer. The audit step shows the provider, but nothing flags it.
  - **`fast_reasoning_effort: low` would turn thinking on for Ollama.** Today it is `none`.
  - **Production:** pick a careful model that always reasons, and alert when a careful step is answered by a non-reasoning provider.
  - **Shared limits:** the fast and careful passes share each provider's rate limiter. Up to `max_parallel` re-checks run at once, so a burst can still hit a free tier's limit and fail over.
- **HTML pages are fingerprinted by their text, not their tags (Task 36).** An edit that keeps the text but changes the structure still counts as current, e.g. wrapping a passage in `<nav>` (which the parser drops) or changing a heading level (which changes the section title in citations). Such edits can only hide or re-title text, never add it, and a removed quoted criterion is still caught by the sync's verbatim-quote check. The recorded fingerprints also depend on the Beautiful Soup version and Python's built-in `html.parser`. **Production:** fingerprint the parser's output (sections and titles) instead, and pin the parser version alongside the register.
- **The activity log** (the hook-written record of prompts and edits) lives only on the developer's disk; 68 lines were lost on 2026-11-30 by a branch switch. Production audit data belongs in an append-only store.
