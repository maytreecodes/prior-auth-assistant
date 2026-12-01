"""Task 36: rules the fingerprint must keep beyond the acceptance tests (tech-lead task gate).

- HTML comments don't count (Maitri's decision, 2026-11-30).
- The fingerprint never drops an element the chunk parser reads, so changed text that could be
  retrieved or cited always changes the fingerprint.
"""

from pathlib import Path

from app.ingest.parsers import _DROP
from app.registry.fingerprint import _NON_TEXT, document_fingerprint

PAGE = "<html><body><p>Must be MSI-H for J9271.</p>{extra}</body></html>"


def test_pages_differing_only_in_an_html_comment_share_a_fingerprint(tmp_path: Path) -> None:
    plain = tmp_path / "plain.html"
    commented = tmp_path / "commented.html"
    plain.write_text(PAGE.format(extra=""), encoding="utf-8")
    commented.write_text(PAGE.format(extra="<!-- build 8f3a, edited -->"), encoding="utf-8")
    assert document_fingerprint(commented, "html") == document_fingerprint(plain, "html")


def test_fingerprint_drops_only_elements_the_parser_also_drops() -> None:
    assert set(_NON_TEXT) <= set(_DROP)
