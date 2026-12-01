"""Split policy documents into titled sections (design §6.2). Source text is data, never executed.

- HTML: sections follow h1–h4 headings, titled by their heading path ("Policy > Exclusions").
  `nav`, `header`, `footer`, `script`, `style` are dropped; `<main>` is used when present.
  An excluded heading drops everything until the next heading at the same or a higher level.
- PDF: one section per page (page numbers kept), titled by the page's first line.
- FDA SPL XML: the numbered subsections of the included top-level sections (e.g. "1").
"""

import re
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from bs4.element import NavigableString
from pypdf import PdfReader

from app.config import HYPHEN_KEEP_PREFIXES

_HEADINGS = ["h1", "h2", "h3", "h4"]
_DROP = ["script", "style", "nav", "header", "footer", "noscript", "svg", "form"]
_BLOCKS = {"p", "li", "td", "th", "div", "dd", "dt", "pre", "blockquote", "tr"}


class ParseError(Exception):
    pass


@dataclass(frozen=True)
class Section:
    title: str
    page: int | None
    text: str


def _lines_with_blanks(text: str) -> list[str]:
    text = text.replace(" ", " ").replace("�", " ")
    return [" ".join(line.split()) for line in text.splitlines()]


def _clean(text: str) -> str:
    return "\n".join(line for line in _lines_with_blanks(text) if line)


def _html_sections(path: Path, exclude: set[str]) -> list[Section]:
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for tag in soup.find_all(_DROP):
        tag.decompose()
    root = soup.find("main") or soup.body or soup
    sections: list[Section] = []
    path_titles: list[tuple[int, str]] = []
    buffer: list[str] = []
    skip_level: int | None = None

    def flush() -> None:
        body = _clean("".join(buffer))
        buffer.clear()
        if body and skip_level is None:
            sections.append(
                Section(" > ".join(t for _, t in path_titles[1:] or path_titles), None, body)
            )

    for el in root.descendants:
        if type(el) is NavigableString:  # plain text only: not Comment, Doctype, CData…
            if el.find_parent(_HEADINGS) is None:
                # Source line breaks inside a text node are formatting, not structure.
                buffer.append(re.sub(r"\s+", " ", str(el)))
            continue
        if not isinstance(el, Tag):
            continue
        if el.name in _HEADINGS:
            flush()
            level = int(el.name[1])
            title = " ".join(el.get_text(" ", strip=True).split())
            if skip_level is not None and level <= skip_level:
                skip_level = None
            path_titles = [(lv, t) for lv, t in path_titles if lv < level] + [(level, title)]
            if title in exclude:
                skip_level = level
        elif el.name in _BLOCKS or el.name == "br":
            # Each block starts a new line, so a list item's lead-in text ("Cervical cancer -
            # for … the following settings:") stays on its own line above its nested items.
            buffer.append("\n")
    flush()
    return sections


def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", line)


_EDGE_LINES = 2  # running headers/footers live in the first or last two lines of a page
_MIN_PAGES_FOR_HEADERS = 3


def _edges(lines: list[str]) -> list[str]:
    return lines[:_EDGE_LINES] + lines[-_EDGE_LINES:]


def _running_lines(pages: list[list[str]]) -> set[str]:
    """Line shapes (digits masked) at a page edge on at least half the pages: headers/footers.

    Only edge lines count, and only in documents of 3+ pages, so a criterion sentence repeated
    in the body ("Authorization will be issued for 12 months.") is never removed.
    """
    if len(pages) < _MIN_PAGES_FOR_HEADERS:
        return set()
    counts: dict[str, int] = {}
    for lines in pages:
        for shape in {_shape(line) for line in _edges(lines)}:
            counts[shape] = counts.get(shape, 0) + 1
    return {shape for shape, n in counts.items() if n >= len(pages) / 2}


_SPLIT_END = re.compile(r"([A-Za-z0-9]+)-$")
_WORD = re.compile(r"[a-z0-9]+")


