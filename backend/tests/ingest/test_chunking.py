from app.ingest.chunking import chunk_sections
from app.ingest.parsers import Section


def test_short_sections_become_one_chunk_each_with_stable_ids() -> None:
    sections = [
        Section(title="Policy > Criteria for Initial Approval", page=None, text="Must be MSI-H."),
        Section(title="Coverage Rationale", page=3, text="Mvasi is preferred."),
    ]
    chunks = chunk_sections("aetna-cpb-0890", sections, max_chars=500, overlap=50)
    assert [c.id for c in chunks] == [
        "aetna-cpb-0890#policy-criteria-for-initial-approval#p0#0",
        "aetna-cpb-0890#coverage-rationale#p3#0",
    ]
    assert chunks[1].page == 3
    assert chunks[0].section == "Policy > Criteria for Initial Approval"


def test_same_input_gives_same_ids() -> None:
    sections = [Section(title="A", page=1, text="word " * 400)]
    first = [c.id for c in chunk_sections("d", sections, max_chars=300, overlap=60)]
    second = [c.id for c in chunk_sections("d", sections, max_chars=300, overlap=60)]
    assert first == second


def test_long_section_is_split_with_overlap_and_nothing_is_lost() -> None:
    sentences = [f"Sentence number {i} about criteria." for i in range(60)]
    text = " ".join(sentences)
    chunks = chunk_sections("d", [Section(title="A", page=1, text=text)], max_chars=300, overlap=80)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 for c in chunks)
    assert [c.seq for c in chunks] == list(range(len(chunks)))
    for sentence in sentences:  # every sentence survives intact in at least one chunk
        assert any(sentence in c.text for c in chunks)
    # consecutive chunks overlap
    assert chunks[0].text[-40:] in chunks[1].text


def test_duplicate_section_titles_on_one_page_get_distinct_ids() -> None:
    sections = [
        Section(title="Exclusions", page=None, text="a"),
        Section(title="Exclusions", page=None, text="b"),
    ]
    ids = [c.id for c in chunk_sections("d", sections, max_chars=500, overlap=50)]
    assert len(set(ids)) == 2


def test_empty_and_whitespace_sections_are_skipped() -> None:
    sections = [Section(title="A", page=1, text="   "), Section(title="B", page=1, text="")]
    assert chunk_sections("d", sections, max_chars=500, overlap=50) == []


def test_untitled_section_gets_a_slug() -> None:
    (chunk,) = chunk_sections("d", [Section(title="", page=2, text="x")], max_chars=500, overlap=50)
    assert chunk.id == "d#untitled#p2#0"
