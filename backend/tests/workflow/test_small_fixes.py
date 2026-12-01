"""Task 33 AC1 and AC2: the care-team note names the insurer's preferred product, and a criterion
left Unknown because the model couldn't be reached says so (not "parse failure").

Synthetic patients and FakeLlm only: no network, no API keys.
"""

import re
from pathlib import Path

import pytest

from app.adapters.llm.fake import FakeLlm
from app.ports.llm import ProviderError, ProviderUnavailable
from app.workflow.events import EhrOrderEvent
from app.workflow.graph import CaseRunResult, run_case
from app.workflow.recorder import OutboxDraft
from tests.workflow.conftest import CRITERIA_DIR, Harness, Verdict, order, verdicts
from tests.workflow.test_case_reasons import _hostile_deps
from tests.workflow.test_ordered_product_rules import _swapped_harness
from tests.workflow.test_workflow import DEMO1_MET

NOTE = '{"subject": "Criteria not met", "body": "Reasons and alternatives."}'
DSC = {"DSC-crc": Verdict("met", [("dx-crc", "code.text")])}
# demo-3 (UHC, Avastin J9035): both preferred-product rules come back unmet, so the drug is NOT_MET.
DEMO3 = {**DSC, "PPC-intolerance": Verdict("not_met"), "PPC-attestation": Verdict("not_met")}
G7 = {
    "I.E": Verdict("met", [("dx-crc", "code.text")]),
    **{x: Verdict("not_met") for x in ("EIU-I.squamous-lung", "EIU-II", "EIU-IV")},
}
G11 = {**DEMO1_MET, "II.U.1-drivers": Verdict("not_met", [("egfr", "valueCodeableConcept.text")])}
UHC_BEV = "uhc-oncology-medication--bevacizumab.yaml"

P2P = "or request a peer-to-peer review with the insurer's medical director."
# Task 33 AC1, word for word.
MVASI_SENTENCE = (
    "Consider the insurer's preferred product, Mvasi (Q5107), or request a peer-to-peer "
    "review with the insurer's medical director."
)
# The sentence today, kept when no unmet product rule names a preferred product.
CURRENT_SENTENCE = (
    "Consider the insurer's preferred product if one applies, or request a peer-to-peer "
    "review with the insurer's medical director."
)

UNREACHABLE = "the model couldn't be reached"
PARSE = "parse failure"
_ALTERNATIVES = re.compile(r"<alternatives>\n(.*?)\n</alternatives>", re.S)


# ---- helpers


def _run(case_id: str, script: dict[str, list[object]], h: Harness | None = None):  # type: ignore[no-untyped-def]
    h = h or Harness(FakeLlm(script))  # type: ignore[arg-type]
    result = run_case(h.deps(), f"case-{case_id}", EhrOrderEvent.model_validate(order(case_id)))
    return result, h


def _alternatives_sent(h: Harness) -> str:
    """The `alternatives` value rendered into the care_team_note prompt (the FakeLlm input)."""
    calls = [c for c in h.llm.calls if c.prompt_id == "care_team_note"]
    assert len(calls) == 1, "expected exactly one care_team_note model call"
    user = "\n".join(m.content for m in calls[0].messages if m.role == "user")
    found = _ALTERNATIVES.search(user)
    assert found, "the care_team_note prompt has no <alternatives> block"
    return found.group(1)


def _care_team_note(h: Harness) -> OutboxDraft:
    notes = [d for d in h.recorder.outbox if d.kind == "care_team_note"]
    assert len(notes) == 1
    return notes[0]


def _criteria_with(tmp_path: Path, old: str, new: str, file_name: str = UHC_BEV) -> Path:
    """Copies of the committed criteria files with `old` replaced by `new` in `file_name`."""
    directory = tmp_path / "criteria"
    directory.mkdir()
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if path.name == file_name:
            assert old in text, f"{file_name}: expected {old!r} to replace"
            text = text.replace(old, new)
        (directory / path.name).write_text(text, encoding="utf-8")
    return directory


def _demo3_with_preferred(tmp_path: Path, codes: str, script: dict[str, list[object]]):  # type: ignore[no-untyped-def]
    """demo-3 with the UHC bevacizumab product rules' `preferred_products` set to `codes`."""
    criteria_dir = _criteria_with(
        tmp_path, "preferred_products: [Q5107]", f"preferred_products: [{codes}]"
    )
    h = Harness(FakeLlm(script), criteria_dir=criteria_dir)  # type: ignore[arg-type]
    return _run("demo-3", script, h)


def _bev(result: CaseRunResult):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == "bevacizumab")


def _pembro(result: CaseRunResult):  # type: ignore[no-untyped-def]
    return next(d for d in result.drugs if d.drug_id == "pembrolizumab")


# ---- AC1: the preferred drug is named (model-written note)


