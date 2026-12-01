# 01 — PRD: Prior-Auth Agent

| | |
|---|---|
| Phase | `01-prd`, **approved by Maitri on 2026-11-29** |
| Owner (decisions) | Maitri |
| Author | Claude, drafted from Maitri's interview answers on 2026-11-29 |
| Inputs | [00-idea.md](00-idea.md), public payer documents (see [§12 Sources](#12-sources)) |

Labels used in this doc:
- **Decided** marks a decision Maitri stated.
- **Proposal** marks something Claude suggested that Maitri hasn't explicitly approved yet.
- Items under [§13 Open questions](#13-open-questions) still need a decision.

---

## 1. Problem

Community oncology practices spend a lot of staff time on prior authorization (PA) for expensive infused cancer drugs. Every time a doctor orders a treatment, a PA coordinator has to do four things:
1. Work out whether this patient's plan requires PA for each drug.
2. Read long policy documents that change often.
3. Check the chart against each criterion.
4. Chase any missing evidence, such as a lab result.

Mistakes and gaps cause delayed treatment, rework, and **claims** denied after treatment because the PA was missing or didn't match what was given.

## 2. What already exists

**CoverMyMeds (with FastAuth) already handles electronic PA submission** at US Oncology Network practices, including medical-benefit oncology PAs. It can fill in PA forms from EHR data and send them to insurers.

So this product **does not rebuild submission. It hands off to CoverMyMeds.** It focuses on the practice-side work around submission:
- **Before submission:** checking each criterion against the chart with citations, and chasing evidence that isn't in the chart yet.
- **During treatment:** catching *authorization drift*, where the regimen changes and the existing approval no longer covers it.
- **When criteria aren't met:** explaining why, with citations, and suggesting next steps.

> **These gaps are hypotheses, not confirmed gaps.** We still need to check with US Oncology revenue-cycle staff which of these CoverMyMeds/FastAuth already covers in practice, and where the time actually goes. The prototype is built so that each capability can be kept or dropped on its own, depending on that feedback.

## 3. Users and today's workflow

| User | Role in v1 |
|---|---|
| **PA coordinator** (revenue-cycle staff), the primary persona | Works the PA queue, reviews each case, approves handoffs to CoverMyMeds, reviews and sends document requests. |
| **Care team** (oncologist, nurse) | Receives notifications only, e.g. "criteria not met, here are the reasons and alternatives". |

**Later phase, not v1:** a review screen for the oncologist or nurse, for example to act on a "not met" flag or to start a peer-to-peer review.

**Today's workflow (Decided, confirmed by Maitri):**
1. The oncologist signs a treatment plan in the EHR (iKnowMed).
2. The order lands in a PA work queue.
3. The coordinator checks the payer portal or policy by hand.
4. The coordinator builds the request in CoverMyMeds.
5. The coordinator chases missing documents by phone or fax.

**With the agent:**
1. The order event starts a case automatically.
2. The agent completes the per-drug PA decision and the criteria check before the coordinator opens the case.
3. The coordinator reviews the result, approves, and hands off. Missing-document requests are already drafted and addressed to the right party.

## 4. Scope (Decided)

| Dimension | In scope | Out of scope |
|---|---|---|
| Cancers | Non-small cell lung cancer (NSCLC), colorectal cancer (CRC) | All others, including brain tumours and brain metastases (kept out deliberately) |
| Drugs | Pembrolizumab (Keytruda, Keytruda Qlex), bevacizumab (Avastin and biosimilars). The chemo backbone drugs in the same regimen are evaluated for "PA needed?" | Other drugs (returned as "unsupported") |
| Insurers / plans | **UHC commercial**, **Aetna commercial**, **traditional Medicare** (one patient, to show "no PA required") | **Medicare Advantage**, which needs its own policy documents. Medicaid, exchange plans and other insurers are also out. |
| Data | Public payer documents and synthetic patients only | Any real PHI |
| Other | | Site-of-care rules, tracking after submission, appeals, patient assistance programs, login/authentication, auto-submit, real integrations |

## 5. How the agent works

1. **Trigger.** A new or changed treatment plan event from the (mocked) EHR creates a PA case. The same event received twice does not create a duplicate case.
2. **Eligibility.** The (mocked) eligibility check returns the insurer, the plan type, and a **plan-in-program flag**, which says whether this plan participates in the insurer's oncology PA program.
3. **Split the regimen.** Each drug is mapped to its billing code (HCPCS) and checked against **that plan's real PA requirement list**:
   - **Aetna:** pembrolizumab and bevacizumab need PA. The generic chemo backbone (carboplatin, pemetrexed, oxaliplatin, fluorouracil, leucovorin) shows **"No PA needed"**.
   - **UHC:** **every** injectable chemo drug needs PA (J9000–J9999, Q codes, and leucovorin J0640 by name), **bundled into one regimen request**.
   - **Traditional Medicare:** "No PA required".
4. **Check the criteria.** Policy text is retrieved (RAG), and each criterion is marked **Met / Met (FDA-label stand-in) / Not met / Missing evidence / Unknown**. Each result has:
   - the policy citation: document, section, page, policy version and "as of" date
   - the chart evidence it relies on
   - a confidence level with reasons
5. **Branch.**
   - **Everything met:** the agent prepares a case packet and the case becomes ready for coordinator review. After approval, it is handed off to CoverMyMeds (mocked).
   - **Evidence missing:** the agent drafts a document request and picks the recipient (internal staff, outside lab or referring provider). The coordinator reviews it and sends it.
   - **Not met:** the agent drafts a care-team notification with the reasons and alternatives, such as the insurer's preferred product or a peer-to-peer review.
   - **Low confidence, any Unknown, or an AI output that fails to parse:** the case goes to **Needs human review**.
6. **Drift.** When a regimen changes on a case that's already approved, the agent compares the new regimen with what was approved, flags it if it isn't covered, and opens a new case. For UHC it cites the rule: *"Adding a new injectable chemotherapy drug… to a regimen will require new authorization."*

**Case states (Proposal, to be finalised in design):**
- `NEW → CHECKING → {NO_PA_REQUIRED | NEEDS_DOCS | READY_FOR_REVIEW | NOT_MET | NEEDS_HUMAN_REVIEW}`
- `READY_FOR_REVIEW → SUBMITTED → {APPROVED | DENIED | PENDED}`
- `APPROVED → DRIFT_DETECTED` when a regimen change is no longer covered

Every transition is persisted.

## 6. Demo cases (Decided)

| # | Path | Priority | Plan | Patient and order | Expected result and basis |
|---|---|---|---|---|---|
| 1 | Ready for review | Must | Aetna commercial | Metastatic non-squamous NSCLC. Carboplatin + pemetrexed + pembrolizumab. EGFR/ALK/ROS1/RET negative is documented. | Pembrolizumab meets CPB 0890 §II.U.1.c (combination with pemetrexed + platinum, non-squamous, no driver mutations). Carboplatin and pemetrexed: "No PA needed" (Aetna PA list). |
| 2 | Missing evidence | Must | Aetna commercial | Metastatic CRC, single-agent pembrolizumab. The MSI/MMR result was sent to an outside lab and isn't in the chart. | CPB 0890 §II.H requires MSI-H, dMMR or POLE/POLD1 ultra-hypermutated. A document request is drafted to the **outside lab**. |
| 3 | Not met | Must | UHC commercial | Metastatic CRC. FOLFOX + **brand Avastin**. No documented intolerance to Mvasi. | UHC Preferred Product Criteria not met: Avastin is non-preferred and Mvasi is preferred. The whole regimen needs PA as one request. The diagnosis criterion is "Met (FDA-label stand-in)" (see FR-4a). Alternatives: Mvasi, or a peer-to-peer review. |
| 4 | No PA required | Must | Traditional Medicare | CRC. FOLFOX + bevacizumab biosimilar. | "No PA required" by plan rule. Stretch goal: CMS Coverage API for coverage context. |
| 5 | Drift | Should | UHC commercial | **A seeded existing approval** for FOLFOX + Mvasi (test data, so the case runs on its own). The regimen changes to FOLFIRI + Mvasi. | Irinotecan is new to the regimen, so the existing approval doesn't cover it. Cite UHC's new-authorization rule and open a new case. |

## 7. Functional requirements

**Must**
- **FR-1:** Ingest a mocked EHR treatment-plan event and create exactly one case per unique event (idempotent).
- **FR-2:** Split the regimen into drugs with HCPCS codes, and decide "PA needed?" per drug from the plan's PA requirement list, with a source citation.
- **FR-3:** For each drug that needs PA, retrieve the policy and evaluate each criterion as Met / Not met / Missing evidence / Unknown.
- **FR-4:** A **Met** result requires both a policy citation (section, page, version, "as of" date) and a chart citation. Without both, the result is Unknown or Not met.
- **FR-4a (Decided):** When a UHC criterion defers to the NCCN Compendium and the public FDA label supports the indication, the result is **"Met (FDA-label stand-in)"**, citing the FDA label. This result does not send the case to Needs human review. Instead, the coordinator **must tick a box confirming the NCCN listing before the handoff can be approved**. The checkbox (who ticked it and when) is recorded in the audit trail. If the FDA label doesn't support the indication, the result is Unknown.
- **FR-5:** Never invent policy criteria or patient facts. "Not found in the policy" and "Not found in the chart" are explicit outputs.
- **FR-6:** Give every decision a confidence of High / Medium / Low with reasons. Store a numeric score in the audit trail. Thresholds live in config.
- **FR-7:** Route a case to Needs human review on Low confidence, any Unknown criterion, or an AI output that fails to parse (retry once, then fail safe).
- **FR-8:** For ready cases, build a case packet: patient and plan, drugs with HCPCS and diagnosis (ICD-10) codes, dose and schedule, criteria checklist with citations, and attached documents. Hand off to CoverMyMeds (mocked) **only after coordinator approval**. Auto-submit is a config flag, off by default.
- **FR-9:** After handoff, a clearly labelled **"Simulate insurer decision"** control sets the result to Approved, Denied or Pended.
- **FR-10:** For missing evidence, the agent drafts a document request and picks the recipient. The coordinator reviews and sends it, and it goes to the outbox through the notification port. No real email.
- **FR-11:** For Not met cases, draft a care-team notification with the reasons and alternatives (preferred product, peer-to-peer).
- **FR-12:** Show the plan-in-program flag, plus the note *"Based on standard plan rules; confirm against the member's benefit document."*
- **FR-13:** Persist an audit trail for every agent step: inputs, retrieved policy chunks, model, prompt version, output, confidence, and who approved what, including the NCCN confirmation checkbox from FR-4a.

**Should**
- **FR-14:** Drift detection. When a regimen changes on an approved case, compare it with the approval and flag anything not covered, with citation. The approval for demo case 5 is seeded as test data.
- **FR-15:** A polished UI (see §8).
- **FR-16:** Synthetic patients generated with **Synthea in FHIR format**, plus a scripted per-case overlay kept in the repo so the data is reproducible. Synthea setup is time-boxed to about 2 hours. If it runs over, fall back to hand-written FHIR JSON and note that in the journal.

**Could**
- **FR-17:** Use the real CMS Coverage API for the traditional Medicare case.
- **FR-18:** A Cigna (or Anthem) policy as a backup for the UHC/NCCN gap.
- **FR-19:** Aetna's preferred-biosimilar rule, via the Aetna Commercial Clinical Program Summary. *Pulled forward into Task 4 by Maitri, 2026-11-30 (criteria review).*
- **FR-20 (added 2026-11-29, Maitri's decision in the PR #3 review):** An AI-drafted **clinical summary** (letter-of-medical-necessity style) for Ready-for-review cases. It may use **only** facts from the verified criteria results and chart citations. The coordinator reviews and edits it before handoff, and it is attached to the case packet only after approval.

## 8. Demo experience

The UI should be polished (Decided). This changes [00-idea.md](00-idea.md), which listed polish as out of scope.

- **Simulate EHR order:** a control that stands in for an order signed in iKnowMed.
- **Work queue:** all cases, showing status, insurer, drug(s) and confidence.
- **Case detail:**
  - per-drug "PA needed?"
  - the criteria checklist with policy and chart citations, version and "as of" date
  - confidence and reasons
  - the plan-in-program note
- **Case detail actions:** approve handoff, review and send document request, notify care team, and "Simulate insurer decision" (labelled as a simulation).
- **Case detail tabs:** **Outbox** (simulated messages) and **Audit trail** ("why did the agent do that?").

## 9. Success metrics

**Prototype targets, measured on the golden set:**

| Metric | Target |
|---|---|
| Correct path (state) per case | 100% |
| "Met" results with a valid policy and chart citation | 100% |
| Invented policy criteria or patient facts | 0 |
| **Correct "Unknown" / "Not found" instead of a guess** on cases built to test it | 100% |
| Per-drug "PA needed?" correct | 100% |
| Processing time per case | under ~60 s |

These targets are for a small set of hand-built synthetic cases. They show the system behaves correctly, not that it would be accurate in the real world.

**Golden set: 10–15 cases (Decided).** It includes the 5 demo cases plus the edge cases below. Maitri named the categories and the Keytruda → Keytruda Qlex case. Claude proposed G7–G15, and **Maitri approved them as written on 2026-11-29**.

| # | Edge case | Expected result |
|---|---|---|
| G6 | Aetna Keytruda IV → Keytruda Qlex (J9271 → J9277) on an approved case | Drift: criteria still met, but the approval doesn't cover the new code |
| G7 | The policy is silent on a detail, e.g. Aetna CPB 0685 doesn't state a line of therapy for CRC | "Not found in the policy", no invented criterion |
| G8 | The chart has conflicting data, e.g. two different EGFR results | Needs human review |
| G9 | Unsupported insurer | Unsupported → Needs human review |
| G10 | Unsupported drug | Unsupported → Needs human review |
| G11 | Aetna NSCLC with an EGFR exon 19 deletion | Not met (CPB 0890 §II.U.1) |
| G12 | Aetna, progressed on a prior PD-1 inhibitor | Not met (CPB 0890 §I.B exclusion) |
| G13 | The same EHR event delivered twice | One case only |
| G14 | UHC CRC on Mvasi (preferred) | PA required for the whole regimen. No preferred-product rules apply: a note says Mvasi is the insurer's preferred product (Task 27). Diagnosis criterion "Met (FDA-label stand-in)", so Ready for review with the NCCN checkbox required (FR-4a) |
| G15 | Aetna regimen using a branded backbone drug (e.g. Pemfexy) | PA needed for that branded drug |

**Production KPIs (for the pitch, not measured in the prototype):**
- coordinator minutes per PA request
- share of PA requests approved on first submission
- fewer claims denied for a missing or mismatched PA
- days from order to treatment
- drift caught before the infusion

## 10. Mocked vs real

| Component | Prototype | Production |
|---|---|---|
| Payer policies and PA lists | **Real public documents**, with URL and retrieval date | The same, plus automated change monitoring |
| NCCN Compendium | **Stand-in:** public FDA labels, marked "NCCN, needs human verification" | Licensed NCCN feed |
| EHR events and charts | `Mock*` adapter, Synthea FHIR patients plus overlays | iKnowMed / FHIR integration |
| Eligibility | `Mock*` adapter with the plan-in-program flag | X12 270/271 or a clearinghouse |
| PA submission and status | `Mock*` CoverMyMeds adapter plus a simulated decision | CoverMyMeds handoff |
| Notifications | `Mock*` adapter writing to the outbox | Secure messaging, fax or EHR inbox |
| LLM and embeddings | Real (Claude) behind a port | The same, under a BAA |
| Traditional Medicare | Plan rule in config | CMS Coverage API (stretch goal in v1) |

## 11. Production work (seeds [05-production-readiness.md](05-production-readiness.md))

- **Licensed NCCN feed**, to replace the FDA-label stand-in for UHC's compendium-based criteria.
- **Medicare Advantage** policies and PA lists (separate documents per insurer).
- **Real integrations:**
  - iKnowMed / FHIR for orders and chart data
  - eligibility (X12 270/271 or a clearinghouse)
  - the CoverMyMeds handoff and status
- **HIPAA compliance** and a **BAA** (business associate agreement) with every vendor that touches PHI, including the LLM provider.
- **Authentication and role-based access**: coordinator, care team, admin.
- **Policy-change monitoring**: detect new policy and PA-list versions, re-index them, and flag open cases affected by a change.

## 12. Sources

All are public documents. **`data/policies/` is gitignored**, so the files themselves aren't committed. This table is the record of each source: its URL, its retrieval date, and a SHA-256 hash of the local copy so a re-downloaded file can be checked against it.

| Document | Local file (`data/policies/`) | Version / date | URL | Retrieved | SHA-256 (first 16) |
|---|---|---|---|---|---|
| UHC Oncology Medication Clinical Coverage (Commercial and Individual Exchange) | `uhc-oncology-medication.pdf` | 2026D0030AR, effective 09/01/2026 | https://www.uhcprovider.com/content/dam/provider/docs/public/policies/comm-medical-drug/oncology-medication-clinical-coverage-policy.pdf (to confirm in design, see §13) | 2026-11-28 (by Maitri) | `042617091794de44` |
| UHC PA for injectable chemotherapy and related cancer therapies | `uhc-oncology-injectable-chemo-pa.html` | No date on page ("© 2026") | https://www.uhcprovider.com/en/prior-auth-advance-notification/oncology-prior-auth/oncology-injectable-chemo-prior-auth.html | 2026-11-29 (by Claude) | `c0a8acad47c84ecc` |
| Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex) | `aetna-cpb-0890-pembrolizumab.pdf` | Last review 10/27/2026 | https://www.aetna.com/cpb/medical/data/800_899/0890.html | 2026-11-28 (browser print, by Maitri) | `541f792b565d0f9a` |
| Aetna CPB 0685: Bevacizumab for Non-Ocular Indications | `aetna-cpb-0685-bevacizumab.html` | Effective 05/14/2004, last review 04/07/2026, next review 01/28/2027 | https://www.aetna.com/cpb/medical/data/600_699/0685.html | 2026-11-29 (by Claude) | `0758a180de5f6319` |
| Aetna participating provider precertification list | `aetna-2026-precert-list.pdf` | Updated December 1, 2026 | https://www.aetna.com/content/dam/aetna/pdfs/aetnacom/healthcare-professionals/2026_Precert_List.pdf | 2026-11-29 (by Claude) | `04f8293ac6c48019` |

Note: the CPB 0890 copy in the repo is image-only (no text layer). Ingestion should use the public HTML page instead.
| Aetna 2026 Commercial Clinical Program Summary | 2026 | https://www.aetna.com/content/dam/aetna/pdfs/aetnacom/individuals-families-health-insurance/document-library/pharmacy/medical-drugs/2026_Aetna_Commercial_Clinical_Program_Summary.pdf | Read 2026-11-30 (October 2026 edition) | FR-19, in Task 4 |
| FDA labels for Keytruda, Keytruda Qlex and Avastin (DailyMed) | See `data/sources.md` | DailyMed SPL URLs in `data/sources.md` | Retrieved 2026-11-29 (Keytruda, Avastin) and 2026-11-30 (Keytruda Qlex) | Needed for the NCCN stand-in |

## 13. Open questions

1. ~~When is the NCCN item allowed to pass?~~ **Resolved (Decided, 2026-11-29):** a separate "Met (FDA-label stand-in)" result, plus a required coordinator checkbox confirming NCCN, recorded in the audit trail. See FR-4a.
2. **Citation source for traditional Medicare "No PA required".** *Assigned to the design phase (Decided):* find a public CMS source to cite.
3. **Whether the UHC PDF URL matches the in-repo file.** *Assigned to the design phase (Decided):* confirm by matching the policy number (2026D0030AR) and effective date (09/01/2026) to Maitri's file.

## 14. Risks and challenges a revenue-cycle expert would raise

- **CoverMyMeds may already cover some of this.** The gaps in §2 are hypotheses to validate with the team.
- **UHC defers its clinical criteria to NCCN,** which is licensed. Our stand-in is honest but not the real rule (§13.1).
- **Plan design varies.** Both insurers apply their rules only "in applicable plan designs", and the member's own benefit document overrides the policy. We show the plan-in-program flag and a "confirm" note instead of claiming certainty.
- **Policies change often.** UHC changed on 09/01/2026 and Aetna's PA list was updated 12/01/2026. Every citation shows the version and "as of" date, and production needs change monitoring.
- **Aetna's PDF is image-only.** Ingestion uses the public HTML instead of OCR (turning page images into text).
- **Scope vs. a 3-day build.** The Must / Should / Could ranking decides what gets cut, starting from the bottom.

## 15. Glossary

- **PA (prior authorization):** the insurer approves a drug *before* treatment. Similar to Ontario's Exceptional Access Program or Sun Life/Manulife special authorization.
- **Claim:** the bill sent *after* treatment, for payment. Not the same as a PA request.
- **Commercial plan:** private, usually employer-based insurance.
- **Traditional Medicare:** the US federal plan for people 65 and older. **Medicare Advantage** is a private-insurer version of Medicare with its own rules.
- **Medical benefit:** drugs given in the clinic, such as infusions, and billed with HCPCS codes. The pharmacy benefit covers take-home drugs.
- **HCPCS code:** the billing code for a drug product, e.g. J9271 for Keytruda and Q5107 for Mvasi.
- **ICD-10:** diagnosis codes.
- **Biosimilar:** a near-identical, lower-cost copy of a biologic drug, e.g. Mvasi for Avastin.
- **Preferred product:** the version the insurer wants used first, usually the cheapest.
- **NCCN Compendium:** the licensed expert reference of which cancer drugs fit which cancers.
- **CPB (Clinical Policy Bulletin):** Aetna's name for a drug or medical policy.
- **MSI-H / dMMR:** tumour test results showing faulty DNA repair. They predict that immunotherapy will work.
- **EGFR / ALK / ROS1 / RET:** "driver" mutations in lung cancer. If one is present, targeted pills are used instead of pembrolizumab.
- **FOLFOX / FOLFIRI:** colorectal chemo regimens: fluorouracil + leucovorin + oxaliplatin, or + irinotecan.
- **Regimen:** the full set of drugs ordered together.
- **Authorization drift:** the regimen changes, so the existing approval no longer covers what's given.
- **Peer-to-peer:** a call between the oncologist and the insurer's doctor to argue the case.
- **FHIR:** the standard format EHRs use to exchange data. **Synthea** generates realistic synthetic patients in FHIR format.
- **BAA (business associate agreement):** a HIPAA contract needed with any vendor that handles PHI.
- **PHI:** protected health information, i.e. real patient data.
