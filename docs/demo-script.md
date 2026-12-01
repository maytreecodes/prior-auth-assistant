# Demo script

How to show the prototype in about 15 minutes: what to click, what appears, and the point each case makes. All patients are synthetic.

## Words used below

- **PA (prior authorization):** the insurer's approval needed *before* a treatment is given. A **claim** is the bill sent *after* treatment. (Like Ontario's Exceptional Access Program approval before a drug is covered.)
- **Precertification:** Aetna's word for PA.
- **UHC / Aetna:** two large US commercial insurers. **CMS** runs traditional Medicare, the federal plan for people 65+.
- **NCCN:** a US cancer-treatment guideline that insurers rely on. It isn't public, so the prototype uses the FDA drug label as a stand-in.
- **Biosimilar:** a near-copy of a biologic drug, like a generic. Mvasi and Zirabev are biosimilars of Avastin (bevacizumab).
- **FOLFOX / FOLFIRI:** standard colorectal chemotherapy combinations (FOLFIRI swaps oxaliplatin for irinotecan).
- **MSI-H / dMMR:** tumour test results that make immunotherapy (pembrolizumab, Keytruda) an option for colorectal cancer.
- **Peer-to-peer review:** the oncologist talks directly with the insurer's doctor to argue for the treatment.

## Before you start

1. Start the database, API, worker and UI (see the README, "Running the app"). Run `uv run python ../scripts/seed_demo.py` once so demo case 5's approved case exists.
2. Open http://127.0.0.1:5173. In the header, set **Acting as** to yourself (Maitri). Every action is recorded under that name.
3. Check the header has **no red "UNREVIEWED CRITERIA — DEMO ONLY" banner**. The criteria are signed off, so it should be absent.
4. With the speed cascade on (the default), most orders finish in seconds; one whose risky answers are re-checked can take 1–4 minutes on the free NIM model. While it shows *Checking*, the progress panel lists each step. Free-model speed varies by the hour, so do a live dry run of cases 1–2 shortly before presenting. **Don't rehearse case 5:** it can run only once per database (the drift retires the seeded approval, and re-seeding doesn't restore it). If you do rehearse it, reset the database afterwards with the README's reset steps. The recorded smoke test (`npm run e2e`) proves the whole path works, but it runs headless on its own database and isn't the demo.

**Opening line:** "A PA coordinator spends much of the day reading payer policies and charts. This agent does that research the moment an oncologist orders a regimen, cites every rule and every chart fact it relies on, and hands the coordinator a case that's ready to decide. It never submits on its own."

## Case 1 — Ready for review (Aetna, lung cancer)

1. **Simulate EHR order** (labelled Simulation) → the *demo-1* card → **Send order**.
2. Open the new case from the queue when it shows **Ready for review**.

**On screen:**
- Carboplatin and pemetrexed: **No PA needed**, citing Aetna's precertification list.
- Pembrolizumab (Keytruda): **PA needed**. Each rule, in plain words (stage IV, no EGFR/ALK/ROS1/RET driver, given with pemetrexed + platinum), shows **Meets the rule**. Click **Show proof** to see the policy section, version and "as of" date, and the exact chart quote.
- The exclusion (prior PD-1 progression) shows **Doesn't apply**.
- The plan-in-program note: "Based on standard plan rules; confirm against the member's benefit document."

**Point:** every "Meets the rule" is backed by a policy quote and a chart quote that code checked word for word. Then click **Approve and hand off to CoverMyMeds**: a person approves, and the agent never submits by itself. The CoverMyMeds reference appears, and the **Sent packet** tab shows exactly what was sent.

## Case 2 — Needs documents (Aetna, colorectal cancer)

1. Send the *demo-2* card. The case shows **Needs documents**.

**On screen:** the MSI/MMR rule shows **Information missing** (the result was sent to an outside lab). The **Outbox** tab has a drafted document request **to the outside lab**, not yet sent.

**Point:** the agent knows the difference between "not met" and "not in the chart yet", and asks the right party. Nothing goes out until a person clicks **Send**.

## Case 3 — Criteria not met (UHC, colorectal cancer, brand Avastin)

1. Send the *demo-3* card. The case shows **Criteria not met**.

**On screen:**
- All four drugs need PA as **one regimen request** (UHC's rule).
- The diagnosis rule shows **Meets: check NCCN**. NCCN isn't public, so the FDA label stands in, and the coordinator must confirm NCCN.
- UHC's preferred-product rules: intolerance to the preferred product shows **Doesn't meet** (the chart doesn't document it), and the prescriber's statement (attestation) shows **Information missing** (ask the prescriber for it).
- The **Outbox** has a care-team note: consider the insurer's preferred product, Mvasi (Q5107), or request a peer-to-peer review.

- Both preferred-product rules show an amber **Reviewer's note**: UHC's rule covers members new to therapy, so the coordinator checks whether this patient already is.

**Say:** "UHC's preferred bevacizumab is Mvasi, and the care-team note names it."

**Point:** a denial-in-waiting is caught before submission, with the reason and the fix.

## Case 4 — No PA needed (traditional Medicare)

1. Send the *demo-4* card.

**On screen:** every drug is **No PA needed**, citing CMS's list of current PA programs (none covers office-infused cancer drugs). No model call was made.

**Point:** the same drugs need PA at one insurer and not another. PA depends on the patient's plan, not just the drug.

## Case 5 — Authorization drift (UHC, regimen change after approval)

1. In the queue, open the seeded **Approved** case **Ref SEED-DEMO-5** (FOLFOX + Mvasi, UHC; marked as test data).
2. Click **Simulate regimen change** (FOLFOX + Mvasi → FOLFIRI + Mvasi).

**On screen:** the approved case becomes **Drift: new authorization needed**, quoting UHC: "Adding a new injectable chemotherapy drug… will require new authorization". The coordinator gets an alert, and a **new case** opens for the new regimen (**Open the new case**).

**Point:** irinotecan wasn't on the approval. Catching that before the infusion prevents a denied claim after treatment.

## Closing points

- **Explainability:** open any case's **Audit trail** tab. It shows every step in plain words and who approved what; the model, prompt version and policy chunks cited are under **Technical details**.
- **Where the data came from:** the **Order & chart** tab shows the simulated EHR order and the synthetic patient's chart (a developer view).
- **Quality evidence:** the golden set (G01–G15) runs with one command and reports PRD §9 metrics. The final live run passed every metric: [04-test-report.md](04-test-report.md#2026-12-01--final-results-at-phase-04-approval).
- **What's mocked, and what production needs:** see [05-production-readiness.md](05-production-readiness.md).

## If something goes wrong

- **A case sits in Checking for more than 3 minutes:** the worker may not be running. Start it with `uv run python -m app.worker`.
- **A case unexpectedly goes to Needs human review with every criterion Unknown ("the assistant couldn't reach the AI model"):** the free model probably timed out. To confirm, open **Audit trail**, then the "Checked the policy rules" step's **Technical details**, and look for a timeout or provider error. Then, in the case's **Next step** panel, choose **Re-check the case**, type a reason (e.g. "model timed out") and click **Resolve**; or send a fresh order with **Send order**. Don't use "Resend last event": it reuses the same event, so nothing runs again.
- **No `case-seed-demo-5` in the queue:** run `uv run python ../scripts/seed_demo.py`. **It already drifted** (from a rehearsal): reset the database with the README's reset steps; re-seeding alone won't bring it back.