def test_ac1_demo3_model_note_alternatives_name_mvasi_word_for_word() -> None:
    result, h = _run("demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": [NOTE]})
    assert result.status == "NOT_MET"
    assert _bev(result).outcome == "NOT_MET"
    # Both unmet PPC rules list Q5107: Mvasi is named once, from the catalog.
    assert _alternatives_sent(h) == MVASI_SENTENCE
    assert _care_team_note(h).generated_by == "llm"


def test_ac1_two_preferred_products_are_both_named_joined_with_or_in_catalog_order() -> None:
    # Aetna lists Mvasi (Q5107) and Alymsys (Q5126) as preferred for Avastin (CPS-avastin).
    spec = {**G7, "CPS-avastin": Verdict("not_met")}
    h, event = _swapped_harness(
        "g7-policy-silent",
        "Q5107",
        "J9035",
        {"criterion_eval": [verdicts(spec)], "care_team_note": [NOTE]},
    )
    result = run_case(h.deps(), "case-g7-avastin", event)
    assert result.status == "NOT_MET"
    alternatives = _alternatives_sent(h)
    assert alternatives.startswith("Consider the insurer's preferred product")
    assert "Mvasi (Q5107) or Alymsys (Q5126)" in alternatives
    assert alternatives.endswith(f", {P2P}")
    assert "if one applies" not in alternatives


def test_ac1_preferred_products_follow_catalog_order_not_the_criteria_file_order(
    tmp_path: Path,
) -> None:
    # The file lists Alymsys first; the catalog lists Mvasi (Q5107) before Alymsys (Q5126).
    script: dict[str, list[object]] = {
        "criterion_eval": [verdicts(DEMO3)],
        "care_team_note": [NOTE],
    }
    result, h = _demo3_with_preferred(tmp_path, "Q5126, Q5107", script)
    assert result.status == "NOT_MET"
    alternatives = _alternatives_sent(h)
    assert "Mvasi (Q5107) or Alymsys (Q5126)" in alternatives
    assert "Alymsys (Q5126) or Mvasi (Q5107)" not in alternatives


def test_ac1_preferred_code_missing_from_catalog_is_named_by_its_code_alone(
    tmp_path: Path,
) -> None:
    script: dict[str, list[object]] = {
        "criterion_eval": [verdicts(DEMO3)],
        "care_team_note": [NOTE],
    }
    result, h = _demo3_with_preferred(tmp_path, "Q9999", script)  # no such product in the catalog
    assert result.status == "NOT_MET"
    assert _alternatives_sent(h) == (
        "Consider the insurer's preferred product, Q9999, or request a peer-to-peer "
        "review with the insurer's medical director."
    )


def test_ac1_known_and_unknown_preferred_codes_together_name_both_without_crashing(
    tmp_path: Path,
) -> None:
    script: dict[str, list[object]] = {
        "criterion_eval": [verdicts(DEMO3)],
        "care_team_note": [NOTE],
    }
    result, h = _demo3_with_preferred(tmp_path, "Q5107, Q9999", script)
    assert result.status == "NOT_MET"
    alternatives = _alternatives_sent(h)
    assert "Mvasi (Q5107)" in alternatives
    assert "Q9999" in alternatives
    assert "(Q9999)" not in alternatives  # no invented product name for an unknown code
    assert " or " in alternatives.split(", or request")[0]  # the two are joined with "or"
    assert alternatives.endswith(f", {P2P}")


def test_ac1_no_unmet_product_rule_keeps_the_current_sentence() -> None:
    # G11: Keytruda is NOT_MET on a criterion; Aetna's pembrolizumab file has no product rules.
    result, h = _run(
        "g11-egfr-positive", {"criterion_eval": [verdicts(G11)], "care_team_note": [NOTE]}
    )
    assert result.status == "NOT_MET"
    assert _pembro(result).outcome == "NOT_MET"
    assert _alternatives_sent(h) == CURRENT_SENTENCE


# ---- AC1: the template fallback (model fails) names the preferred drug too


def test_ac1_template_fallback_names_mvasi_when_the_note_model_call_fails() -> None:
    # No care_team_note reply scripted: FakeLlm raises a provider error, so the template is used.
    result, h = _run("demo-3", {"criterion_eval": [verdicts(DEMO3)]})
    assert result.status == "NOT_MET"
    note = _care_team_note(h)
    assert note.generated_by == "template"
    assert MVASI_SENTENCE in note.body
    assert CURRENT_SENTENCE not in note.body


def test_ac1_template_fallback_after_unreadable_note_replies_names_mvasi() -> None:
    result, h = _run(
        "demo-3", {"criterion_eval": [verdicts(DEMO3)], "care_team_note": ["not json", "nope"]}
    )
    assert result.status == "NOT_MET"
    note = _care_team_note(h)
    assert note.generated_by == "template"
    assert MVASI_SENTENCE in note.body


