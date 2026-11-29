from pathlib import Path

import pytest

from app.ingest.parsers import ParseError, parse_document
from tests.fixtures.pdf import make_pdf

HTML = """<html><head><title>x</title><script>var secret = 1;</script></head>
<body>
<nav><h2>Main menu</h2><a>Home</a></nav>
<main>
<h1>Pembrolizumab</h1>
<h2>Policy</h2>
<h3>Criteria for Initial Approval</h3>
<p>Aetna considers pembrolizumab medically necessary when the member has <b>MSI-H</b> disease.</p>
<ol><li>Used as a single agent</li><li>For colorectal cancer</li></ol>
<h2>Background</h2>
<p>Long literature review that should be excluded.</p>
<h2>CPT Codes / HCPCS Codes</h2>
<p>J9271 Injection, pembrolizumab, 1 mg</p>
</main>
<footer><h2>Footer</h2>Contact us</footer>
</body></html>"""

SPL = """<?xml version="1.0"?>
<document xmlns="urn:hl7-org:v3">
<title>Highlights for KEYTRUDA</title>
<component><structuredBody>
<component><section><title>1 INDICATIONS AND USAGE</title>
  <component><section><title>1.2 Non-Small Cell Lung Cancer</title>
    <text><paragraph>KEYTRUDA, in combination with pemetrexed and platinum chemotherapy, is
    indicated for the first-line treatment of patients with metastatic nonsquamous NSCLC.</paragraph></text>
  </section></component>
  <component><section><title>1.9 MSI-H or dMMR Colorectal Cancer</title>
    <text><paragraph>KEYTRUDA is indicated for unresectable or metastatic MSI-H or dMMR
    colorectal cancer.</paragraph></text>
  </section></component>
</section></component>
<component><section><title>2 DOSAGE AND ADMINISTRATION</title>
  <text><paragraph>200 mg every 3 weeks.</paragraph></text>
</section></component>
</structuredBody></component>
</document>"""


def test_html_splits_by_heading_and_drops_nav_footer_scripts(tmp_path: Path) -> None:
    path = tmp_path / "p.html"
    path.write_text(HTML, encoding="utf-8")
    sections = parse_document(path, "html", exclude_sections=["Background"])
    titles = [s.title for s in sections]
    assert "Policy > Criteria for Initial Approval" in titles
    criteria = next(s for s in sections if s.title.endswith("Criteria for Initial Approval"))
    assert "medically necessary when the member has MSI-H disease." in criteria.text
    assert "Used as a single agent" in criteria.text
    joined = " ".join(s.text for s in sections)
    assert "Long literature review" not in joined  # excluded section
    assert "Main menu" not in joined and "Contact us" not in joined  # nav/footer
    assert "secret" not in joined  # script
    assert all(s.page is None for s in sections)


def test_html_excluded_section_stops_at_next_same_level_heading(tmp_path: Path) -> None:
    path = tmp_path / "p.html"
    path.write_text(HTML, encoding="utf-8")
    sections = parse_document(path, "html", exclude_sections=["Background"])
    assert any("J9271" in s.text for s in sections)


def test_pdf_keeps_page_numbers(tmp_path: Path) -> None:
    path = tmp_path / "p.pdf"
    path.write_bytes(
        make_pdf([["Coverage Rationale", "Mvasi is preferred."], ["Preferred Product Criteria"]])
    )
    sections = parse_document(path, "pdf")
    assert [s.page for s in sections] == [1, 2]
    assert "Mvasi is preferred." in sections[0].text
    assert sections[0].title == "Coverage Rationale"


def test_spl_keeps_only_included_top_sections_with_numbered_titles(tmp_path: Path) -> None:
    path = tmp_path / "label.xml"
    path.write_text(SPL, encoding="utf-8")
    sections = parse_document(path, "spl_xml", include_sections=["1"])
    titles = [s.title for s in sections]
    assert titles == ["1.2 Non-Small Cell Lung Cancer", "1.9 MSI-H or dMMR Colorectal Cancer"]
    assert "first-line treatment of patients with metastatic nonsquamous NSCLC" in " ".join(
        sections[0].text.split()
    )
    assert not any("200 mg" in s.text for s in sections)


def test_empty_html_gives_no_sections(tmp_path: Path) -> None:
    path = tmp_path / "e.html"
    path.write_text("<html><body></body></html>", encoding="utf-8")
    assert parse_document(path, "html") == []


def test_unknown_format_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "x.doc"
    path.write_text("x", encoding="utf-8")
    with pytest.raises(ParseError, match="format"):
        parse_document(path, "docx")


def test_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ParseError, match="not found"):
        parse_document(tmp_path / "gone.pdf", "pdf")


def test_pdf_running_headers_are_removed_and_do_not_become_titles(tmp_path: Path) -> None:
    header = "Oncology Medication Clinical Coverage Page {n} of 3"
    footer = "Proprietary Information of UnitedHealthcare. Copyright 2026"
    path = tmp_path / "h.pdf"
    path.write_bytes(
        make_pdf(
            [
                [header.format(n=1), "Coverage Rationale", "Mvasi is preferred.", footer],
                [header.format(n=2), "Preferred Product Criteria", "Intolerance to Mvasi.", footer],
                [header.format(n=3), "References", "Policy history.", footer],
            ]
        )
    )
    sections = parse_document(path, "pdf")
    assert [s.title for s in sections] == [
        "Coverage Rationale",
        "Preferred Product Criteria",
        "References",
    ]
    joined = " ".join(s.text for s in sections)
    assert "Proprietary Information" not in joined
    assert "Page 2 of 3" not in joined
    assert "Intolerance to Mvasi." in joined


NESTED = """<html><body><main><h2>Criteria</h2>
<ol>
  <li>Cervical cancer - for the treatment of cervical cancer in any of the following settings:
    <ol><li>As a single agent; or</li><li>In combination with chemotherapy</li></ol>
  </li>
  <li><p>Colorectal cancer</p> - when the tumor is MSI-H <!-- a comment --></li>
</ol>
</main></body></html>"""


def test_html_keeps_lead_in_text_of_blocks_with_nested_lists(tmp_path: Path) -> None:
    path = tmp_path / "n.html"
    path.write_text(NESTED, encoding="utf-8")
    (section,) = parse_document(path, "html")
    lines = section.text.splitlines()
    assert (
        "Cervical cancer - for the treatment of cervical cancer in any of the following settings:"
        in lines
    )
    assert "As a single agent; or" in lines
    assert "In combination with chemotherapy" in lines
    assert "- when the tumor is MSI-H" in section.text
    assert "a comment" not in section.text


def test_pdf_repeated_body_lines_are_not_removed(tmp_path: Path) -> None:
    pages = [
        [
            f"Policy Page {n} of 4",
            "Body heading",
            "Authorization will be issued for 12 months.",
            "More body text",
            f"Footer {n}",
        ]
        for n in range(1, 5)
    ]
    path = tmp_path / "r.pdf"
    path.write_bytes(make_pdf(pages))
    joined = " ".join(s.text for s in parse_document(path, "pdf"))
    assert "Authorization will be issued for 12 months." in joined


def test_two_page_pdf_keeps_lines_found_on_both_pages(tmp_path: Path) -> None:
    path = tmp_path / "two.pdf"
    path.write_bytes(make_pdf([["Criterion A applies."], ["Criterion A applies."]]))
    sections = parse_document(path, "pdf")
    assert [s.page for s in sections] == [1, 2]
    assert all("Criterion A applies." in s.text for s in sections)
