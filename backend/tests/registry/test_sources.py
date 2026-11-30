from pathlib import Path

import pytest

from app.registry.sources import SourcesError, load_sources

SHA_A = "a" * 64
SHA_B = "b" * 64

TABLE = f"""# Source register

| Document | Local file (`data/policies/`) | Version / date | URL | Retrieved | SHA-256 |
|---|---|---|---|---|---|
| Policy A | `a.html` | v1, 2026 | https://example.test/a | 2026-11-29 (Claude) | `{SHA_A}` |
| Policy B | `b.pdf` (image-only print) | Last review 10/27/2026 | https://example.test/b | 2026-11-28 (Maitri) | `{SHA_B}` |

## Synthetic data

| Dataset | Local file (gitignored) | Version / date | URL | Retrieved | SHA-256 |
|---|---|---|---|---|---|
| Synthea | `data/patients/raw/x.zip` (114 files) | latest | https://example.test/x | 2026-11-29 | `{"c" * 64}` |
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "sources.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_parses_rows_by_local_file(tmp_path: Path) -> None:
    sources = load_sources(_write(tmp_path, TABLE))
    a = sources["a.html"]
    assert a.title == "Policy A"
    assert a.version == "v1, 2026"
    assert a.url == "https://example.test/a"
    assert a.retrieved == "2026-11-29 (Claude)"
    assert a.sha256 == SHA_A


def test_extra_text_after_the_file_name_is_ignored(tmp_path: Path) -> None:
    assert load_sources(_write(tmp_path, TABLE))["b.pdf"].sha256 == SHA_B


def test_bad_hash_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SourcesError, match="a.html"):
        load_sources(_write(tmp_path, TABLE.replace(SHA_A, "not-a-hash")))


def test_duplicate_file_is_rejected(tmp_path: Path) -> None:
    text = TABLE.replace("`b.pdf` (image-only print)", "`a.html`")
    with pytest.raises(SourcesError, match="a.html"):
        load_sources(_write(tmp_path, text))


def test_missing_register_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(SourcesError, match="not found"):
        load_sources(tmp_path / "none.md")


def test_every_repo_catalog_document_is_in_the_repo_register() -> None:
    from app.registry.catalog import load_catalog

    sources = load_sources()
    missing = [d.file for d in load_catalog().documents if d.file not in sources]
    assert missing == []
