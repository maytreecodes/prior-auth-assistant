from pathlib import Path

import pytest

VALID = """
policy_id: aetna-cpb-0890
payer: aetna
plan_types: [commercial]
drug: pembrolizumab
hcpcs: [J9271, J9277]
policy_version: "Last review 10/27/2026"
as_of: 2026-11-29
source_url: https://www.aetna.com/cpb/medical/data/800_899/0890.html
reviewed_by: null
reviewed_on: null
indications:
  - id: nsclc-nonsquamous-combo
    label: Metastatic nonsquamous NSCLC with pemetrexed and platinum
    applies_when:
      cancer: nsclc
      histology: nonsquamous
      regimen_all: [pemetrexed]
      regimen_any: [[carboplatin, cisplatin]]
    criteria:
      - id: II.U.1.c
        text: "used in combination with pemetrexed and either carboplatin or cisplatin for nonsquamous cell histology"
        section: "II. Criteria for Initial Approval, U.1.c"
        evidence_needed: [histology, regimen]
      - id: II.U.1-drivers
        text: "no EGFR exon 19 deletions or exon 21 L858R mutations … or ALK, RET or ROS1 gene fusions"
        section: "II.U.1"
        evidence_needed: [biomarker:EGFR, biomarker:ALK, biomarker:RET, biomarker:ROS1]
  - id: crc-msi-h
    label: MSI-H or dMMR colorectal cancer, single agent
    applies_when:
      cancer: crc
      single_agent: true
    criteria:
      - id: II.H
        text: "microsatellite instability-high (MSI-H) or mismatch repair deficient (dMMR)"
        section: "II.H"
        evidence_needed: [biomarker:MSI]
exclusions:
  - id: I.B
    text: "disease progression while on PD-1 or PD-L1 inhibitor therapy"
    section: "I.B"
    evidence_needed: [prior_therapy]
open_questions: []
"""

DOCUMENT_TEXT = """Policy
Aetna considers pembrolizumab medically necessary when used in combination with pemetrexed and
either carboplatin or cisplatin for nonsquamous cell histology, and there are no EGFR exon 19
deletions or exon 21 L858R mutations and no ALK, RET or ROS1 gene fusions (note: abbreviated).
Colorectal: the tumor is microsatellite instability-high (MSI-H) or mismatch repair deficient
(dMMR). Exclusions: disease progression while on PD-1 or PD-L1 inhibitor therapy.
"""


@pytest.fixture
def criteria_dir(tmp_path: Path) -> Path:
    d = tmp_path / "criteria"
    d.mkdir()
    return d


def write(criteria_dir: Path, text: str, name: str = "aetna-cpb-0890--pembrolizumab.yaml") -> Path:
    path = criteria_dir / name
    path.write_text(text, encoding="utf-8")
    return path
