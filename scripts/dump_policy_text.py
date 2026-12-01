"""Print a policy document's parsed text: exactly the text criteria quotes are verified against.

Run from backend/:  uv run python ../scripts/dump_policy_text.py aetna-cpb-0890 > ../tmp.txt
Sections are printed as "=== <section> (page N) ===" headers followed by their text.
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.ingest.parsers import parse_document  # noqa: E402
from app.registry.catalog import load_catalog  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: dump_policy_text.py <document-id>")
    doc = load_catalog().document(sys.argv[1])
    sections = parse_document(
        REPO_ROOT / "data" / "policies" / doc.file,
        doc.format,
        exclude_sections=doc.exclude_sections,
        include_sections=doc.include_sections,
        hyphen_keep_prefixes=load_settings().ingest.hyphen_keep_prefixes,
    )
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    for section in sections:
        page = f" (page {section.page})" if section.page else ""
        print(f"=== {section.title}{page} ===\n{section.text}\n")


if __name__ == "__main__":
    main()
