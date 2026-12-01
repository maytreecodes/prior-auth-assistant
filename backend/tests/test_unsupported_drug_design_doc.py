"""Task 28 scope: design §7 no longer says an unsupported drug halts straight to `finalize`.
An unsupported insurer or plan still does. No network."""

import re

from app.config import REPO_ROOT

DESIGN = REPO_ROOT / "docs" / "02-design.md"


def _halt_sentences() -> list[str]:
    text = DESIGN.read_text(encoding="utf-8")
    return re.findall(r"[^.]*straight to `finalize`[^.]*\.", text)


def test_scope_design_section_7_does_not_say_an_unsupported_drug_halts_to_finalize() -> None:
    sentences = _halt_sentences()
    assert sentences, "design §7 should still say which steps halt straight to `finalize`"
    for sentence in sentences:
        assert not re.search(r"\bdrug\b", sentence), sentence
