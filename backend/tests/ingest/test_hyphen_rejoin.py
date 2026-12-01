"""Task 35 AC1: the PDF parser rejoins words split across lines before chunking.

Two lines are joined when the first ends in a letter or digit directly followed by "-" and the next
body line starts with a letter. The hyphen is dropped only for lowercase + lowercase when the word
before it isn't a listed prefix (`ingest.hyphen_keep_prefixes`); otherwise it is kept.
Synthetic PDFs from `tests.fixtures.pdf.make_pdf`; a " " line extracts as a blank line.
"""

from pathlib import Path

import pytest

from app.config import load_settings
from app.ingest.parsers import Section, parse_document
from tests.fixtures.pdf import make_pdf

DEFAULT_PREFIXES = ["non", "first", "second", "third", "anti"]
BLANK = " "  # make_pdf draws it as an empty line; pypdf extracts it as a blank line


def _parse(tmp_path: Path, pages: list[list[str]], **kwargs: object) -> list[Section]:
    path = tmp_path / "policy.pdf"
    path.write_bytes(make_pdf(pages))
    return parse_document(path, "pdf", **kwargs)  # type: ignore[arg-type]


def _lines(sections: list[Section]) -> list[str]:
    return [line for s in sections for line in s.text.splitlines()]


def _one_page_lines(tmp_path: Path, lines: list[str], **kwargs: object) -> list[str]:
    return _lines(_parse(tmp_path, [["Coverage Rationale", *lines]], **kwargs))


# ---- joined, hyphen dropped -----------------------------------------------------------------


def test_ac1_lowercase_split_word_is_rejoined_without_the_hyphen(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Covered for the treat-", "ment of adult patients."])
    assert "Covered for the treatment of adult patients." in lines
    joined = "\n".join(lines)
    assert "treat-" not in joined
    assert not any(line.startswith("ment") for line in lines)


def test_ac1_rejoined_word_reaches_the_section_text_used_for_chunking(tmp_path: Path) -> None:
    (section,) = _parse(
        tmp_path, [["Coverage Rationale", "Used as first-line treat-", "ment for NSCLC."]]
    )
    assert "Used as first-line treatment for NSCLC." in section.text
    assert "treat- ment" not in " ".join(section.text.split())


def test_ac1_several_split_words_on_one_page_are_all_rejoined(tmp_path: Path) -> None:
    lines = _one_page_lines(
        tmp_path,
        ["Documentation of the patho-", "logy report and the mainte-", "nance dose is required."],
    )
    assert "Documentation of the pathology report and the maintenance dose is required." in lines


# ---- joined, hyphen kept --------------------------------------------------------------------


def test_ac1_edge_listed_prefix_non_keeps_the_hyphen(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Metastatic non-", "small cell lung cancer (NSCLC)."])
    assert "Metastatic non-small cell lung cancer (NSCLC)." in lines
    assert "nonsmall" not in "\n".join(lines)


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("As first-", "line therapy.", "As first-line therapy."),
        ("As second-", "line therapy.", "As second-line therapy."),
        ("As third-", "line therapy.", "As third-line therapy."),
        ("Prior anti-", "angiogenic therapy.", "Prior anti-angiogenic therapy."),
    ],
)
def test_ac1_every_default_prefix_keeps_the_hyphen(
    tmp_path: Path, first: str, second: str, expected: str
) -> None:
    assert expected in _one_page_lines(tmp_path, [first, second])


