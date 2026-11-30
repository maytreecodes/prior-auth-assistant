"""Task 14 AC6: recorded mode answers model calls from a file keyed by the exact prompt, with no
network call, and fails safe (a non-retryable provider error) on anything not recorded."""

import json
from pathlib import Path

import pytest

from app.adapters.llm.recorded import MockRecordedLlm
from app.config import load_settings
from app.ports.llm import ChatMessage, ChatReply, ProviderError

PROMPT_ID = "criterion_eval"
MESSAGES = (
    ChatMessage("system", "You judge criteria. Synthetic test prompt."),
    ChatMessage("user", "<chart>Stage IV (metastatic)</chart>"),
)
REPLY = '{"results": [], "self_confidence": "high"}'


def _llm() -> MockRecordedLlm:
    return MockRecordedLlm({MockRecordedLlm.key(PROMPT_ID, MESSAGES): REPLY})


def test_a_recorded_prompt_returns_its_reply() -> None:
    reply = _llm().chat(MESSAGES, json_mode=True, prompt_id=PROMPT_ID)
    assert isinstance(reply, ChatReply)
    assert reply.text == REPLY
    assert (reply.provider, reply.model) == ("recorded", "recorded")


def test_it_identifies_itself_as_recorded() -> None:
    llm = _llm()
    assert (llm.name, llm.model) == ("recorded", "recorded")


def test_the_same_prompt_can_be_answered_again() -> None:
    llm = _llm()
    for _ in range(2):  # a retried job asks again; recordings are not consumed
        assert llm.chat(MESSAGES, json_mode=True, prompt_id=PROMPT_ID).text == REPLY


def test_an_unrecorded_prompt_raises_a_non_retryable_error_naming_the_prompt_id() -> None:
    other = (MESSAGES[0], ChatMessage("user", "<chart>Something never recorded</chart>"))
    with pytest.raises(ProviderError) as exc:
        _llm().chat(other, json_mode=True, prompt_id=PROMPT_ID)
    assert exc.value.retryable is False
    assert PROMPT_ID in str(exc.value)
    assert "Something never recorded" not in str(exc.value)  # no prompt (chart) text leaks


def test_an_empty_recording_set_answers_nothing() -> None:
    with pytest.raises(ProviderError):
        MockRecordedLlm({}).chat(MESSAGES, json_mode=False, prompt_id=PROMPT_ID)


def test_the_key_is_a_sha256_hex_digest_and_stable() -> None:
    key = MockRecordedLlm.key(PROMPT_ID, MESSAGES)
    assert len(key) == 64 and all(c in "0123456789abcdef" for c in key)
    assert key == MockRecordedLlm.key(PROMPT_ID, list(MESSAGES))


@pytest.mark.parametrize(
    ("prompt_id", "messages"),
    [
        ("doc_request", MESSAGES),
        (PROMPT_ID, (MESSAGES[0], ChatMessage("user", "<chart>Stage IV (metastatic) </chart>"))),
        (PROMPT_ID, (ChatMessage("user", MESSAGES[0].content), MESSAGES[1])),
        (PROMPT_ID, (MESSAGES[1], MESSAGES[0])),
        (PROMPT_ID, MESSAGES[:1]),
        (PROMPT_ID, (*MESSAGES, ChatMessage("assistant", ""))),
    ],
    ids=["prompt-id", "content", "role", "order", "fewer-messages", "extra-empty-message"],
)
def test_anything_that_changes_the_prompt_changes_the_key(
    prompt_id: str, messages: tuple[ChatMessage, ...]
) -> None:
    assert MockRecordedLlm.key(prompt_id, messages) != MockRecordedLlm.key(PROMPT_ID, MESSAGES)
    with pytest.raises(ProviderError):
        _llm().chat(messages, json_mode=True, prompt_id=prompt_id)


def test_content_boundaries_are_part_of_the_key() -> None:
    a = (ChatMessage("user", "ab"), ChatMessage("user", "c"))
    b = (ChatMessage("user", "a"), ChatMessage("user", "bc"))
    assert MockRecordedLlm.key(PROMPT_ID, a) != MockRecordedLlm.key(PROMPT_ID, b)


def test_from_file_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps({MockRecordedLlm.key(PROMPT_ID, MESSAGES): REPLY}), encoding="utf-8")
    llm = MockRecordedLlm.from_file(path)
    assert llm.chat(MESSAGES, json_mode=True, prompt_id=PROMPT_ID).text == REPLY


# ---- the setting that turns recorded mode on


def test_the_recordings_setting_is_off_by_default() -> None:
    assert load_settings(env={}).llm.recorded_responses is None


def test_the_recordings_setting_comes_from_the_environment(tmp_path: Path) -> None:
    path = tmp_path / "recordings.json"
    settings = load_settings(env={"PRIOR_AUTH_RECORDED_LLM": str(path)})
    assert settings.llm.recorded_responses == path