def _join_split(
    line: str, next_line: str, keep: frozenset[str], seen: frozenset[str]
) -> str | None:
    """`line` ending in "<letter or digit>-" and `next_line` starting with a letter are one word
    split across lines (Task 35). The hyphen is dropped only between lowercase letters, when the
    word isn't a listed prefix, and when the joined word is written unhyphenated elsewhere in the
    document (`seen`): "treat-"+"ment" → "treatment". It stays otherwise ("non-small", "PD-L1",
    "HER2-positive", "bevacizumab-awwb", "life-threatening"). Anything else (a spaced dash, a
    blank line, a digit or symbol) isn't joined.
    """
    match = _SPLIT_END.search(line)
    if match is None or not next_line or not next_line[0].isalpha():
        return None
    stem = match.group(1)
    word = re.findall(r"[A-Za-z]*$", stem)[0].lower()
    rest = re.match(r"[a-z]+", next_line.lower())  # None for a non-ASCII letter: kept
    joined = stem.lower() + rest.group(0) if rest else ""
    drop = stem[-1].islower() and next_line[0].islower() and word not in keep and joined in seen
    return line[:-1] + next_line if drop else line + next_line


def _vocabulary(pages: list[list[str]]) -> frozenset[str]:
    """Every whole word (lowercase; a hyphen or punctuation ends a word) in the document's body
    text. A split word's own fragments are separate words, so a split never counts itself."""
    return frozenset(w for lines in pages for line in lines for w in _WORD.findall(line.lower()))


def _rejoin(pages: list[list[str]], keep: frozenset[str]) -> list[list[str]]:
    """Rejoin split words, within a page and from a page's last line to the next page's first
    body line (running headers and footers are already gone, and so are blank lines at a page's
    edges). The word stays on the first page."""
    pages = [_trim_blanks(lines) for lines in pages]
    seen = _vocabulary(pages)
    for i, lines in enumerate(pages):
        j = 0
        while j < len(lines):
            if j + 1 < len(lines):
                target_lines, next_index = lines, j + 1  # a blank line here means "not joined"
            elif i + 1 < len(pages) and pages[i + 1]:
                target_lines, next_index = pages[i + 1], 0  # the next page's first body line
            else:
                break
            joined = _join_split(lines[j], target_lines[next_index], keep, seen)
            if joined is None:
                j += 1
                continue
            lines[j] = joined
            del target_lines[next_index]
    return pages


def _trim_blanks(lines: list[str]) -> list[str]:
    start = next((k for k, line in enumerate(lines) if line), len(lines))
    end = len(lines) - next((k for k, line in enumerate(reversed(lines)) if line), len(lines))
    return lines[start:end]


def _pdf_sections(path: Path, keep: frozenset[str]) -> list[Section]:
    # Blank lines are kept until the split words are rejoined: a blank line stops a join.
    raw = [_lines_with_blanks(page.extract_text() or "") for page in PdfReader(str(path)).pages]
    pages = [[line for line in lines if line] for lines in raw]
    running = _running_lines(pages)
    bodies = []
    for lines, with_blanks in zip(pages, raw, strict=True):
        edge = set(_edges(lines))
        bodies.append(
            [line for line in with_blanks if not (line in edge and _shape(line) in running)]
        )
    sections = []
    for number, rejoined in enumerate(_rejoin(bodies, keep), start=1):
        kept = [line for line in rejoined if line]
        if kept:
            sections.append(Section(kept[0][:120], number, "\n".join(kept)))
    return sections


def _spl_sections(path: Path, include: set[str]) -> list[Section]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    sections = []
    for sec in soup.find_all("section"):
        title_tag = sec.find("title", recursive=False)
        if title_tag is None:
            continue
        title = " ".join(title_tag.get_text(" ", strip=True).split())
        number = re.match(r"^(\d+)\.(\d+)", title)
        if not number or number.group(1) not in include:
            continue
        text_tag = sec.find("text", recursive=False)
        body = _clean(text_tag.get_text(" ", strip=True)) if text_tag else ""
        if body:
            sections.append(Section(title, None, body))
    return sections


def parse_document(
    path: Path,
    fmt: str,
    *,
    exclude_sections: list[str] | tuple[str, ...] = (),
    include_sections: list[str] | tuple[str, ...] = (),
    hyphen_keep_prefixes: Sequence[str] = HYPHEN_KEEP_PREFIXES,
) -> list[Section]:
    if not path.is_file():
        raise ParseError(f"document not found: {path.name}")
    if fmt == "html":
        return _html_sections(path, set(exclude_sections))
    if fmt == "pdf":
        return _pdf_sections(path, frozenset(p.lower() for p in hyphen_keep_prefixes))
    if fmt == "spl_xml":
        return _spl_sections(path, set(include_sections))
    raise ParseError(f"unknown document format {fmt!r}")
