"""One fingerprint for policy documents, shared by the registry sync and the ingest (Task 36).

HTML pages are fingerprinted by their readable text, because payer sites embed scripts that
change on every download while the policy text stays the same:
1. decode the file as UTF-8, replacing invalid bytes
2. remove `script`, `style` and `noscript` elements and HTML comments
3. extract the text, joining elements with a single space
4. collapse every run of whitespace to one space and trim the ends
5. SHA-256 of the result's UTF-8 bytes

Every other format (PDF, FDA SPL XML…) keeps the SHA-256 of the whole file.
`data/sources.md` documents the same steps so anyone can reproduce a recorded hash.
"""

import hashlib
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import Comment

# Must stay a subset of what the chunk parser drops (`ingest/parsers.py` `_DROP`; it also skips
# comments). Dropping anything the parser reads would let changed text be retrieved and cited.
_NON_TEXT = ["script", "style", "noscript"]


def _html_text(path: Path) -> str:
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for tag in soup.find_all(_NON_TEXT):
        tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    return " ".join(soup.get_text(" ").split())


def document_fingerprint(path: Path, fmt: str) -> str:
    """Lowercase hex SHA-256: of the readable text for `html`, of the whole file otherwise."""
    if fmt == "html":
        return hashlib.sha256(_html_text(path).encode("utf-8")).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()
