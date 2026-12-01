"""Task 36 AC4 and AC6: the source register says HTML rows are text fingerprints, and the README
no longer tells collaborators to ask for copies of the two Aetna pages. No network."""

import re

from app.config import REPO_ROOT
from app.registry.sources import load_sources

SOURCES = REPO_ROOT / "data" / "sources.md"
README = REPO_ROOT / "README.md"
AETNA_PAGES = ("aetna-cpb-0890-pembrolizumab.html", "aetna-cpb-0685-bevacizumab.html")


def test_ac4_sources_register_notes_that_html_rows_are_text_fingerprints() -> None:
    lines = SOURCES.read_text(encoding="utf-8").splitlines()
    notes = [
        line
        for line in lines
        if not line.startswith("|")
        and re.search(r"\bHTML\b", line, re.I)
        and re.search(r"fingerprint", line, re.I)
        and re.search(r"text", line, re.I)
    ]
    assert notes, "data/sources.md needs a note saying HTML rows hold text fingerprints"


def test_ac4_sources_register_still_lists_both_aetna_pages_with_a_hash() -> None:
    entries = load_sources(SOURCES)
    for name in AETNA_PAGES:
        assert re.fullmatch(r"[0-9a-f]{64}", entries[name].sha256)


def test_ac6_readme_drops_the_aetna_pages_known_issue() -> None:
    readme = README.read_text(encoding="utf-8")
    assert "anti-bot" not in readme.lower()
    assert "ask Maitri for her copies" not in readme
    assert "proposed Task 36" not in readme


def test_ac6_readme_keeps_the_image_only_pdf_note() -> None:
    readme = README.read_text(encoding="utf-8")
    pdf_lines = [line for line in readme.splitlines() if "aetna-cpb-0890-pembrolizumab.pdf" in line]
    assert any("image-only" in line for line in pdf_lines)
