"""Task 35 AC6: policy versions are compared after collapsing whitespace, with no other
normalisation, and today's registry (`data/sources.md`) and committed criteria files give no
false "policy has changed" warning. Committed files only (no database, no policy files)."""

import pytest
import yaml

from app.config import REPO_ROOT
from app.domain.criteria import CriteriaSet
from app.registry.catalog import load_catalog
from app.registry.sources import DEFAULT_SOURCES_PATH, load_sources

CRITERIA_DIR = REPO_ROOT / "data" / "criteria"
CPB_0890_HTML = "aetna-cpb-0890-pembrolizumab.html"
REMARK = "same version as the pdf"


def _criteria() -> dict[str, CriteriaSet]:
    return {
        p.name: CriteriaSet.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")))
        for p in sorted(CRITERIA_DIR.glob("*.yaml"))
    }


# ---- the comparison rule ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reviewed", "registry"),
    [
        ("Last review 10/27/2026", "Last review 10/27/2026"),
        ("Last review 10/27/2026", "Last review  10/27/2026"),
        ("Last review 10/27/2026", " Last review 10/27/2026 "),
        ("Last review\n10/27/2026", "Last review\t10/27/2026"),
        ("2026D0030AR, effective 09/01/2026", "2026D0030AR,   effective\n09/01/2026"),
    ],
)
def test_ac6_edge_whitespace_only_differences_are_the_same_version(
    reviewed: str, registry: str
) -> None:
    from app.domain.policy_version import same_policy_version

    assert same_policy_version(reviewed, registry) is True


@pytest.mark.parametrize(
    ("reviewed", "registry"),
    [
        ("Last review 10/27/2026", "Last review 03/01/2027"),
        ("Last review 10/27/2026", "last review 10/27/2026"),  # case is not normalised
        ("Last review 10/27/2026", "Last review 10/27/2026."),  # nor punctuation
        ("Last review 10/27/2026", "Last review 10-27-2026"),
        ("Last review 10/27/2026", "Last review 10/27/2026 (same version as the PDF)"),
        ("2026D0030AR", "2026D0030AR2"),
    ],
)
def test_ac6_any_other_difference_is_a_different_version(reviewed: str, registry: str) -> None:
    from app.domain.policy_version import same_policy_version

    assert same_policy_version(reviewed, registry) is False


# ---- no false warnings on today's data ------------------------------------------------------


def test_ac6_todays_registry_and_criteria_files_have_no_version_mismatch() -> None:
    from app.domain.policy_version import same_policy_version

    catalog = load_catalog()
    sources = load_sources()
    criteria = _criteria()
    assert criteria, "the committed criteria files are the subject of this check"
    mismatches = []
    for name, c in criteria.items():
        entry = sources[catalog.document(c.policy_id).file]
        if not same_policy_version(c.policy_version, entry.version):
            mismatches.append((name, c.policy_version, entry.version))
    assert mismatches == []


def test_ac6_cpb_0890_html_version_cell_reads_exactly_as_the_criteria_files_record_it() -> None:
    row = load_sources()[CPB_0890_HTML]
    recorded = {c.policy_version for c in _criteria().values() if c.policy_id == "aetna-cpb-0890"}
    assert len(recorded) == 1, "every aetna-cpb-0890 criteria file records one version"
    assert row.version == recorded.pop()
    assert REMARK not in row.version.lower()


def test_ac6_the_same_version_remark_is_not_in_the_document_cell() -> None:
    row = load_sources()[CPB_0890_HTML]
    assert REMARK not in row.title.lower()


def test_ac6_the_same_version_remark_moves_to_the_note_above_the_table() -> None:
    text = DEFAULT_SOURCES_PATH.read_text(encoding="utf-8")
    above_table = text.split("\n| Document |", 1)[0]
    assert REMARK in " ".join(above_table.lower().split())


def test_ac6_the_cpb_0890_pdf_row_is_not_a_catalog_document_so_it_is_never_compared() -> None:
    # The image-only PDF print keeps its own short version; only catalog documents are compared.
    files = {d.file for d in load_catalog().documents}
    assert "aetna-cpb-0890-pembrolizumab.pdf" not in files
    assert CPB_0890_HTML in files
