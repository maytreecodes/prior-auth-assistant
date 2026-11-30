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
| 1 | Are the labels I.E, I.I, II.A.1 and II.C correct? (They aren't printed in the text; they come from the page's list numbering.) | A | **Confirmed.** Recomputed from the HTML nesting and the page CSS (`OL LI` upper-roman → `OL OL LI` upper-alpha → decimal). Criteria for Initial Approval = I: A Ampullary, B Appendiceal, C CNS, D Cervical, **E "Colorectal cancer, including appendiceal adenocarcinoma, and anal adenocarcinoma;"**, F Endometrial, G Hepatocellular, H Mesothelioma, **I "Non-small cell lung cancer (NSCLC) - for treatment of recurrent, unresectable, advanced, or metastatic non-squamous NSCLC;"**. Continuation of Therapy = II: **A.1** "There is no evidence of unacceptable toxicity or disease progression while on the current regimen; or"; **C** "All other indications - …". Not checked visually: to see it yourself, open the URL in `data/sources.md` and count the letters. | Accept. | |
| 2 | Should the "Experimental, Investigational, or Unproven" (E/I/U) statements be treated as exclusions? | B | The page has no "Exclusions" heading. Its E/I/U section is its own list (I–IV); item I is a bulleted list that includes "Squamous cell carcinoma of the lung" (Confirmed). Treating them as exclusions means an order that matches one (squamous lung, bevacizumab + cetuximab/panitumumab, bevacizumab + pemetrexed maintenance) comes out **Not met** with the E/I/U quote as the reason. | **Treat as exclusions**, as the file does. Aetna's wording ("experimental, investigational, or unproven") is a firm "not covered", so the effect is right. Trade-off: the UI calls it an "exclusion" when Aetna doesn't use that word; showing the section name in the citation covers that. | |
| 3 | Does I.E (colorectal) really state no line of therapy, stage, regimen or biomarker? | A | **Confirmed.** The whole item reads "Colorectal cancer, including appendiceal adenocarcinoma, and anal adenocarcinoma;". Nothing else. The only CRC-related limit elsewhere is E/I/U item II (no combination with cetuximab or panitumumab), which the file has as EIU-II. Golden case G7 ("Not found in the policy") rests on this. | Accept. | |
| 4 | Add continuation rule II.A.2 (bevacizumab continued with erlotinib, T790M negative)? | B | Confirmed text: "The requested medication will be used as continuation of therapy in combination with erlotinib when both of the following criteria are met: Disease is T790M negative; and There is no evidence of unacceptable toxicity." Erlotinib isn't an in-scope drug, and continuation rules aren't evaluated by the current workflow anyway. | **Don't add.** Trade-off: the file shows only one of the two continuation routes for NSCLC, so it isn't a complete record of NSCLC renewal. That only matters if reauthorization is ever added. | |
| 5 | Can this document tell us whether Aetna prefers a particular bevacizumab biosimilar? | A | **Confirmed: it can't.** "Aetna commercial plans may require a trial of a lower-cost drug (preferred medication)… For a list of preferred drugs, refer to the Aetna Commercial Clinical Program Summary." That summary isn't in `data/policies/`. | Leave `product_criteria` empty. Record it as a known gap in `docs/05-production-readiness.md` (production would need Aetna's preferred-drug list). Adding the summary as a new source would be your call. | |
| 6 | Avzivi (bevacizumab-tnjn) is covered but isn't in the file's HCPCS list. | A | **Confirmed.** The codes table lists "Bevacizumab-tnjn (Avzivi) –no specific code", then J9035, Q5107, Q5118, Q5126, Q5129, Q5160, which match the file exactly. | Leave it out; don't invent a code. An Avzivi order won't match this file, so it won't be evaluated automatically. | |
| 7 | The dosing lines (FOLFOX4, bolus-IFL, carboplatin + paclitaxel) are dosing, not coverage rules? | A | **Confirmed.** They sit under the separate "Dosage and Administration" heading (e.g. "10 mg/kg every 2 weeks with FOLFOX4"), not under "Criteria for Initial Approval". The I.I and I.E criteria name no regimen or line of therapy. | Don't read them as line-of-therapy requirements. | |

### 3.2 Aetna CPB 0890: pembrolizumab (`aetna-cpb-0890--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | Are the labels I.B, II.H, II.U.1, II.U.1.c and III.B correct? | A | **Confirmed.** Recomputed the same way as 3.1 #1. Exclusions: I.A "Pediatric members with TMB-H central nervous system cancers;", **I.B** "Members who have experienced disease progression while on … PD-1 or PD-L1 inhibitor therapy…". Initial approval: **II.H** Colorectal (8th item), **II.U** NSCLC (21st item), whose first sub-item **U.1** has sub-points a (single agent PD-L1+), b (maintenance), **c (pemetrexed + carboplatin/cisplatin, nonsquamous)**, d (squamous). Continuation: III.A adjuvant, **III.B** NSCLC/HNSCC/…/MSI-H. The PDF print is image-only and can't be read here; the HTML is the source of record. | Accept. | |
| 2 | Should Keytruda Qlex (J9277) get its own criteria with the Qlex sections' wording? | B | All four differences the extractor listed are **confirmed** in the text, e.g. Qlex I.B ends "…PD-1 or PD-L1 inhibitor therapy." with no melanoma carve-out; Qlex NSCLC is **II.B** (II.B.1.a–d), not II.U. For our cancers the *rules* are the same, but a J9277 case would **cite the Keytruda section (II.U.1.c), not the Qlex one (II.B.1.c)**. That matters for golden case G6 (Keytruda → Qlex). | **Give J9277 its own cited sections**, so every citation points to the section for the product actually ordered. Options: (a) leave as is and note the limitation (no work; citations slightly wrong for Qlex); (b) a separate Qlex criteria set (most accurate, but files are keyed by policy + drug, so this may need a small design change); (c) per-code section overrides inside this file (also a schema change). Claude can scope (b) vs (c) if you want. | |
| 3 | Driver-mutation rule says "(unless testing is not feasible due to insufficient tissue)". How should the agent treat a chart that says this? | C | Prototype: route to Needs human review (fail-safe). Production: needs a clinical reviewer. Today the file gives the AI the quoted text, exception included, and no explicit rule, so the result isn't fixed: it could be "missing evidence" (a document request) or "unknown" (human review). | Make it explicitly human review in the prototype. | |
| 4 | Can this document tell us whether Aetna requires a preferred alternative before pembrolizumab? | A | **Confirmed: it can't.** Same "Brand Selection" paragraph as 3.1 #5, pointing to the Aetna Commercial Clinical Program Summary, which isn't in the corpus. | Leave `product_criteria` empty; record it as a production gap. | |
| 5 | Continuation III.B caps treatment at "up to 24 months of continuous use". How should the agent check it? | B | Cap **confirmed** verbatim. The current workflow doesn't evaluate continuation criteria at all, and the PRD only covers initial PA requests, so today the cap is never checked. | **Prototype: leave it as recorded and unevaluated**, and list "reauthorization rules (e.g. 24-month cap) not evaluated" in `docs/05-production-readiness.md`. Production would need a treatment-start-date evidence tag. Trade-off: a renewal request would be judged on initial criteria only. | |
| 6 | II.U.1.b (maintenance: single agent or with pemetrexed) wasn't extracted. Is it OK that a maintenance order goes to human review? | B | Confirmed text: "The requested medication will be used as single agent or in combination with pemetrexed for maintenance therapy". The applies_when for the only NSCLC indication needs pemetrexed **and** carboplatin/cisplatin, so pembrolizumab + pemetrexed alone matches nothing → Needs human review (the code raises `NoMatchingIndication`). | **Accept** for the prototype: it's safe and keeps scope small. Trade-off: a common real-world order never gets an automatic answer. See also §4 finding 1. | |

### 3.3 UHC Oncology Medication policy: bevacizumab (`uhc-oncology-medication--bevacizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | The IDs (DSC-crc, DSC-nsclc, PPC-intolerance, PPC-attestation) are made up by the extractor, not printed in the PDF? | A | **Confirmed.** The "Diagnosis-Specific Criteria" (page 4) and "Preferred Product Criteria" (page 2) sections are plain paragraphs and bullets with no numbering. | Accept. The citations rely on the section name and page, which are correct. | |
| 2 | In the Oncology Products table, is Mvasi preferred and the other five non-preferred? | A | **Confirmed.** The layout-preserving extraction keeps the columns: "Preferred Oncology Product · Non-Preferred Oncology Product · Indications", then "Mvasi (bevacizumab-awwb)" in the first column and Avastin, Zirabev, Alymsys, Vegzelma, Jobevne in the second, "All oncology indications" (page 2). | Accept. Optional: glance at PDF page 2, first table row. | |
| 3 | Are patients already on a non-preferred bevacizumab (e.g. brand Avastin) exempt from the preferred-product rule? | C | Prototype: route to Needs human review (fail-safe). Production: needs a clinical reviewer (PA specialist). The policy says only "Members new to therapy will be required to utilize the UnitedHealthcare preferred oncology product unless they meet the criteria in this section." (page 2). Not found in the document: any rule for established patients. **Today the agent applies the preferred-product rule to every non-preferred order**, new or established. | Keep today's behaviour (it's conservative), but have the result note that a patient already on therapy may be treated differently, so the coordinator checks. | |
| 4 | Avzivi isn't named in UHC's table. How is it treated? | A | **Confirmed.** Not named anywhere in the policy. Page 4: an FDA-approved product "not listed by name in this policy will be considered non-preferred until reviewed by UnitedHealthcare P&T committee." | Leave it out (no HCPCS code to match). If it's ever added, it belongs with the non-preferred products. | |
| 5 | UHC defers to NCCN. The FDA-label stand-in names only carboplatin + paclitaxel for NSCLC. What happens with carboplatin + pemetrexed + bevacizumab? | B | FDA 1.2 **confirmed**: "Avastin, in combination with carboplatin and paclitaxel, is indicated for the first-line treatment…". PRD FR-4a already decides this: "If the FDA label doesn't support the indication, the result is Unknown" → Needs human review. | **Confirm that FR-4a applies**: no "Met (FDA-label stand-in)" for a regimen the label sentence doesn't name. Trade-off: some regimens NCCN probably lists go to a person rather than being approved automatically; that's the safe direction. | |
| 6 | The Tecentriq + Mvasi row (liver cancer) wasn't extracted. | A | **Confirmed** out of scope: the row's indication is "Hepatocellular carcinoma: combination systemic therapy" (page 3). | Accept. | |