def test_ac1_template_fallback_with_two_preferred_products_names_both() -> None:
    spec = {**G7, "CPS-avastin": Verdict("not_met")}
    h, event = _swapped_harness(
        "g7-policy-silent", "Q5107", "J9035", {"criterion_eval": [verdicts(spec)]}
    )
    result = run_case(h.deps(), "case-g7-avastin-template", event)
    assert result.status == "NOT_MET"
    note = _care_team_note(h)
    assert note.generated_by == "template"
    assert "Mvasi (Q5107) or Alymsys (Q5126)" in note.body
    assert P2P in note.body


def test_ac1_template_fallback_without_unmet_product_rule_keeps_the_current_sentence() -> None:
    result, h = _run("g11-egfr-positive", {"criterion_eval": [verdicts(G11)]})
    assert result.status == "NOT_MET"
    note = _care_team_note(h)
    assert note.generated_by == "template"
    assert CURRENT_SENTENCE in note.body


# ---- AC2: a model that couldn't be reached is not a "parse failure"


def _asked(result: CaseRunResult):  # type: ignore[no-untyped-def]
    """demo-1's Keytruda criteria that were asked of the model (every one is in the chunks)."""
    pembro = _pembro(result)
    asked = [r for r in pembro.results if pembro.kinds[r.criterion_id] != "product"]
    assert asked, "expected Keytruda criteria"
    return asked


@pytest.mark.parametrize(
    "failure",
    [
        ProviderError("nim", "timeout after 60s", retryable=True, status=None),
        ProviderError("fake", "HTTP 500", retryable=False, status=500),
        ProviderUnavailable([ProviderError("nim", "HTTP 503", retryable=True, status=503)]),
    ],
    ids=["timeout", "provider-error", "provider-unavailable"],
)
def test_ac2_model_call_failure_marks_each_criterion_the_model_couldnt_be_reached(
    failure: ProviderError,
) -> None:
    result, _ = _run("demo-1", {"criterion_eval": [failure]})
    for r in _asked(result):
        assert r.status == "unknown", r.criterion_id
        assert r.verification_note == UNREACHABLE, r.criterion_id
        assert r.verification_note != PARSE
    assert result.status == "NEEDS_HUMAN_REVIEW"


def test_ac2_no_scripted_reply_is_a_provider_error_and_says_unreachable() -> None:
    # FakeLlm raises a ProviderError when nothing is scripted.
    result, _ = _run("demo-1", {})
    assert {r.verification_note for r in _asked(result)} == {UNREACHABLE}


def test_ac2_real_parse_failure_keeps_the_parse_failure_label() -> None:
    result, _ = _run("demo-1", {"criterion_eval": ["not json", "still not json"]})
    for r in _asked(result):
        assert r.status == "unknown", r.criterion_id
        assert r.verification_note == PARSE, r.criterion_id


def test_ac2_parse_failure_then_successful_retry_leaves_no_failure_note() -> None:
    result, _ = _run("demo-1", {"criterion_eval": ["not json", verdicts(DEMO1_MET)]})
    statuses = {r.criterion_id: r.status for r in _asked(result)}
    assert statuses["II.U.1-stage"] == "met"  # the retried answer was used
    for r in _asked(result):
        assert r.verification_note not in (PARSE, UNREACHABLE), r.criterion_id


def test_ac2_refused_prompt_keeps_its_current_label() -> None:
    # A chart note holding a data delimiter: the prompt is refused before any model call.
    h = Harness(FakeLlm({"criterion_eval": [verdicts(DEMO1_MET)]}))
    result = run_case(
        _hostile_deps(h), "case-hostile", EhrOrderEvent.model_validate(order("demo-1"))
    )
    assert h.llm.calls == []
    for r in _asked(result):
        assert r.status == "unknown", r.criterion_id
        assert r.verification_note != UNREACHABLE, r.criterion_id
        assert r.verification_note == PARSE, r.criterion_id  # unchanged by Task 33


def test_ac2_g14_target_drug_unreachable_note_and_backbone_untouched() -> None:
    timeout = ProviderError("nim", "timeout after 60s", retryable=True, status=None)
    result, _ = _run("g14-uhc-mvasi", {"criterion_eval": [timeout]})
    bev = _bev(result)
    asked = [r for r in bev.results if bev.kinds[r.criterion_id] != "product"]
    assert asked and {r.verification_note for r in asked} == {UNREACHABLE}
    for drug in (d for d in result.drugs if d.role != "target"):
        assert drug.results == []


def test_ac2_criterion_missing_from_a_usable_answer_is_not_called_unreachable() -> None:
    # A usable answer that leaves one criterion out: that one is "the model gave no result".
    spec = {k: v for k, v in DEMO1_MET.items() if k != "II.U.1-drivers"}
    result, _ = _run("demo-1", {"criterion_eval": [verdicts(spec)]})
    notes = {r.criterion_id: r.verification_note for r in _asked(result)}
    assert notes["II.U.1-drivers"] == "the model gave no result"
    assert UNREACHABLE not in notes.values()
