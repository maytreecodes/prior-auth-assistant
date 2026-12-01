# Source register

Every public document the agent relies on. The files themselves are in `data/policies/` (gitignored). Re-download from the URL and compare the SHA-256 hash to confirm a copy is identical.

**HTML rows hold a text fingerprint, not a whole-file hash** (Task 36, 2026-12-01). Payer web pages embed scripts that change on every download (Aetna's anti-bot script has a random path), while the policy text stays the same. So for `.html` files the SHA-256 column is the hash of the page's readable text, computed by `backend/app/registry/fingerprint.py`:
1. Decode the file as UTF-8, replacing invalid bytes.
2. Remove `script`, `style` and `noscript` elements and HTML comments (comments ignored: Maitri's decision, 2026-11-30).
3. Extract the text with Beautiful Soup (`html.parser`), joining elements with a single space: `get_text(" ")`.
4. Collapse every run of whitespace to one space and trim the ends: `" ".join(text.split())`.
5. Take the SHA-256 of the result's UTF-8 bytes.

Steps 3–4 (single-space join, trimmed ends) are Claude's proposal. The HTML fingerprints were computed with `beautifulsoup4==4.15.0` on Python 3.12.16; a different parser version may give a different result. PDF and XML rows stay whole-file SHA-256 hashes. To check a copy: `uv run python -c "from pathlib import Path; from app.registry.fingerprint import document_fingerprint as f; print(f(Path('../data/policies/<file>'), 'html'))"` in `backend/`.

**Version cells must read exactly as the criteria files record `policy_version`** (Task 35): each case compares them and warns when a policy has changed since its rules were reviewed. Remarks go here, not in the cell. The Aetna CPB 0890 HTML row (the source of record) is the same version as the PDF print.

| Document | Local file (`data/policies/`) | Version / date | URL | Retrieved | SHA-256 |
|---|---|---|---|---|---|
| UHC Oncology Medication Clinical Coverage (Commercial and Individual Exchange) | `uhc-oncology-medication.pdf` | 2026D0030AR, effective 09/01/2026 | https://www.uhcprovider.com/content/dam/provider/docs/public/policies/comm-medical-drug/oncology-medication-clinical-coverage-policy.pdf | 2026-11-28 (Maitri). URL **confirmed** 2026-11-29: identical hash. | `042617091794de442521986eff3a14d4bb223f3c1fbd10b8f8262e5def4328c1` |
| UHC PA for injectable chemotherapy and related cancer therapies | `uhc-oncology-injectable-chemo-pa.html` | No date on page ("© 2026") | https://www.uhcprovider.com/en/prior-auth-advance-notification/oncology-prior-auth/oncology-injectable-chemo-prior-auth.html | 2026-11-29 (Claude) | `5ba565cb43d324bd904f06ce64c8a8b9a327403a2aff6cee0f6ed66ab3c89b09` |
| Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex) | `aetna-cpb-0890-pembrolizumab.pdf` (image-only print) | Last review 10/27/2026 | https://www.aetna.com/cpb/medical/data/800_899/0890.html | 2026-11-28 (Maitri) | `541f792b565d0f9aac2c46cc8aedadb7ea78d12173abe69b78bcf6f9ee96969b` |
| Aetna CPB 0890: Pembrolizumab (Keytruda, Keytruda Qlex), **HTML (source of record)** | `aetna-cpb-0890-pembrolizumab.html` | Effective 11/07/2014; last review 10/27/2026; next review 07/22/2027 | https://www.aetna.com/cpb/medical/data/800_899/0890.html | 2026-11-29 (Claude) | `da17c0df37375cbcb548badf6fca7c867f4e2075faae4d99a42ffc68ad3c161c` |
| FDA label (DailyMed SPL): KEYTRUDA (pembrolizumab), NCCN stand-in | `fda-label-pembrolizumab-keytruda.xml` | SPL set ID 9333c79b-d487-4538-a9f0-71b91a02b287, version 229, effective 2026-10-16 | https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/9333c79b-d487-4538-a9f0-71b91a02b287.xml | 2026-11-29 (Claude) | `d9428c1af7f2c67836ce8112ed211a7669f3f4495d6d294c283ba3becab8b05e` |
| FDA label (DailyMed SPL): AVASTIN (bevacizumab), NCCN stand-in | `fda-label-bevacizumab-avastin.xml` | SPL set ID 939b5d1f-9fb2-4499-80ef-0607aa6b114e, version 39, effective 2025-01-06 | https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/939b5d1f-9fb2-4499-80ef-0607aa6b114e.xml | 2026-11-29 (Claude) | `ce03d16a46246d4fb6f51a49fd8726c5bf1c2919e62fda4a4ed71afdbd6c8839` |
| Aetna CPB 0685: Bevacizumab for Non-Ocular Indications | `aetna-cpb-0685-bevacizumab.html` | Effective 05/14/2004; last review 04/07/2026; next review 01/28/2027 | https://www.aetna.com/cpb/medical/data/600_699/0685.html | 2026-11-29 (Claude) | `38834c73bddb3bc303929cd6d70caea0bdfa21153eeca3e44e5e77b1e0ef58a8` |
| Aetna Commercial Clinical Program Summary (medical preferred drugs; Immune Checkpoint Inhibitors Drug List) | `aetna-2026-commercial-clinical-program-summary.pdf` | "October 2026" (25 pages) | https://www.aetna.com/content/dam/aetna/pdfs/aetnacom/individuals-families-health-insurance/document-library/pharmacy/medical-drugs/2026_Aetna_Commercial_Clinical_Program_Summary.pdf (linked from https://www.aetna.com/health-care-professionals/precertification/precertification-lists.html) | 2026-11-30 (Claude) | `2b162702d173f94522b146e83fe4f9e0efed7946a1fbdbe22067da8188f40c31` |
| FDA label (DailyMed SPL): KEYTRUDA QLEX (pembrolizumab and berahyaluronidase alfa-pmph), NCCN stand-in | `fda-label-pembrolizumab-keytruda-qlex.xml` | SPL set ID 097d166f-b73b-41d3-9b37-7653cd2a0c41, version 19, effective 2026-10-16 | https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/097d166f-b73b-41d3-9b37-7653cd2a0c41.xml | 2026-11-30 (Claude) | `6665fce61bd5974a01706597e4ec72689d017beba4115790c724ccd0019a3835` |
| Aetna participating provider precertification list | `aetna-2026-precert-list.pdf` | Updated December 1, 2026 | https://www.aetna.com/content/dam/aetna/pdfs/aetnacom/healthcare-professionals/2026_Precert_List.pdf | 2026-11-29 (Claude) | `04f8293ac6c48019be12698fdb9c55aa19767db031cbeae8913f86cf799317e6` |
| CMS: Prior Authorization and Pre-Claim Review Initiatives (Medicare fee-for-service) | `cms-ffs-pa-initiatives.html` | No date on page | https://www.cms.gov/data-research/monitoring-programs/medicare-fee-service-compliance-programs/prior-authorization-and-pre-claim-review-initiatives | 2026-11-29 (Claude) | `2a0afb727ae9abab27f9bbfb794435822c692d7aad24c65a5279def12d04d03b` |
| CMS-1717-FC: Final list of outpatient department services that require PA (Table 65) | `cms-opd-pa-list-cms-1717-fc.pdf` | Federal Register Vol. 84, No. 218, 11/12/2019 (original list) | https://www.cms.gov/files/document/cpi-opps-pa-list-services.pdf | 2026-11-29 (Claude) | `f201e0f897e6d1d76313d0860cd7790baca5e34d677d60a60f5256ea44bc64d6` |

## Planned (build phase)

_All planned sources are downloaded (2026-11-29). The CPB 0890 HTML replaces the image-only PDF as the text source of record; the PDF row stays for provenance._

## Synthetic data

| Dataset | Local file (gitignored) | Version / date | URL | Retrieved | SHA-256 |
|---|---|---|---|---|---|
| Synthea 100-patient FHIR R4 sample ("free from cost, privacy, and security restrictions") | `data/patients/raw/synthea_sample_data_fhir_latest.zip` (114 files) | "Latest Version of Synthea", files dated 2026-11-25 | https://synthetichealth.github.io/synthea-sample-data/downloads/latest/synthea_sample_data_fhir_latest.zip | 2026-11-29 (Claude) | `171d47ce7583069da5b86d2b9c9511d02c6c2dd8d368c8caddf91e7c82779c89` |

## Notes

- The CMS outpatient list is the 2019 original. The "No PA required" answer for traditional Medicare cites the CMS initiatives page (the current list of programs) and is a **citation of absence**, so it carries Medium confidence. Hospital-outpatient PA also doesn't apply to infusions given in a physician's office.
