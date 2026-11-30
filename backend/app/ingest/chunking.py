"""Split sections into overlapping chunks with stable IDs `doc_id#section-slug#p<page>#<n>`."""

import re
from dataclasses import dataclass

from app.ingest.parsers import Section


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: str
    section: str
    page: int | None
    seq: int
    text: str


def _slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:60].rstrip("-") or "untitled"


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;:!?])\s+|\n+", text) if s.strip()]


def _windows(text: str, max_chars: int, overlap: int) -> list[str]:
    """Pack whole sentences into windows; the next window restarts `overlap` chars back."""
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    for sentence in _sentences(text):
        while len(sentence) > max_chars:  # a single very long "sentence"
            pieces.append(sentence[:max_chars])
            sentence = sentence[max_chars - overlap :]
        pieces.append(sentence)
    windows: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current} {piece}".strip()
        if len(candidate) <= max_chars:
            current = candidate
            continue
        windows.append(current)
        tail = current[-overlap:] if overlap else ""
        current = f"{tail} {piece}".strip() if len(tail) + 1 + len(piece) <= max_chars else piece
    if current:
        windows.append(current)
    return windows


def chunk_sections(
    document_id: str, sections: list[Section], *, max_chars: int, overlap: int
) -> list[Chunk]:
    chunks: list[Chunk] = []
    used: dict[str, int] = {}
    seq = 0
    for section in sections:
        if not section.text.strip():
            continue
        base = f"{document_id}#{_slug(section.title)}#p{section.page or 0}"
        for window in _windows(section.text.strip(), max_chars, overlap):
            n = used.get(base, 0)
            used[base] = n + 1
            chunks.append(
                Chunk(f"{base}#{n}", document_id, section.title, section.page, seq, window)
            )
            seq += 1
    return chunks