### 3.4 UHC Oncology Medication policy: pembrolizumab (`uhc-oncology-medication--pembrolizumab.yaml`)

| # | Question | Kind | Evidence or explanation | Recommendation | Your decision |
|---|---|---|---|---|---|
| 1 | The IDs (DSC-nsclc, DSC-crc) are assigned by the extractor? | A | **Confirmed**, same as 3.3 #1. | Accept. | |
| 2 | No preferred alternative to pembrolizumab for our cancers. Is the table read correctly? | A | **Confirmed.** In the layout extraction, Keytruda and Keytruda Qlex sit in the **Preferred** column of the row whose non-preferred product is "Opdivo (nivolumab) + Yervoy (ipilimumab)" and whose indication is "Non-small cell lung cancer: advanced or metastatic, monotherapy, PD-L1 expression positive ≥ 50%". They're **non-preferred** only to Loqtorzi (nasopharyngeal cancer) and Libtayo (skin squamous cell cancer), both out of scope (page 3). The cells are vertically centred, so the rows are offset in text. | Accept. Optional: glance at PDF page 3, which takes under a minute. | |
| 3 | J9277 (Keytruda Qlex) isn't in UHC's Applicable Codes. Does the policy apply to it? | A | **Confirmed** that J9277 is absent (codes run pages 4–6; J9271 is on page 5). But the document still supports applying it: Keytruda Qlex is named in the Oncology Products table (page 3), and the code list "is provided for reference purposes only and may not be all inclusive" (page 4). UHC's PA page also covers "Injectable chemotherapy drugs (J9000-J9999)". | Keep J9277 in the file. | |
| 4 | The NSCLC stand-in only covers FDA 1.2's setting (first-line, metastatic, nonsquamous, pemetrexed + platinum, no EGFR/ALK). Other settings go to human review. OK? | B | FDA 1.2 **confirmed**: "…with no EGFR or ALK genomic tumor aberrations." The FDA sentence names only EGFR and ALK; Aetna also names RET and ROS1. Using EGFR/ALK only for UHC is faithful to the stand-in. | **Accept.** Trade-off: squamous, single-agent PD-L1 and pre-/post-surgery orders get no automatic answer for UHC. | |
| 5 | FDA 1.9 (MSI-H/dMMR colorectal) states no line of therapy or single-agent use? | A | **Confirmed.** "KEYTRUDA is indicated for the treatment of patients with unresectable or metastatic MSI-H or dMMR colorectal cancer (CRC) as determined by an FDA-authorized test". | Accept. See §4 finding 3 on "FDA-authorized test". | |
| 6 | "UHC will cover all chemotherapy agents for individuals under the age of 19" wasn't extracted. OK? | B | Confirmed verbatim (page 4). All synthetic patients are adults. | **Don't extract.** Trade-off: a child's case would be judged on adult rules, but children are out of the demo set. | |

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
