"""Task 15: the collaborator docs stay accurate. Relative links resolve, the demo script covers
all 5 demo cases, and the production-readiness doc names every mock adapter (AC2). No network."""

import re
from pathlib import Path

import pytest

from app.config import REPO_ROOT

DOCS = [
    REPO_ROOT / "README.md",
    REPO_ROOT / "docs" / "05-production-readiness.md",
    REPO_ROOT / "docs" / "demo-script.md",
    REPO_ROOT / "docs" / "beginners-guide.md",
]
GUIDE = REPO_ROOT / "docs" / "beginners-guide.md"
# [text](target) or [text](target "title"); images ![alt](src) are links too.
_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_EXTERNAL = re.compile(r"^(https?:|mailto:)", re.I)
_FENCE = re.compile(r"^(```|~~~).*?^\1", re.M | re.S)
_INLINE_CODE = re.compile(r"`[^`\n]*`")


def _links(text: str) -> list[str]:
    """Link targets outside code blocks and inline code."""
    prose = _INLINE_CODE.sub("", _FENCE.sub("", text))
    return _LINK.findall(prose)


def _local_path(target: str) -> str | None:
    if _EXTERNAL.match(target) or target.startswith("#"):
        return None
    path = target.split("#", 1)[0].split("?", 1)[0]
    return path or None


@pytest.mark.parametrize("doc", DOCS, ids=[p.name for p in DOCS])
def test_the_doc_exists(doc: Path) -> None:
    assert doc.is_file(), f"missing {doc.relative_to(REPO_ROOT)}"


@pytest.mark.parametrize("doc", DOCS, ids=[p.name for p in DOCS])
def test_every_relative_link_resolves(doc: Path) -> None:
    broken = []
    for target in _links(doc.read_text(encoding="utf-8")):
        path = _local_path(target)
        if path is not None and not (doc.parent / path).exists():
            broken.append(f"{doc.relative_to(REPO_ROOT)}: {target}")
    assert not broken, "broken links:\n" + "\n".join(broken)


def test_the_link_finder_skips_what_it_should() -> None:
    sample = (
        "[a](docs/x.md#part) [b](https://example.test/x) [c](#anchor) [d](mailto:x@example.test)"
        " [e](../y.md?raw=1) ![img](shot.png) `[code](not/a/link.md)`\n"
        "```\n[fenced](not/either.md)\n```\n"
    )
    targets = [t for t in (_local_path(t) for t in _links(sample)) if t]
    assert targets == ["docs/x.md", "../y.md", "shot.png"]


# ---- AC3: the demo script covers each demo case


def _demo_sections() -> dict[int, str]:
    text = (REPO_ROOT / "docs" / "demo-script.md").read_text(encoding="utf-8")
    heads = list(re.finditer(r"(?m)^#{1,6}\s.*?\bCase\s+([1-5])\b.*$", text))
    sections: dict[int, str] = {}
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        sections.setdefault(int(head.group(1)), text[head.start() : end])
    return sections


def test_the_demo_script_has_a_section_for_each_demo_case() -> None:
    assert sorted(_demo_sections()) == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("case", [1, 2, 3, 4, 5])
def test_each_demo_case_says_what_is_on_screen_and_the_point_it_makes(case: int) -> None:
    section = _demo_sections().get(case, "")
    assert "On screen" in section, f"Case {case}: no 'On screen'"
    assert "Point" in section, f"Case {case}: no 'Point'"


# ---- AC2: every mock adapter is in the production-readiness doc


def _mock_classes() -> set[str]:
    names: set[str] = set()
    for path in (REPO_ROOT / "backend" / "app" / "adapters").rglob("*.py"):
        names |= set(re.findall(r"(?m)^class (Mock\w+)", path.read_text(encoding="utf-8")))
    return names


def test_the_production_readiness_doc_names_every_mock_adapter() -> None:
    mocks = _mock_classes()
    assert mocks, "found no Mock* adapter classes"
    doc = (REPO_ROOT / "docs" / "05-production-readiness.md").read_text(encoding="utf-8")
    missing = sorted(m for m in mocks if not re.search(rf"\b{m}\b", doc))
    assert not missing, f"docs/05-production-readiness.md doesn't list: {', '.join(missing)}"


# ---- the beginner's guide names real files and scripts


def test_the_guide_names_backend_files_that_exist() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    paths = sorted(set(re.findall(r"`(backend/app/[^`\s]*)`", text)))
    assert paths, "the guide names no backend/app/ paths"
    missing = [p for p in paths if not (REPO_ROOT / p).exists()]
    assert not missing, "docs/beginners-guide.md names missing paths: " + ", ".join(missing)


def test_the_guide_names_scripts_that_exist() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    scripts = sorted(set(re.findall(r"uv run python \.\./scripts/([\w.-]+\.py)", text)))
    assert scripts, "the guide names no scripts"
    missing = [s for s in scripts if not (REPO_ROOT / "scripts" / s).is_file()]
    assert not missing, "docs/beginners-guide.md names missing scripts: " + ", ".join(missing)
