# 05 — Production readiness

This is a living document, seeded from [01-prd.md §11](01-prd.md#11-production-work-seeds-05-production-readinessmd) during the PRD phase on 2026-11-29. It will be updated as design and build progress.

## What's mocked vs real

| Component | Prototype | Production needs |
|---|---|---|
| Payer policies and PA lists | Real public documents, with URL and retrieval date | Automated policy-change monitoring, re-indexing, and flagging of affected open cases |
| NCCN Compendium | Public FDA labels as a stand-in, marked "needs human verification" | Licensed NCCN feed |
| Medicare Advantage | Out of scope | Per-insurer MA policies and PA lists |
| EHR events and charts | `Mock*` adapter, synthetic FHIR patients | iKnowMed / FHIR integration |
| Eligibility | `Mock*` adapter with a plan-in-program flag | X12 270/271 or a clearinghouse |
| PA submission and status | `Mock*` CoverMyMeds adapter, simulated insurer decision | CoverMyMeds handoff and status feed |
| Notifications | `Mock*` adapter, in-app outbox | Secure messaging, fax or EHR inbox |
| LLM and embeddings | Real, behind a port | The same, under a BAA |

## Production work list

- [ ] Licensed NCCN feed
- [ ] Medicare Advantage policies
- [ ] Real integrations: iKnowMed/FHIR, eligibility, CoverMyMeds
- [ ] HIPAA compliance and BAAs with every vendor that touches PHI (including the LLM provider)
- [ ] Authentication and role-based access (coordinator, care team, admin)
- [ ] Policy-change monitoring

## Known risks

See [01-prd.md §14](01-prd.md#14-risks-and-challenges-a-revenue-cycle-expert-would-raise). Hosting, monitoring and other operational items will be added in the design phase.
