"""Split policy documents into titled sections (design §6.2). Source text is data, never executed.

- HTML: sections follow h1–h4 headings, titled by their heading path ("Policy > Exclusions").
  `nav`, `header`, `footer`, `script`, `style` are dropped; `<main>` is used when present.
  An excluded heading drops everything until the next heading at the same or a higher level.
- PDF: one section per page (page numbers kept), titled by the page's first line.
- FDA SPL XML: the numbered subsections of the included top-level sections (e.g. "1").
"""

import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from bs4.element import NavigableString
from pypdf import PdfReader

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


def _clean(text: str) -> str:
    text = text.replace(" ", " ").replace("�", " ")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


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


def _pdf_sections(path: Path) -> list[Section]:
    pages = [_clean(page.extract_text() or "").splitlines() for page in PdfReader(str(path)).pages]
    running = _running_lines(pages)
    sections = []
    for number, lines in enumerate(pages, start=1):
        edge = set(_edges(lines))
        kept = [line for line in lines if not (line in edge and _shape(line) in running)]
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
) -> list[Section]:
    if not path.is_file():
        raise ParseError(f"document not found: {path.name}")
    if fmt == "html":
        return _html_sections(path, set(exclude_sections))
    if fmt == "pdf":
        return _pdf_sections(path)
    if fmt == "spl_xml":
        return _spl_sections(path, set(include_sections))
    raise ParseError(f"unknown document format {fmt!r}")