def test_ac1_edge_uppercase_before_the_hyphen_keeps_it_pd_l1(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Tumor expresses PD-", "L1 (TPS of 1% or more)."])
    assert "Tumor expresses PD-L1 (TPS of 1% or more)." in lines
    assert "PDL1" not in "\n".join(lines)


def test_ac1_edge_digit_before_the_hyphen_keeps_it_her2_positive(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Disease is HER2-", "positive by IHC."])
    assert "Disease is HER2-positive by IHC." in lines
    assert "HER2positive" not in "\n".join(lines)


def test_ac1_lowercase_before_and_uppercase_after_keeps_the_hyphen(tmp_path: Path) -> None:
    # The hyphen is dropped only when the next line starts with a lowercase letter.
    lines = _one_page_lines(
        tmp_path, ["Given with anti-", "VEGF agents or with pro-", "PD1 drugs."]
    )
    assert "Given with anti-VEGF agents or with pro-PD1 drugs." in lines


# ---- the prefix list is config ----------------------------------------------------------------


def test_ac1_config_key_ingest_hyphen_keep_prefixes_has_the_default_list() -> None:
    settings = load_settings(env={})
    assert list(settings.ingest.hyphen_keep_prefixes) == DEFAULT_PREFIXES


def test_ac1_prefix_list_defaults_when_settings_yaml_omits_it(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\n", encoding="utf-8"
    )
    settings = load_settings(tmp_path / "settings.yaml", env={})
    assert list(settings.ingest.hyphen_keep_prefixes) == DEFAULT_PREFIXES


def test_ac1_prefix_list_is_read_from_settings_yaml(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text(
        "confidence: {high: 0.9, medium: 0.5}\ningest:\n  hyphen_keep_prefixes: [co, re]\n",
        encoding="utf-8",
    )
    settings = load_settings(tmp_path / "settings.yaml", env={})
    assert list(settings.ingest.hyphen_keep_prefixes) == ["co", "re"]


def test_ac1_parser_uses_the_prefix_list_it_is_given(tmp_path: Path) -> None:
    lines = _one_page_lines(
        tmp_path,
        ["A co-", "operative group and a non-", "small cell tumor."],
        hyphen_keep_prefixes=("co",),
    )
    # "co" is now listed (kept); "non" is not (dropped: lowercase + lowercase).
    assert "A co-operative group and a nonsmall cell tumor." in lines


# ---- not joined -------------------------------------------------------------------------------


def test_ac1_edge_spaced_dash_is_not_joined(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Pembrolizumab -", "single agent therapy."])
    assert "Pembrolizumab -" in lines
    assert "single agent therapy." in lines


def test_ac1_edge_blank_next_line_is_not_joined(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Covered for the treat-", BLANK, "ment of adult patients."])
    assert "Covered for the treat-" in lines
    assert "ment of adult patients." in lines
    assert "treatment" not in "\n".join(lines)


@pytest.mark.parametrize(
    "next_line",
    [
        "(see section 2 below).",  # a bracket
        "2 cycles of therapy.",  # a digit
        "* or the following.",  # another symbol
        "- a dash item.",
    ],
)
def test_ac1_edge_next_line_starting_with_a_digit_or_symbol_is_not_joined(
    tmp_path: Path, next_line: str
) -> None:
    lines = _one_page_lines(tmp_path, ["The criteria for treat-", next_line])
    assert "The criteria for treat-" in lines
    assert next_line in lines


def test_ac1_edge_hyphen_after_a_symbol_is_not_joined(tmp_path: Path) -> None:
    # The first line must end in a letter or digit directly followed by "-".
    lines = _one_page_lines(tmp_path, ["Anti-PD-1 (pembrolizumab)-", "based therapy."])
    assert "Anti-PD-1 (pembrolizumab)-" in lines
    assert "based therapy." in lines


def test_ac1_edge_hyphenated_last_line_of_the_document_is_kept(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Nothing follows this treat-"])
    assert lines[-1] == "Nothing follows this treat-"


def test_ac1_a_hyphen_inside_a_line_is_untouched(tmp_path: Path) -> None:
    lines = _one_page_lines(tmp_path, ["Non-small cell lung cancer, PD-L1 positive.", "Next line."])
    assert "Non-small cell lung cancer, PD-L1 positive." in lines
    assert "Next line." in lines


# ---- across a page break ----------------------------------------------------------------------

HEADER = "Oncology Medication Clinical Coverage Page {n} of 3"
FOOTER = "Proprietary Information of UnitedHealthcare. Copyright 2026"


def test_ac1_edge_split_word_across_a_page_break_after_the_running_header(tmp_path: Path) -> None:
    sections = _parse(
        tmp_path,
        [
            [HEADER.format(n=1), "Coverage Rationale", "Covered for the first-line treat-", FOOTER],
            [HEADER.format(n=2), "ment of adult patients with NSCLC.", "More criteria.", FOOTER],
            [HEADER.format(n=3), "References", "Policy history.", FOOTER],
        ],
    )
    lines = _lines(sections)
    joined = "\n".join(lines)
    assert "Covered for the first-line treatment of adult patients with NSCLC." in lines
    assert "treat-" not in joined
    assert not any(line.startswith("ment") for line in lines)
    # the running header and footer are still removed, and never joined into the text
    assert "Proprietary Information" not in joined
    assert "Page 2 of 3" not in joined
    assert "More criteria." in lines


def test_ac1_split_word_across_a_page_break_without_running_lines(tmp_path: Path) -> None:
    sections = _parse(
        tmp_path,
        [["Coverage Rationale", "Metastatic non-"], ["small cell lung cancer.", "Next criterion."]],
    )
    lines = _lines(sections)
    assert "Metastatic non-small cell lung cancer." in lines
    assert "Next criterion." in lines


def test_ac1_page_numbers_are_still_kept_after_rejoining(tmp_path: Path) -> None:
    sections = _parse(
        tmp_path,
        [
            ["Coverage Rationale", "Covered for the treat-", "ment of adults."],
            ["Preferred Product Criteria", "Intolerance to Mvasi."],
        ],
    )
    assert [s.page for s in sections] == [1, 2]
    assert sections[0].title == "Coverage Rationale"
    assert "Covered for the treatment of adults." in sections[0].text
