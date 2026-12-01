"""Task 36: one fingerprint for policy documents. HTML pages are fingerprinted by their readable
text (scripts, styles and noscript removed, whitespace collapsed); every other format keeps the
whole-file SHA-256. Synthetic files in tmp_path only; no network."""

import hashlib
import re
from pathlib import Path

from app.registry.fingerprint import document_fingerprint
from tests.fixtures.pdf import make_pdf

_HEX64 = re.compile(r"^[0-9a-f]{64}$")

PAGE = (
    "<html><head><title>CPB</title>"
    '<script src="/_Incapsula_Resource?SWJIYLWA=abc123"></script>'
    "</head><body><p>Must be MSI-H for J9271.</p></body></html>"
)


def _write(tmp_path: Path, name: str, content: str | bytes) -> Path:
    path = tmp_path / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- AC1: html → SHA-256 of the readable text; other formats → whole-file SHA-256 -----------


def test_ac1_html_fingerprint_is_sha256_of_the_readable_text(tmp_path: Path) -> None:
    page = _write(
        tmp_path,
        "p.html",
        "<html><body><p>Must   be\n   MSI-H for\tJ9271.</p>"
        "<script>var x = 1;</script><style>p {color: red}</style>"
        "<noscript>Enable JavaScript</noscript></body></html>",
    )
    assert document_fingerprint(page, "html") == _sha(b"Must be MSI-H for J9271.")


def test_ac1_html_fingerprint_is_not_the_whole_file_hash(tmp_path: Path) -> None:
    page = _write(tmp_path, "p.html", PAGE)
    assert document_fingerprint(page, "html") != _sha(page.read_bytes())


def test_ac1_fingerprint_is_a_lowercase_64_hex_digest(tmp_path: Path) -> None:
    page = _write(tmp_path, "p.html", PAGE)
    assert _HEX64.match(document_fingerprint(page, "html"))


def test_ac1_pdf_fingerprint_is_the_whole_file_hash(tmp_path: Path) -> None:
    pdf = _write(tmp_path, "p.pdf", make_pdf([["Coverage Rationale", "Mvasi is preferred."]]))
    assert document_fingerprint(pdf, "pdf") == _sha(pdf.read_bytes())


def test_ac1_spl_xml_fingerprint_is_the_whole_file_hash(tmp_path: Path) -> None:
    xml = _write(
        tmp_path,
        "label.xml",
        '<?xml version="1.0"?><document><script>not html</script>'
        "<text>Indicated for MSI-H CRC.</text></document>",
    )
    assert document_fingerprint(xml, "spl_xml") == _sha(xml.read_bytes())


def test_ac1_any_other_format_uses_the_whole_file_hash(tmp_path: Path) -> None:
    other = _write(tmp_path, "notes.txt", "<script>x</script>Plain text policy.")
    assert document_fingerprint(other, "txt") == _sha(other.read_bytes())


# --- AC3: scripts don't matter, text does ---------------------------------------------------


def test_ac3_pages_differing_only_in_script_src_share_a_fingerprint(tmp_path: Path) -> None:
    a = _write(tmp_path, "a.html", PAGE)
    b = _write(tmp_path, "b.html", PAGE.replace("SWJIYLWA=abc123", "XKQPZRTV=zz9876"))
    assert a.read_bytes() != b.read_bytes()
    assert document_fingerprint(a, "html") == document_fingerprint(b, "html")


def test_ac3_pages_differing_only_in_script_body_share_a_fingerprint(tmp_path: Path) -> None:
    a = _write(tmp_path, "a.html", PAGE.replace("<p>", "<script>var t='r4nd0m';</script><p>"))
    b = _write(tmp_path, "b.html", PAGE.replace("<p>", "<script>var t='0th3r';</script><p>"))
    assert document_fingerprint(a, "html") == document_fingerprint(b, "html")


def test_ac3_style_and_noscript_changes_do_not_change_the_fingerprint(tmp_path: Path) -> None:
    a = _write(
        tmp_path,
        "a.html",
        PAGE.replace("<p>", "<style>.a{}</style><noscript>Turn on JS</noscript><p>"),
    )
    b = _write(
        tmp_path,
        "b.html",
        PAGE.replace("<p>", "<style>.b{color:blue}</style><noscript>Please enable</noscript><p>"),
    )
    assert document_fingerprint(a, "html") == document_fingerprint(b, "html")


def test_ac3_a_one_word_change_in_the_visible_text_changes_the_fingerprint(
    tmp_path: Path,
) -> None:
    a = _write(tmp_path, "a.html", PAGE)
    b = _write(tmp_path, "b.html", PAGE.replace("MSI-H", "MSI-L"))
    assert document_fingerprint(a, "html") != document_fingerprint(b, "html")


# --- Edge cases -----------------------------------------------------------------------------


def test_edge_empty_html_file_has_a_stable_fingerprint(tmp_path: Path) -> None:
    empty = _write(tmp_path, "empty.html", b"")
    first = document_fingerprint(empty, "html")
    assert _HEX64.match(first)
    assert document_fingerprint(empty, "html") == first


def test_edge_html_with_only_scripts_matches_an_empty_page(tmp_path: Path) -> None:
    scripts = _write(
        tmp_path,
        "scripts.html",
        '<html><head><script src="/a.js"></script></head>'
        "<body><script>document.write('x')</script><noscript></noscript></body></html>",
    )
    empty_page = _write(tmp_path, "empty-page.html", "<html><head></head><body></body></html>")
    empty_file = _write(tmp_path, "empty.html", b"")
    assert document_fingerprint(scripts, "html") == document_fingerprint(empty_page, "html")
    assert document_fingerprint(scripts, "html") == document_fingerprint(empty_file, "html")


def test_edge_whitespace_only_differences_share_a_fingerprint(tmp_path: Path) -> None:
    compact = _write(
        tmp_path, "compact.html", "<html><body><p>Must be MSI-H for J9271.</p></body></html>"
    )
    indented = _write(
        tmp_path,
        "indented.html",
        "<html>\n  <body>\n    <p>\n      Must be\n      MSI-H  for J9271.\n    </p>\n"
        "  </body>\n</html>\n",
    )
    crlf = _write(
        tmp_path,
        "crlf.html",
        b"<html>\r\n<body>\r\n\t<p>Must be MSI-H for\r\nJ9271.</p>\r\n</body>\r\n</html>",
    )
    expected = document_fingerprint(compact, "html")
    assert document_fingerprint(indented, "html") == expected
    assert document_fingerprint(crlf, "html") == expected


def test_edge_non_utf8_bytes_are_read_with_replacement(tmp_path: Path) -> None:
    latin1 = _write(tmp_path, "latin1.html", b"<html><body><p>Caf\xe9 policy</p></body></html>")
    replaced = _write(tmp_path, "replaced.html", "<html><body><p>Caf� policy</p></body></html>")
    fingerprint = document_fingerprint(latin1, "html")
    assert _HEX64.match(fingerprint)
    assert fingerprint == document_fingerprint(replaced, "html")
