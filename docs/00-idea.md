# Idea – Prior-Auth Agent

## Problem
Community oncology practices lose significant time and money on prior authorization (PA).
Staff must manually check long, frequently changing insurer policy documents to determine
whether a planned cancer drug needs PA, whether the patient meets the criteria, and what
supporting evidence is required. Missing or incorrect details lead to denied claims, rework,
and delayed patient treatment.

## What already exists
McKesson's CoverMyMeds (with FastAuth) already handles electronic PA submission, including
medical-benefit oncology PAs, and US Oncology Network practices already use it. It can complete
PA forms from EHR data and submit them to insurers.

So this prototype does **not** rebuild submission. It treats CoverMyMeds as the system it hands
off to, and focuses on the practice-side work before and after submission:
- **Before:** checking each criterion against the chart, and chasing evidence that isn't in the
  chart yet (e.g. a pathology report or biomarker result) before the request goes out
- **During treatment:** catching "authorization drift" when a regimen changes and the existing
  approval no longer matches
- **When criteria aren't met:** explaining why with citations and drafting next steps for the care team

Open question for the panel: where are the real gaps around CoverMyMeds today? I'm treating
these areas as hypotheses, not confirmed gaps.

## Who it's for
Oncology clinic staff who prepare prior authorization requests, especially for expensive
infused drugs. The care team (oncologist, nurse) is notified when a request can't be met.

## What I'm building
An agent that starts working when a doctor orders or changes a treatment plan, instead of
waiting for staff to ask:

1. **Triggered by the order.** A new or changed treatment plan in the (simulated) EHR starts a PA case.
2. **Checks if PA is needed.** For each drug in the regimen, checks the patient's insurance plan
   and the insurer's policy to decide whether PA is required.
3. **Checks the evidence.** Compares the patient's chart against each policy criterion. Every
   result cites the exact policy section and page and the chart evidence it relies on.
4. **Takes the right next step:**
   - **Everything is there:** prepares a ready-to-submit case for staff to review and approve,
     then hands it off to CoverMyMeds (mocked). Nothing goes out without human approval.
   - **Evidence is missing:** drafts a request for the specific missing document and routes it
     to the right party (clinic staff, outside lab, or referring doctor).
   - **Criteria not met:** flags the care team with the reasons and possible next steps
     (e.g. the insurer's preferred alternative drug, peer-to-peer review).
5. **Watches for drift.** When a regimen changes mid-treatment, rechecks whether the existing
   approval still covers it and flags it if not.
6. **Never guesses.** "Not found in the policy" and "not found in the chart" are valid answers.

## Scope for this prototype
- Insurers: UnitedHealthcare and Aetna
- Drugs: Bevacizumab (Avastin and biosimilars) and Pembrolizumab (Keytruda)
- Cancer types: Lung and colorectal only
- Data: Public insurer policy documents + synthetic patient profiles only
- No real patient data at any point
- Simulated: EHR order events, patient charts, insurance eligibility, the CoverMyMeds handoff,
  and outgoing messages (shown in the app, never actually sent)

## Demo
Three synthetic patients, one for each path: ready for approval, missing evidence, criteria not met.
Stretch: a fourth case where a regimen change triggers an authorization drift alert.
Staff can see why the agent made each decision, with citations.

## Technical direction (initial; confirmed in the design phase)
- Frontend: React + TypeScript
- Backend: Python + FastAPI
- Database: PostgreSQL + pgvector (Docker)
- Core pattern: an agent workflow using Claude, with RAG and strict citation enforcement
- Every outside system (EHR, eligibility, CoverMyMeds submission, messaging) sits behind an
  interface with a mock version, so real integrations can be swapped in later

## Deliberately out of scope
- User login / authentication
- Building PA submission itself (CoverMyMeds already does this)
- Real EHR (iKnowMed), CoverMyMeds, insurer, or email integrations
- Automatic submission without human approval
- Tracking requests after submission, appeals, patient assistance programs (stretch goals)
- Polished UI/UX design
- Support for additional insurers or drugs
- Full production-grade observability and security hardening

## Goal of this prototype
Demonstrate the Forward Deployed Engineer loop:
1. Turning an ambiguous operational problem into a working AI solution quickly
2. Using Claude Code to accelerate development while keeping engineering control, with a
   build journal showing what I decided and what AI built
3. Clear thinking about safety (grounding, "not found" behavior, human approval), evaluation,
   and production handoff