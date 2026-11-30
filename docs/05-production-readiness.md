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

## Known risks

See [01-prd.md §14](01-prd.md#14-risks-and-challenges-a-revenue-cycle-expert-would-raise) and [02-design.md §18](02-design.md#18-risks).
