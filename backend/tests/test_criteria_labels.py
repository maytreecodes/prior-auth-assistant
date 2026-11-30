"""Task 21 AC1: plain rule names for criteria live in `config/criteria-labels.yaml`.

The file maps `<policy_id>` -> `<criterion_id>` -> a short plain-English name. It is display text
only: the criteria files in `data/criteria/` don't change. A bad labels file is a configuration
error at startup, never a per-request failure.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.criteria.file_store import FileCriteriaStore
from app.config import REPO_ROOT, ConfigError, Settings, load_criteria_labels
from app.main import create_app

CRITERIA_DIR = REPO_ROOT / "data" / "criteria"
LABELS_FILE = REPO_ROOT / "config" / "criteria-labels.yaml"
# "Short" plain-English name: a card title, not a sentence from the policy.
MAX_LABEL_CHARS = 80


def _criteria_pairs() -> set[tuple[str, str]]:
    """Every (policy_id, criterion_id) in the committed criteria files, from every section
    (indications, exclusions, product criteria, continuation)."""
    store = FileCriteriaStore(CRITERIA_DIR, demo_allow_unreviewed=True)
    pairs: set[tuple[str, str]] = set()
    for path in sorted(CRITERIA_DIR.glob("*.yaml")):
        policy_id, drug = path.stem.split("--")
        criteria = store.load(policy_id, drug).criteria
        pairs |= {(criteria.policy_id, c.id) for c in criteria.all_criteria()}
    return pairs


def _label_pairs(labels: dict[str, dict[str, str]]) -> set[tuple[str, str]]:
    return {(policy, cid) for policy, by_id in labels.items() for cid in by_id}


# ---- AC1: the committed labels file covers every criterion, with no orphans


def test_ac1_committed_labels_file_exists() -> None:
    assert LABELS_FILE.is_file(), "config/criteria-labels.yaml is missing"


def test_ac1_every_criterion_in_data_criteria_has_a_plain_label() -> None:
    labels = load_criteria_labels(LABELS_FILE)
    missing = sorted(_criteria_pairs() - _label_pairs(labels))
    assert missing == [], f"criteria without a plain label: {missing}"


def test_ac1_no_label_is_orphaned() -> None:
    labels = load_criteria_labels(LABELS_FILE)
    orphans = sorted(_label_pairs(labels) - _criteria_pairs())
    assert orphans == [], f"labels for criteria that don't exist: {orphans}"


def test_ac1_shared_criterion_ids_are_labelled_once_per_policy() -> None:
    # One UHC document covers several drugs, so the same (policy, criterion) pair appears in more
    # than one criteria file. It needs exactly one label, looked up by policy_id + criterion_id.
    labels = load_criteria_labels(LABELS_FILE)
    assert "DSC-crc" in labels["uhc-oncology-medication"]


def test_ac1_labels_are_short_plain_names() -> None:
    labels = load_criteria_labels(LABELS_FILE)
    for policy, by_id in labels.items():
        for cid, label in by_id.items():
            assert label.strip() == label and label, (policy, cid)
            assert len(label) <= MAX_LABEL_CHARS, (policy, cid, label)
            assert cid not in label, f"{policy} {cid}: the plain name repeats the policy code"


def test_ac1_loader_returns_policy_then_criterion_mapping(tmp_path: Path) -> None:
    path = tmp_path / "criteria-labels.yaml"
    path.write_text(
        "aetna-cpb-0890:\n"
        '  II.U.1-stage: "Cancer is advanced or has spread"\n'
        '  I.B: "Cancer grew on a previous immunotherapy"\n'
        "uhc-oncology-medication:\n"
        '  DSC-crc: "An approved use for colorectal cancer"\n',
        encoding="utf-8",
    )
    assert load_criteria_labels(path) == {
        "aetna-cpb-0890": {
            "II.U.1-stage": "Cancer is advanced or has spread",
            "I.B": "Cancer grew on a previous immunotherapy",
        },
        "uhc-oncology-medication": {"DSC-crc": "An approved use for colorectal cancer"},
    }


# ---- Edge: the labels file is missing or malformed -> clear config error


MALFORMED = {
    "not_yaml": "aetna-cpb-0890: [unclosed\n",
    "empty_file": "",
    "top_level_list": "- aetna-cpb-0890\n- uhc-oncology-medication\n",
    "policy_not_a_mapping": "aetna-cpb-0890: just a string\n",
    "label_not_a_string": "aetna-cpb-0890:\n  II.U.1-stage: [a, b]\n",
    "label_blank": 'aetna-cpb-0890:\n  II.U.1-stage: "   "\n',
    "label_null": "aetna-cpb-0890:\n  II.U.1-stage: null\n",
}


def test_missing_labels_file_is_a_clear_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="criteria-labels"):
        load_criteria_labels(tmp_path / "criteria-labels.yaml")


@pytest.mark.parametrize("content", MALFORMED.values(), ids=MALFORMED.keys())
def test_malformed_labels_file_is_a_clear_config_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "criteria-labels.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match="criteria-labels"):
        load_criteria_labels(path)


def test_settings_point_at_the_committed_labels_file_by_default(
    make_settings: Callable[..., Settings],
) -> None:
    assert make_settings().criteria_labels_file == LABELS_FILE


def _start(settings: Settings) -> None:
    """Build the app and run its startup, the way uvicorn would."""
    with TestClient(create_app(settings)):
        pass


def test_api_starts_with_the_committed_labels_file(
    make_settings: Callable[..., Settings],
) -> None:
    _start(make_settings())


def test_api_fails_at_startup_when_labels_file_is_missing(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    settings = make_settings(criteria_labels_file=tmp_path / "criteria-labels.yaml")
    with pytest.raises(ConfigError, match="criteria-labels"):
        _start(settings)


@pytest.mark.parametrize("content", MALFORMED.values(), ids=MALFORMED.keys())
def test_api_fails_at_startup_when_labels_file_is_malformed(
    make_settings: Callable[..., Settings], tmp_path: Path, content: str
) -> None:
    path = tmp_path / "criteria-labels.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match="criteria-labels"):
        _start(make_settings(criteria_labels_file=path))
