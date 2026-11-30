"""Parse the source register `data/sources.md` (design §6.1): one table row per document.

Columns: Document | Local file | Version / date | URL | Retrieved | SHA-256. The local file is the
first backticked token in its cell; the hash is a backticked 64-hex string.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT

DEFAULT_SOURCES_PATH = REPO_ROOT / "data" / "sources.md"
_FILE = re.compile(r"`([^`]+)`")
_SHA = re.compile(r"^`?([0-9a-f]{64})`?$")


class SourcesError(Exception):
    pass


@dataclass(frozen=True)
class SourceEntry:
    title: str
    local_file: str
    version: str
    url: str
    retrieved: str
    sha256: str


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def load_sources(path: Path = DEFAULT_SOURCES_PATH) -> dict[str, SourceEntry]:
    if not path.is_file():
        raise SourcesError(f"source register not found: {path}")
    entries: dict[str, SourceEntry] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = _cells(line)
        if len(cells) != 6 or set(cells[0]) <= {"-", ":"} or not cells[1].startswith("`"):
            continue  # header, separator, or a non-document table
        file_match = _FILE.search(cells[1])
        if not file_match:
            continue
        local_file = file_match.group(1)
        sha = _SHA.match(cells[5])
        if not sha:
            raise SourcesError(f"{local_file}: SHA-256 is not a 64-character hex string")
        if local_file in entries:
            raise SourcesError(f"{local_file}: listed twice in the source register")
        entries[local_file] = SourceEntry(
            title=cells[0].replace("**", ""),
            local_file=local_file,
            version=cells[2],
            url=cells[3],
            retrieved=cells[4],
            sha256=sha.group(1),
        )
    return entries
