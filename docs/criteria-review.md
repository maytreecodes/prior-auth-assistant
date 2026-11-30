# Criteria review packet

Prepared 2026-11-29 by the `criteria-checker` subagent (Claude). It did not write the criteria files. This packet is a checking aid only: **none of the criteria are reviewed or approved until Maitri signs them off.** Terms in bold or with acronyms are defined in [Terms](#5-terms).

## 1. Summary

- **Files checked (4):** `data/criteria/aetna-cpb-0685--bevacizumab.yaml`, `aetna-cpb-0890--pembrolizumab.yaml`, `uhc-oncology-medication--bevacizumab.yaml`, `uhc-oncology-medication--pembrolizumab.yaml`.
- **Sources used:** the parsed text from `scripts/dump_policy_text.py` for all four policies and both FDA labels; the Aetna HTML list structure and its CSS, to recompute section labels independently; a layout-preserving text extraction (`pdftotext -layout`) of UHC PDF pages 2–3, to read the table columns.
- **Open questions: 25.** A (source check) **15** · B (scope or product decision) **8** · C (clinical judgement) **2**.
- **A-checks: 15 Confirmed, 0 Differ.** Two rely on a reading that Maitri can check by eye in under a minute (UHC table rows, page 3; Aetna labels on the live page). The table rows say so.
- **Spot-check:** all 23 quotes (19 criteria, exclusions, product and continuation rules, plus 4 FDA-label stand-ins; each piece between "…" checked separately) were found word for word in the parsed source text. Every section label and page number checked out. **3 findings**, none urgent (see §4).
- **Worth knowing before you decide:** the current workflow only evaluates **indications, exclusions and preferred-product rules**. The `continuation` entries are stored but never evaluated (`backend/app/workflow/evaluate.py`, `_items`), and the PRD doesn't cover reauthorization. Several questions below hinge on this.

## 2. How to use this

1. Fill in the **Your decision** column in each table below (a word or two is enough).
2. Claude updates the criteria files from your decisions.
3. You sign off by setting `reviewed_by` / `reviewed_on` in each file and updating the AC6 test in the same commit.

## 3. Open questions, by file

**Kinds:** **A** = settled by reading the document. **B** = a choice about what the prototype covers or how it behaves (yours). **C** = needs a clinician or PA specialist.

### 3.1 Aetna CPB 0685: bevacizumab (`aetna-cpb-0685--bevacizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Are the labels I.E, I.I, II.A.1 and II.C correct? (They aren't printed in the text; they come from the page's list numbering.) | A | **Confirmed.** Recomputed from the HTML nesting and the page CSS (`OL LI` upper-roman → `OL OL LI` upper-alpha → decimal). Criteria for Initial Approval = I: A Ampullary, B Appendiceal, C CNS, D Cervical, **E "Colorectal cancer, including appendiceal adenocarcinoma, and anal adenocarcinoma;"**, F Endometrial, G Hepatocellular, H Mesothelioma, **I "Non-small cell lung cancer (NSCLC) - for treatment of recurrent, unresectable, advanced, or metastatic non-squamous NSCLC;"**. Continuation of Therapy = II: **A.1** "There is no evidence of unacceptable toxicity or disease progression while on the current regimen; or"; **C** "All other indications - …". Not checked visually: to see it yourself, open the URL in `data/sources.md` and count the letters. | Accept. | Accept |
| 2 | Should the "Experimental, Investigational, or Unproven" (E/I/U) statements be treated as exclusions? | B | The page has no "Exclusions" heading. Its E/I/U section is its own list (I–IV); item I is a bulleted list that includes "Squamous cell carcinoma of the lung" (Confirmed). Treating them as exclusions means an order that matches one (squamous lung, bevacizumab + cetuximab/panitumumab, bevacizumab + pemetrexed maintenance) comes out **Not met** with the E/I/U quote as the reason. | **Treat as exclusions**, as the file does. Aetna's wording ("experimental, investigational, or unproven") is a firm "not covered", so the effect is right. Trade-off: the UI calls it an "exclusion" when Aetna doesn't use that word; showing the section name in the citation covers that. | Treat as exclusions |
| 3 | Does I.E (colorectal) really state no line of therapy, stage, regimen or biomarker? | A | **Confirmed.** The whole item reads "Colorectal cancer, including appendiceal adenocarcinoma, and anal adenocarcinoma;". Nothing else. The only CRC-related limit elsewhere is E/I/U item II (no combination with cetuximab or panitumumab), which the file has as EIU-II. Golden case G7 ("Not found in the policy") rests on this. | Accept. | Accept |
| 4 | Add continuation rule II.A.2 (bevacizumab continued with erlotinib, T790M negative)? | B | Confirmed text: "The requested medication will be used as continuation of therapy in combination with erlotinib when both of the following criteria are met: Disease is T790M negative; and There is no evidence of unacceptable toxicity." Erlotinib isn't an in-scope drug, and continuation rules aren't evaluated by the current workflow anyway. | **Don't add.** Trade-off: the file shows only one of the two continuation routes for NSCLC, so it isn't a complete record of NSCLC renewal. That only matters if reauthorization is ever added. | Don't add |
| 5 | Can this document tell us whether Aetna prefers a particular bevacizumab biosimilar? | A | **Confirmed: it can't.** "Aetna commercial plans may require a trial of a lower-cost drug (preferred medication)… For a list of preferred drugs, refer to the Aetna Commercial Clinical Program Summary." That summary isn't in `data/policies/`. | Leave `product_criteria` empty. Record it as a known gap in `docs/05-production-readiness.md` (production would need Aetna's preferred-drug list). Adding the summary as a new source would be your call. | Add the sunnary as a new source |
| 6 | Avzivi (bevacizumab-tnjn) is covered but isn't in the file's HCPCS list. | A | **Confirmed.** The codes table lists "Bevacizumab-tnjn (Avzivi) –no specific code", then J9035, Q5107, Q5118, Q5126, Q5129, Q5160, which match the file exactly. | Leave it out; don't invent a code. An Avzivi order won't match this file, so it won't be evaluated automatically. | Accepted |
| 7 | The dosing lines (FOLFOX4, bolus-IFL, carboplatin + paclitaxel) are dosing, not coverage rules? | A | **Confirmed.** They sit under the separate "Dosage and Administration" heading (e.g. "10 mg/kg every 2 weeks with FOLFOX4"), not under "Criteria for Initial Approval". The I.I and I.E criteria name no regimen or line of therapy. | Don't read them as line-of-therapy requirements. | Accepted |

### 3.2 Aetna CPB 0890: pembrolizumab (`aetna-cpb-0890--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Are the labels I.B, II.H, II.U.1, II.U.1.c and III.B correct? | A | **Confirmed.** Recomputed the same way as 3.1 #1. Exclusions: I.A "Pediatric members with TMB-H central nervous system cancers;", **I.B** "Members who have experienced disease progression while on … PD-1 or PD-L1 inhibitor therapy…". Initial approval: **II.H** Colorectal (8th item), **II.U** NSCLC (21st item), whose first sub-item **U.1** has sub-points a (single agent PD-L1+), b (maintenance), **c (pemetrexed + carboplatin/cisplatin, nonsquamous)**, d (squamous). Continuation: III.A adjuvant, **III.B** NSCLC/HNSCC/…/MSI-H. The PDF print is image-only and can't be read here; the HTML is the source of record. | Accept. | Accepted |
| 2 | Should Keytruda Qlex (J9277) get its own criteria with the Qlex sections' wording? | B | All four differences the extractor listed are **confirmed** in the text, e.g. Qlex I.B ends "…PD-1 or PD-L1 inhibitor therapy." with no melanoma carve-out; Qlex NSCLC is **II.B** (II.B.1.a–d), not II.U. For our cancers the *rules* are the same, but a J9277 case would **cite the Keytruda section (II.U.1.c), not the Qlex one (II.B.1.c)**. That matters for golden case G6 (Keytruda → Qlex). | **Give J9277 its own cited sections**, so every citation points to the section for the product actually ordered. Options: (a) leave as is and note the limitation (no work; citations slightly wrong for Qlex); (b) a separate Qlex criteria set (most accurate, but files are keyed by policy + drug, so this may need a small design change); (c) per-code section overrides inside this file (also a schema change). Claude can scope (b) vs (c) if you want. | Implement b |
| 3 | Driver-mutation rule says "(unless testing is not feasible due to insufficient tissue)". How should the agent treat a chart that says this? | C | Prototype: route to Needs human review (fail-safe). Production: needs a clinical reviewer. Today the file gives the AI the quoted text, exception included, and no explicit rule, so the result isn't fixed: it could be "missing evidence" (a document request) or "unknown" (human review). | Make it explicitly human review in the prototype. | Accepted |
| 4 | Can this document tell us whether Aetna requires a preferred alternative before pembrolizumab? | A | **Confirmed: it can't.** Same "Brand Selection" paragraph as 3.1 #5, pointing to the Aetna Commercial Clinical Program Summary, which isn't in the corpus. | Leave `product_criteria` empty; record it as a production gap. | Add the required program summary document policy |
| 5 | Continuation III.B caps treatment at "up to 24 months of continuous use". How should the agent check it? | B | Cap **confirmed** verbatim. The current workflow doesn't evaluate continuation criteria at all, and the PRD only covers initial PA requests, so today the cap is never checked. | **Prototype: leave it as recorded and unevaluated**, and list "reauthorization rules (e.g. 24-month cap) not evaluated" in `docs/05-production-readiness.md`. Production would need a treatment-start-date evidence tag. Trade-off: a renewal request would be judged on initial criteria only. | Accepted |
| 6 | II.U.1.b (maintenance: single agent or with pemetrexed) wasn't extracted. Is it OK that a maintenance order goes to human review? | B | Confirmed text: "The requested medication will be used as single agent or in combination with pemetrexed for maintenance therapy". The applies_when for the only NSCLC indication needs pemetrexed **and** carboplatin/cisplatin, so pembrolizumab + pemetrexed alone matches nothing → Needs human review (the code raises `NoMatchingIndication`). | **Accept** for the prototype: it's safe and keeps scope small. Trade-off: a common real-world order never gets an automatic answer. See also §4 finding 1. | Accepted |

### 3.3 UHC Oncology Medication policy: bevacizumab (`uhc-oncology-medication--bevacizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | The IDs (DSC-crc, DSC-nsclc, PPC-intolerance, PPC-attestation) are made up by the extractor, not printed in the PDF? | A | **Confirmed.** The "Diagnosis-Specific Criteria" (page 4) and "Preferred Product Criteria" (page 2) sections are plain paragraphs and bullets with no numbering. | Accept. The citations rely on the section name and page, which are correct. | Accepted |
| 2 | In the Oncology Products table, is Mvasi preferred and the other five non-preferred? | A | **Confirmed.** The layout-preserving extraction keeps the columns: "Preferred Oncology Product · Non-Preferred Oncology Product · Indications", then "Mvasi (bevacizumab-awwb)" in the first column and Avastin, Zirabev, Alymsys, Vegzelma, Jobevne in the second, "All oncology indications" (page 2). | Accept. Optional: glance at PDF page 2, first table row. | Accepted |
| 3 | Are patients already on a non-preferred bevacizumab (e.g. brand Avastin) exempt from the preferred-product rule? | C | Prototype: route to Needs human review (fail-safe). Production: needs a clinical reviewer (PA specialist). The policy says only "Members new to therapy will be required to utilize the UnitedHealthcare preferred oncology product unless they meet the criteria in this section." (page 2). Not found in the document: any rule for established patients. **Today the agent applies the preferred-product rule to every non-preferred order**, new or established. | Keep today's behaviour (it's conservative), but have the result note that a patient already on therapy may be treated differently, so the coordinator checks. | Accept |
| 4 | Avzivi isn't named in UHC's table. How is it treated? | A | **Confirmed.** Not named anywhere in the policy. Page 4: an FDA-approved product "not listed by name in this policy will be considered non-preferred until reviewed by UnitedHealthcare P&T committee." | Leave it out (no HCPCS code to match). If it's ever added, it belongs with the non-preferred products. | Accept |
| 5 | UHC defers to NCCN. The FDA-label stand-in names only carboplatin + paclitaxel for NSCLC. What happens with carboplatin + pemetrexed + bevacizumab? | B | FDA 1.2 **confirmed**: "Avastin, in combination with carboplatin and paclitaxel, is indicated for the first-line treatment…". PRD FR-4a already decides this: "If the FDA label doesn't support the indication, the result is Unknown" → Needs human review. | **Confirm that FR-4a applies**: no "Met (FDA-label stand-in)" for a regimen the label sentence doesn't name. Trade-off: some regimens NCCN probably lists go to a person rather than being approved automatically; that's the safe direction. | Accepted |
| 6 | The Tecentriq + Mvasi row (liver cancer) wasn't extracted. | A | **Confirmed** out of scope: the row's indication is "Hepatocellular carcinoma: combination systemic therapy" (page 3). | Accept. | Accepted |

### 3.4 UHC Oncology Medication policy: pembrolizumab (`uhc-oncology-medication--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | The IDs (DSC-nsclc, DSC-crc) are assigned by the extractor? | A | **Confirmed**, same as 3.3 #1. | Accept. | Accepted |
| 2 | No preferred alternative to pembrolizumab for our cancers. Is the table read correctly? | A | **Confirmed.** In the layout extraction, Keytruda and Keytruda Qlex sit in the **Preferred** column of the row whose non-preferred product is "Opdivo (nivolumab) + Yervoy (ipilimumab)" and whose indication is "Non-small cell lung cancer: advanced or metastatic, monotherapy, PD-L1 expression positive ≥ 50%". They're **non-preferred** only to Loqtorzi (nasopharyngeal cancer) and Libtayo (skin squamous cell cancer), both out of scope (page 3). The cells are vertically centred, so the rows are offset in text. | Accept. Optional: glance at PDF page 3, which takes under a minute. | Accepted |
| 3 | J9277 (Keytruda Qlex) isn't in UHC's Applicable Codes. Does the policy apply to it? | A | **Confirmed** that J9277 is absent (codes run pages 4–6; J9271 is on page 5). But the document still supports applying it: Keytruda Qlex is named in the Oncology Products table (page 3), and the code list "is provided for reference purposes only and may not be all inclusive" (page 4). UHC's PA page also covers "Injectable chemotherapy drugs (J9000-J9999)". | Keep J9277 in the file. | Accepted |
| 4 | The NSCLC stand-in only covers FDA 1.2's setting (first-line, metastatic, nonsquamous, pemetrexed + platinum, no EGFR/ALK). Other settings go to human review. OK? | B | FDA 1.2 **confirmed**: "…with no EGFR or ALK genomic tumor aberrations." The FDA sentence names only EGFR and ALK; Aetna also names RET and ROS1. Using EGFR/ALK only for UHC is faithful to the stand-in. | **Accept.** Trade-off: squamous, single-agent PD-L1 and pre-/post-surgery orders get no automatic answer for UHC. | Accepted |
| 5 | FDA 1.9 (MSI-H/dMMR colorectal) states no line of therapy or single-agent use? | A | **Confirmed.** "KEYTRUDA is indicated for the treatment of patients with unresectable or metastatic MSI-H or dMMR colorectal cancer (CRC) as determined by an FDA-authorized test". | Accept. See §4 finding 3 on "FDA-authorized test". | Accepted |
| 6 | "UHC will cover all chemotherapy agents for individuals under the age of 19" wasn't extracted. OK? | B | Confirmed verbatim (page 4). All synthetic patients are adults. | **Don't extract.** Trade-off: a child's case would be judged on adult rules, but children are out of the demo set. | Accepted |

## 4. Spot-check findings

1. **Aetna 0890: in-scope NSCLC routes not extracted, and not listed in its open questions.** II.U.1.a "single agent for PD-L1 positive disease", II.U.1.d "…carboplatin and either paclitaxel or albumin-bound paclitaxel for squamous cell histology", II.U.2 (neoadjuvant, before surgery) and II.U.3 (adjuvant, after surgery). Same cancer and drug as our scope. Today these orders match no indication → Needs human review. That's safe, but it isn't stated anywhere. *Recommendation:* add a one-line note to the file's open questions (or the production-readiness doc) so the gap is visible. (Type B; your call.)
2. **Aetna 0685 and 0890: `continuation` entries are recorded but never used.** `_items` in `backend/app/workflow/evaluate.py` evaluates indications, exclusions and preferred-product rules only. This is consistent with the PRD (initial PA requests only), but a reader of the criteria files could assume renewal rules are checked. *Recommendation:* say so in `docs/05-production-readiness.md`.
3. **UHC pembrolizumab, DSC-crc:** the stand-in sentence requires MSI-H/dMMR "as determined by an FDA-authorized test", but `evidence_needed` only asks for the result (`biomarker:MSI|biomarker:MMR`), not the test used. Minor: in practice the AI may accept any MSI/MMR result. *Recommendation:* accept for the prototype; note it for production.

No quote, section label or page number differed from the source. No in-scope exclusion was missing.

## 5. Terms

| Term | Plain meaning |
|---|---|
| **PA (prior authorization)** | The insurer's approval needed *before* a treatment is given. Like a Sun Life/Manulife "prior approval" form, or Ontario's Exceptional Access Program request. (A *claim* is the bill sent *after* treatment.) |
| **Precertification** | Aetna's word for PA. |
| **Payer / plan** | The insurer (UHC, Aetna) and the member's specific policy with them. |
| **Commercial plan** | Insurance through an employer or bought privately, not government (Medicare/Medicaid). |
| **Individual Exchange** | Plans people buy themselves on the government marketplace (ACA). Out of scope here. |
| **Medical benefit** | Drugs given in a clinic (e.g. IV infusions) and billed under medical coverage, not the pharmacy card. |
| **CPB (Clinical Policy Bulletin)** | Aetna's published coverage rules for one drug or service. |
| **HCPCS code (J-code, Q-code)** | The billing code for a drug, e.g. J9271 = Keytruda IV, J9277 = Keytruda Qlex, Q5107 = Mvasi. |
| **Biosimilar** | A near-identical, usually cheaper, copy of a biologic drug, e.g. Mvasi for Avastin. Ontario has similar biosimilar-switching policies. |
| **Preferred / non-preferred product** | The insurer's favoured product in a drug group. A non-preferred one needs extra justification. |
| **Intolerance / contraindication** | The patient had a bad reaction to a drug / has a medical reason not to take it. |
| **Physician attestation** | The doctor's signed statement, here that the same problem wouldn't happen with the other product. |
| **P&T committee** | Pharmacy & Therapeutics committee: the insurer's panel that decides which drugs are preferred. |
| **Step therapy / "trial of a lower-cost drug"** | Trying a cheaper drug first before the insurer pays for a costlier one. |
| **Aetna Commercial Clinical Program Summary** | Aetna's separate list of preferred drugs. Not in our documents. |
| **NCCN / NCCN Compendium** | National Comprehensive Cancer Network: US expert cancer-treatment guidelines; the Compendium lists which drug uses they support. Paid content, so not in our corpus. (Comparable to Cancer Care Ontario's regimen guidance.) |
| **Categories of Evidence (1, 2A, 2B, 3)** | NCCN's strength rating. UHC covers 1/2A/2B; 3 = not covered. |
| **FDA label / "stand-in"** | The official US drug approval text listing approved uses. We use it in place of NCCN, which we can't access (PRD FR-4a). |
| **Indication** | A disease or situation a drug is approved or covered for. |
| **Exclusion** | A situation where the insurer won't cover the drug even if the indication fits. |
| **E/I/U (experimental, investigational, or unproven)** | Aetna's label for uses it won't cover because the evidence isn't good enough. |
| **Continuation of therapy / reauthorization** | Renewing an approval for a patient already on the drug. Rules differ from the first approval. |
| **Unacceptable toxicity** | Side effects too severe to continue. |
| **Disease progression** | The cancer grew or spread despite treatment. |
| **NSCLC** | Non-small cell lung cancer, the most common lung cancer type. |
| **Squamous / non-squamous (histology)** | Histology = what the cells look like under the microscope. NSCLC splits into squamous and non-squamous types, and covered drugs differ. |
| **SCLC** | Small cell lung cancer: a different lung cancer, out of scope. |
| **CRC** | Colorectal cancer (colon or rectum). Appendiceal and anal adenocarcinoma are close relatives, grouped with it by Aetna. |
| **Adenocarcinoma** | Cancer starting in gland cells. |
| **HCC / cSCC / nasopharyngeal cancer** | Liver cancer / skin squamous cell cancer / cancer behind the nose. All out of scope. |
| **Metastatic, advanced, recurrent, unresectable** | Spread to other organs / far along / came back / can't be removed by surgery. |
| **Neoadjuvant / adjuvant** | Treatment before surgery / after surgery. |
| **Line of therapy (first-line, second-line, subsequent)** | Which treatment in sequence this is: first treatment, next after that failed, and so on. |
| **Maintenance therapy** | Ongoing, lighter treatment after the main course, to keep the cancer controlled. |
| **Regimen / single agent / monotherapy / combination** | The full set of drugs given together / one drug alone (monotherapy means the same) / several drugs together. |
| **Pembrolizumab (Keytruda, Keytruda Qlex)** | An immunotherapy drug. Keytruda is IV; Keytruda Qlex is an under-the-skin version with a different code. |
| **Bevacizumab (Avastin)** | A drug that blocks tumour blood-vessel growth. Biosimilars: Mvasi, Zirabev, Alymsys, Vegzelma, Jobevne, Avzivi. |
| **Carboplatin, cisplatin ("platinum")** | Platinum-based chemotherapy drugs. |
| **Pemetrexed, paclitaxel** | Chemotherapy drugs often combined with platinum in lung cancer. |
| **FOLFOX / FOLFIRI / bolus-IFL** | Colorectal chemotherapy combinations (fluorouracil-based, with oxaliplatin or irinotecan). |
| **Erlotinib** | A pill targeting EGFR-mutated lung cancer. Out of scope. |
| **Cetuximab, panitumumab** | Antibody drugs for colorectal cancer. Aetna won't cover them combined with bevacizumab. |
| **PD-1 / PD-L1 inhibitor** | The immunotherapy class pembrolizumab belongs to. PD-L1 is also a test showing how much of the target the tumour has (e.g. "≥ 50%"). |
| **Biomarker** | A lab-test result about the tumour that guides drug choice. |
| **Driver mutation / gene fusion (EGFR, ALK, RET, ROS1)** | Gene changes that drive some lung cancers. Patients with them get targeted pills instead of pembrolizumab. "Exon 19 deletion" and "L858R" are specific EGFR changes. |
| **T790M** | An EGFR change linked to resistance to erlotinib. |
| **Insufficient tissue** | The biopsy sample was too small to run the gene tests. |
| **MSI-H / dMMR** | Microsatellite instability-high / mismatch repair deficient: the tumour can't fix DNA copying errors, which makes immunotherapy work well. |
| **POLE/POLD1, TMB, mut/Mb, ultra-hypermutated** | Another DNA-repair defect / tumour mutational burden (number of mutations, per megabase of DNA) / an extremely high count (here > 50 mut/Mb). |
| **FDA-authorized test** | A lab test the FDA has cleared for that purpose. |

## 6. Round 2 (2026-11-30): changes from Maitri's decisions

Prepared 2026-11-30 by the `criteria-checker` subagent (Claude). It did not write these changes. Sections 1–5 above are left as they were. **Nothing here is reviewed or approved until Maitri signs off.**

### 6.1 Summary

- **Checked:** only what is new or changed since round 1 (`git diff -- data/criteria`, `git status`).
  - `aetna-cpb-0685--bevacizumab.yaml`: 4 new preferred-product rules (CPS-avastin, CPS-jobevne, CPS-vegzelma, CPS-zirabev) quoting the **Aetna Commercial Clinical Program Summary** (new source, October 2026). Old open questions turned into "Decided" lines.
  - `aetna-cpb-0890--pembrolizumab.yaml`: J9277 (Keytruda Qlex) removed. `human_review_if` added to the driver-mutation rule. New notes on the summary's Immune Checkpoint Inhibitors (ICI) table.
  - `aetna-cpb-0890--pembrolizumab-qlex.yaml` (**new**): J9277 only, citing the CPB's Keytruda Qlex sections.
  - `uhc-oncology-medication--bevacizumab.yaml`: a `caution` note on both preferred-product rules. Open questions turned into "Decided" lines.
  - `uhc-oncology-medication--pembrolizumab.yaml`: J9277 removed. Open questions turned into "Decided" lines.
  - `uhc-oncology-medication--pembrolizumab-qlex.yaml` (**new**): J9277 only. The FDA-label stand-in quotes the **Keytruda Qlex** label (new source).
- **How it was checked:**
  - The project's own quote check (`scripts/check_criteria.py`) passes for all 6 files.
  - Separately, I re-read the parsed text of CPB 0890, CPB 0685, the summary and the Qlex label (`dump_policy_text.py`), and counted how often each quote appears.
  - I recomputed the Qlex section labels from the HTML list nesting.
  - For the summary's table columns, I read each piece of text with its **x/y position on the page**: `pypdf`'s text visitor, which returns the text runs in content-stream order (the order they are drawn), each with its position. `pdftotext -layout` lines the column headers up correctly, but it puts cells on the wrong rows, because the cells are vertically centred. So I used it only for the header positions.
- **Open questions in this round: 25.** A (source check) **18** · B (scope or product decision) **6** · C (clinical judgement) **1**.
- **A-checks: 18 Confirmed, 0 Differ.**
- **Spot-check:** no quote, label, page or HCPCS code differs from the source. **4 minor findings** (§6.8). None is urgent.

**Kinds**, as before: **A** = settled by reading the document. **B** = your choice about how the prototype behaves. **C** = needs a clinician or PA specialist.

### 6.2 Aetna CPB 0685: bevacizumab (`aetna-cpb-0685--bevacizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Did the analyst read the summary's table columns right (Mvasi and Alymsys preferred; Avastin, Jobevne, Vegzelma and Zirabev point to them)? | A | **Confirmed**, from text positions. **Column:** "Preferred Alternative" cells start at x≈317–318 on every page (e.g. "See Autoimmune Infused" at x=318 on p. 1). The Site of Care "Y" is at x=473. **Rows:** p. 1 "Alymsys Oncology Q5126 Y" with "* (not indicated for ocular" at x=318, same y=77. p. 11 "Mvasi … Oncology Q5107 Y" with "* (not indicated for ocular" at x=317, y=545. p. 2 "Avastin Oncology J9035 Y" with "Oncology Indications: Alymys," at x=317, y=402. p. 9 Jobevne Q5160, p. 17 Vegzelma Q5129 and p. 19 Zirabev Q5118 each have "Alymsys, Mvasi" at x=317 on the same y. Legend (p. 1): "* preferred medication". | Accept. Optional check by eye: PDF pages 2 and 11. | Accept |
| 2 | "Alymys" in the Avastin row: is that the document's own spelling? | A | **Confirmed.** "Alymys" appears **once** in the whole summary, in the p. 2 Avastin row. "Alymsys" appears 5 times elsewhere. It is a typo in the source, and the file quotes it as printed. | Accept reading it as Alymsys (Q5126). | Accept |
| 3 | Is it right to skip the second, eye-condition Avastin row? | A | **Confirmed.** p. 2: "Avastin Ophthalmic medical injectables J9035 N *Preferred for ocular indications". CPB 0685 covers "Non-Ocular Indications" only. | Accept. | Accept |
| 4 | Does CPB 0685 or the summary give any route for still approving a non-preferred bevacizumab (e.g. intolerance or a doctor's statement)? | A | **Confirmed: none.** CPB 0685 "Brand Selection for Medically Necessary Indications for Commercial Medical Plans", in full on this point: "Aetna commercial plans may require a trial of a lower-cost drug (preferred medication) that is at least as likely to produce equivalent therapeutic results before approving coverage for a higher-cost drug within the same therapeutic class. For a list of preferred drugs, refer to the Aetna Commercial Clinical Program Summary." I searched both documents for "intoleran", "contraindicat", "exception" and "new to": no route for bevacizumab. This differs from UHC, which has the intolerance and attestation rules. | Accept. | Accept |
| 5 | Is the evidence tag `prior_therapy:preferred_product` (a documented trial of Mvasi or Alymsys) right, and what should an unmet rule produce? | B | The tag comes from the CPB sentence in #4, not from the summary row. That sentence says "**may** require", so Aetna keeps discretion. With no exception route, an Avastin order with no prior Mvasi or Alymsys trial will come out **Not met**, even if the doctor has a reason. | **Accept the tag.** Let an unmet result take the "doesn't meet" branch, with Mvasi and Alymsys as the alternatives, and add a `caution` like UHC's: "Aetna's wording is 'may require'; no exception route is stated." Trade-off: without the note, staff may treat a soft rule as a hard denial. | Accept |
| 6 | Does the preferred-product rule apply to patients already on a non-preferred bevacizumab? | C | Prototype: route to Needs human review (fail-safe). Production: needs a clinical reviewer. Not found in the document: the summary and CPB 0685 give no rule for established patients. **Today the CPS rules apply to every non-preferred order and have no `caution`**, unlike the UHC rules you decided in 3.3 #3. | For consistency, add the same "check whether the patient is established on therapy" `caution` to the four CPS rules. | Accept |
| 7 | The summary lists Avzivi under unclassified codes. Does that change your decision to leave it out? | A | **Confirmed.** p. 2: "Avzivi Oncology" with "J3490, J3590, J9999, C9399", "Y", "Alymsys, Mvasi (Not indicated for ocular conditions)". These are catch-all codes shared by many drugs. | Keep it out, as decided. | Accept |

### 6.3 Aetna CPB 0890: Keytruda IV (`aetna-cpb-0890--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Was J9277 cleanly moved out? | A | **Confirmed.** `hcpcs: [J9271]`. `config/payers.yaml` maps J9277 to `pembrolizumab-qlex`, which has its own Aetna and UHC coverage rows. | Accept. | Accept |
| 2 | The `human_review_if` phrase "unless testing is not feasible due to insufficient tissue" appears several times in the CPB. Is it tied to the right rule? | A | **Confirmed verbatim; it appears 6 times:** Keytruda II.U.1, II.U.2 and II.U.3, and Qlex II.B.1, II.B.2 and II.B.3. So the automatic check only proves the phrase exists somewhere in the CPB. It is still tied to II.U.1, because it is also part of the criterion's own `text`, and that `text` was checked. | Accept. See §6.8 #2 for a cheap way to make the check prove it. | Accept |
| 3 | In the ICI table (p. 20), is Keytruda IV really preferred for metastatic NSCLC? | A | **Confirmed**, from text positions. The row label "Non-Small Cell Lung Cancer - Metastatic" is at y=347. At x=278 (**NonPreferred**): Imfinizi, Imjudo, Opdivo, Opdivo Qvantig and "Ye r v o y" (Yervoy), y=372–322. At x=404 (**Preferred**): **Keytruda IV** (y=366), Libtayo, Tecentriq and Tecentriq Hybreza. Keytruda IV is also Preferred in the "NSCLC - Adjuvant" row. The table has no colorectal row: "colorectal", "MSI" and "dMMR" are not found anywhere in the summary. | Accept: no `product_criteria`. Optional check by eye: PDF p. 20. | Accept |
| 4 | The table covers only metastatic (and adjuvant) NSCLC, not "recurrent, advanced" disease or colorectal cancer. Is no product rule still right? | B | Keytruda IV is never non-preferred in any NSCLC row. The page says only: "The preferred drug may vary based on the specific cancer being treated." Not found in the document: any preference for colorectal cancer. | **Accept: no product rule.** Trade-off: if Aetna later adds a colorectal row, the file won't know about it. Note it in `docs/05-production-readiness.md` (preferred-drug lists change). | Accept |

### 6.4 Aetna CPB 0890: Keytruda Qlex (`aetna-cpb-0890--pembrolizumab-qlex.yaml`, new)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Are the Qlex labels I.B, II.B.1, II.B.1.c, II.H and III.B correct? | A | **Confirmed.** I recomputed them by walking the first `<ol>` after the heading "Pembrolizumab and Berahyaluronidase alfa-pmph (Keytruda Qlex)". None of the page's 114 lists sets its own start number, so the numbering restarts at I. Results: I Exclusions: A pediatric TMB-H CNS, **B** progression on PD-1/PD-L1. II Initial approval: A Cutaneous Melanoma, **B** NSCLC → **B.1** "For treatment of recurrent, advanced, or metastatic NSCLC…", with a single agent PD-L1+, b maintenance, **c** "…pemetrexed and either carboplatin or cisplatin for nonsquamous cell histology", d squamous. **H** "Colorectal Cancer - as a single agent…". III Continuation: A Adjuvant, **B** "NSCLC, HNSCC, MSI-H or dMMR Cancers…". Not checked visually; the PDF print is image-only. | Accept. To see it yourself: open the CPB URL, scroll to the Keytruda Qlex heading and count. | Accept |
| 2 | Some Qlex quotes are word for word the same as the Keytruda ones. Can the check prove they came from the Qlex section? | A | **Confirmed: it can't for 2 of them.** II.B.1-stage and II.B.1.c each appear **twice** (once in Keytruda, once in Qlex). The other quotes appear **only** in the Qlex sections: I.B (1×, ends "inhibitor therapy."), II.B.1-drivers (1×; the whole fragment, starting "metastatic NSCLC when there are no" and with the comma in "L858R mutations, or ALK"), II.H (1×) and III.B (1×). The labels for the two shared quotes rest on #1. | Accept. Because the parsed text keeps Keytruda and Qlex as separate sections ("… (Keytruda Qlex) > Criteria for Initial Approval"), the check could be made to prove it (§6.8 #2). | Accept |
| 3 | Is Keytruda Qlex named in Aetna's ICI table? | A | **Confirmed: no.** "Qlex" appears **once** in the whole summary: p. 9 "Keytruda Qlex Oncology J9277 Y See Immune Checkpoint Inhibitors Drug List". It is not named on p. 20. | (Decision in #4.) | Accept |
| 4 | So, for Aetna, is Qlex preferred, non-preferred or neither? What should the agent do? | B | The summary sends you to a list that doesn't name Qlex. It could mean Aetna treats it like Keytruda IV, or that it hasn't been reviewed yet. Options: **(a)** no product rule (today; Qlex is judged on clinical criteria only); **(b)** (a) plus a `caution`: "Qlex is not named in Aetna's ICI list; check preference before acting"; **(c)** send every Aetna Qlex order to human review. | **(b).** It is cheap, consistent with your UHC caution decision and keeps golden case G6 working. Trade-off: (c) is safer but gives no automatic answer for Qlex at all. | Accept |
| 5 | Is the `human_review_if` on II.B.1-drivers verbatim and in the Qlex text? | A | **Confirmed.** It appears in Qlex II.B.1, II.B.2 and II.B.3, and inside this criterion's own `text`. | Accept. | Accept |
| 6 | Apply your Keytruda decisions to Qlex too: maintenance (II.B.1.b) not extracted, the 24-month cap recorded but not checked, and II.B.1.a/d, II.B.2 and II.B.3 not extracted? | B | The Qlex texts **match** the Keytruda ones on these points, e.g. III.B "for continued treatment (up to 24 months of continuous use) in members requesting reauthorization for NSCLC, HNSCC, MSI-H or dMMR cancers…". The file applies your 3.2 #5 and #6 decisions "the same way", but you made those decisions for the Keytruda file. | **Accept** the same decisions for Qlex. Trade-off: none new. | Accept |

### 6.5 UHC Oncology Medication policy: bevacizumab (`uhc-oncology-medication--bevacizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Is the new `caution` text clearly a reviewer note, not presented as a policy quote? | A | **Confirmed.** It sits in the `caution` field, which `docs/02-design.md` §6.3 defines as "a reviewer's note shown with the result … Not a policy quote, so not quote-checked", and the code skips it in the quote check. Its wording is not in the PDF, and it is not in quotation marks. It fairly sums up p. 2: "Members new to therapy will be required to utilize the UnitedHealthcare preferred oncology product unless they meet the criteria in this section." Note: Claude wrote this wording from your 3.3 #3 decision. Task 8 must show it labelled as a note. | Accept. | Accept |
| 2 | Do the new "Decided 2026-11-30" lines match what you wrote in 3.3? | A | **Confirmed**: IDs (#1), established patients and caution (#3), Avzivi (#4), FR-4a (#5). #2 and #6 were accepted source checks and were dropped without a "Decided" line, which is fine. | Accept. | Accept |

### 6.6 UHC Oncology Medication policy: Keytruda IV (`uhc-oncology-medication--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Was J9277 cleanly removed, and do the "Decided" lines match 3.4? | A | **Confirmed.** `hcpcs: [J9271]`. The "Decided" lines match 3.4 #1, #2, #4 and #6. The J9277 point (#3) moved to the Qlex file. | Accept. | Accept |

### 6.7 UHC Oncology Medication policy: Keytruda Qlex (`uhc-oncology-medication--pembrolizumab-qlex.yaml`, new)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Are the Qlex label sections (1.2 NSCLC, 1.7 colorectal) and their quotes right? | A | **Confirmed.** The Qlex label has "1.2 Non-Small Cell Lung Cancer": "KEYTRUDA QLEX, in combination with pemetrexed and platinum chemotherapy, is indicated for the first-line treatment of adult patients with metastatic nonsquamous non-small cell lung cancer (NSCLC), with no EGFR or ALK genomic tumor aberrations." It has "1.7 Microsatellite Instability-High or Mismatch Repair Deficient Colorectal Cancer": "KEYTRUDA QLEX is indicated for the treatment of adult patients with unresectable or metastatic MSI-H or dMMR colorectal cancer (CRC) as determined by an FDA-authorized test". On the Keytruda label, the same colorectal indication is 1.9. | Accept. | Accept |
| 2 | Does the Qlex label really say "adult patients" where the Keytruda label doesn't? | A | **Confirmed.** Keytruda 1.2 and 1.9 say "treatment of patients with…". Qlex 1.2 and 1.7 say "adult patients". "Adult" appears 19 times in the Qlex indications. | (Decision in #3.) | Accept |
| 3 | Should the agent check the patient's age for Qlex? | B | The FDA approved Qlex for adults only in these uses. All synthetic patients are adults, so it changes no demo result. | **No age check in the prototype**, but list it in `docs/05-production-readiness.md`. Trade-off: a child's Qlex order would wrongly look covered. | Accept |
| 4 | J9277 isn't in UHC's code list. Is it still right to apply the policy to Qlex? | A | **Confirmed**, as decided in 3.4 #3. J9277 is not in the codes (J9271 is). "Keytruda Qlex (pembrolizumab and…" appears 3 times in the Oncology Products table. The code list "is provided for reference purposes only and may not be all inclusive" (p. 4). | Accept. | Accept |
| 5 | Apply your UHC Keytruda decisions to Qlex too: NSCLC limited to the label 1.2 setting, no product rule, under-19 rule not extracted? | B | Same policy text. The label 1.2 setting is the same apart from "adult". You made those decisions for the Keytruda file. | **Accept** the same decisions for Qlex. | Accept |

### 6.8 Spot-check findings (round 2)

1. **Aetna CPS rules have no `caution`, while the matching UHC rules do.** Neither payer states a rule for established patients (see 6.2 #6). This is an inconsistency, not an error.
2. **`human_review_if` and shared quotes are checked against the whole document, not the cited section.** The phrase appears 6× in CPB 0890, and 2 Qlex quotes also appear in the Keytruda section. Today the labels are right (6.3 #2, 6.4 #1–2), but the check can't prove it. *Option (yours):* also require `human_review_if` to be part of the criterion's own `text`, and check quotes against the cited parsed section. Trade-off: a small code change in Task 4.
3. **`as_of: 2026-11-29` in `aetna-cpb-0685--bevacizumab.yaml`**, but it now also quotes the summary, which was retrieved 2026-11-30 (`data/sources.md`). This only matters if `as_of` is meant to cover every cited source.
4. **The CPS `section` labels say "Medication table".** The PDF prints no table title; the header row is "Medication Name Therapeutic Class HCPCS Code Precert Required Preferred Alternative Site of Care". The column, row and page in each label are correct.

All six CPB 0685 codes are covered: preferred Q5107 (Mvasi) and Q5126 (Alymsys); a CPS rule for each of J9035, Q5118, Q5129 and Q5160 (Task 4 AC11). No in-scope rule was found missing beyond those already listed in the files' open questions.

### 6.9 New terms

| Term | Plain meaning |
|---|---|
| **Aetna Commercial Clinical Program Summary** | Aetna's list of drugs given in clinics, showing which need precertification and which product Aetna prefers. Now in our documents (October 2026). Replaces the round 1 entry "Not in our documents". |
| **Preferred Alternative column / "\*" legend** | In the summary, the product Aetna wants used instead. A "\*" means "this is itself a preferred medication". |
| **ICI (immune checkpoint inhibitor)** | The immunotherapy class that includes Keytruda, Opdivo, Libtayo, Tecentriq, Imfinzi, Yervoy and Imjudo. Aetna's ICI table picks a preferred one per cancer. |
| **Keytruda Qlex (pembrolizumab and berahyaluronidase alfa)** | Keytruda given as an injection under the skin, not an IV drip. The added enzyme lets the drug spread under the skin. Code J9277. |
| **Unclassified codes (J3490, J3590, J9999, C9399)** | Catch-all billing codes for drugs with no code of their own yet. Many drugs share them, so they can't identify one drug. |
| **Established on therapy** | A patient already receiving the drug, as opposed to "new to therapy". Insurers often let them stay on it. |
| **Evidence tag** | A label in a criteria file saying what chart fact is needed (e.g. `prior_therapy:preferred_product` = the chart shows a trial of the preferred product). |
| **`human_review_if` / `caution`** | `human_review_if`: an exception quoted from the policy; if the chart shows it, the case goes to a person. `caution`: Claude's note shown next to a result. It is not policy text. |
| **Text coordinates / content-stream order** | A PDF stores each piece of text with its x/y position, in the order it is drawn. Reading those positions shows which column a word is in when ordinary text extraction mixes up the columns. |
