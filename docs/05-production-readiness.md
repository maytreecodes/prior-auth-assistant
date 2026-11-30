# 05 — Production readiness

This is a living document. It was seeded from [01-prd.md §11](01-prd.md#11-production-work-seeds-05-production-readinessmd) on 2026-11-29 and updated in the design phase ([02-design.md](02-design.md)).

## What's mocked vs real

| Component | Prototype | Production needs |
|---|---|---|
| Payer policies and PA lists | Real public documents with URL, date and hash ([data/sources.md](../data/sources.md)); criteria extracted to reviewed YAML | Automated policy-change monitoring, re-extraction, re-review, and flagging of affected open cases |
| NCCN Compendium | Public FDA labels as a stand-in; coordinator confirms NCCN by checkbox | Licensed NCCN feed |
| Medicare Advantage | Out of scope | Per-insurer MA policies and PA lists |
| EHR events and charts | `MockEhr` / `MockChart`: Synthea FHIR R4 patients plus overlays | iKnowMed / FHIR R4 (mCODE) integration |
| Eligibility | `MockEligibility` with a plan-in-program flag | X12 270/271 or a clearinghouse |
| PA submission and status | `MockCoverMyMeds`, simulated insurer decision; the mock is called inside the DB transaction | CoverMyMeds handoff and status feed, with an **idempotency key** (case + transition) and an outbox pattern so a failed commit can't leave a duplicate or orphaned submission |
| Notifications | `MockNotifier` → in-app outbox | Secure messaging, fax or EHR inbox |
| LLM | Free tiers (NVIDIA NIM, OpenRouter) and local Ollama, via an OpenAI-compatible adapter | A provider that signs a **BAA**, or self-hosted models (e.g. self-hosted NIM). **Free tiers must never receive PHI.** |
| Embeddings | Local open-source model on the CPU | Same (self-hosted), or a hosted API under a BAA |
| Database | Postgres + pgvector in Docker on a laptop | Managed Postgres with pgvector, backups, encryption at rest |
| Background jobs | Postgres job table + one worker | Same pattern at modest volume; a managed queue if volume grows |
| Identity | "Acting as" demo picker (`X-Acting-User`, trusted as asserted); **all GET endpoints are unauthenticated**, and the audit trail returns raw model output that quotes chart text (synthetic here) | SSO + role-based access (coordinator, care team, admin) on **reads as well as writes**; raw model output and step inputs visible only to privileged roles; access logging |
| Observability | Structured JSON logs with case ID, audit tables | Central log store, OpenTelemetry tracing, alerting, eval dashboards |
| Secrets | Local `.env` (gitignored) | Secrets manager / vault, key rotation |
| Unreviewed-criteria demo switch | `DEMO_ALLOW_UNREVIEWED_CRITERIA` (default false; banner; handoff blocked) | **Remove entirely.** Production must only ever use criteria that passed a review workflow. |
| CI | GitHub Actions: lint, typecheck, unit tests with `FakeLlm` | Same, plus scheduled golden-set evals against the production model, and deployment gates |

## Production work list

- [ ] Licensed NCCN feed
- [ ] Medicare Advantage policies
- [ ] Real integrations: iKnowMed/FHIR, eligibility, CoverMyMeds
- [ ] HIPAA compliance and BAAs with every vendor that touches PHI (including the LLM provider)
- [ ] Authentication and role-based access (coordinator, care team, admin)
- [ ] Policy-change monitoring
- [ ] Hosting: managed Postgres, containerised API and worker, secrets vault
- [ ] Monitoring: tracing, alerting, scheduled golden-set evals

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

## Known risks

See [01-prd.md §14](01-prd.md#14-risks-and-challenges-a-revenue-cycle-expert-would-raise) and [02-design.md §18](02-design.md#18-risks).
- **Resubmitting a pended PA request (Task 10, 2026-11-30):** the prototype sends a new packet with the extra information. A real resubmission goes through CoverMyMeds' "respond to request for information" flow, with the attachments the insurer asked for.
