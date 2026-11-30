from typing import Literal

import pytest
from pydantic import BaseModel

from app.adapters.llm.parsing import parse_structured, strip_reasoning


class Verdict(BaseModel):
    status: Literal["met", "not_met", "unknown"]
    quote: str


def test_plain_json_parses() -> None:
    value, error = parse_structured('{"status": "met", "quote": "x"}', Verdict)
    assert value == Verdict(status="met", quote="x")
    assert error is None


def test_json_in_code_fence_parses() -> None:
    text = 'Here you go:\n```json\n{"status": "not_met", "quote": "y"}\n```\nThanks'
    value, _ = parse_structured(text, Verdict)
    assert value == Verdict(status="not_met", quote="y")


def test_think_block_is_stripped() -> None:
    text = (
        '<think>The {criterion} says... maybe {"status": "met"}</think>\n'
        '{"status": "unknown", "quote": ""}'
    )
    value, _ = parse_structured(text, Verdict)
    assert value == Verdict(status="unknown", quote="")


def test_unclosed_think_prefix_is_stripped() -> None:
    # Some models omit the opening tag and only emit "...reasoning</think>answer".
    text = 'reasoning about {braces} here</think>{"status": "met", "quote": "q"}'
    value, _ = parse_structured(text, Verdict)
    assert value == Verdict(status="met", quote="q")


def test_free_text_preamble_with_braces_picks_the_valid_object() -> None:
    text = (
        "Let me think. The schema is {status, quote}. "
        'Final answer: {"status": "met", "quote": "has {curly} text"}'
    )
    value, _ = parse_structured(text, Verdict)
    assert value == Verdict(status="met", quote="has {curly} text")


def test_invalid_json_returns_error() -> None:
    value, error = parse_structured('{"status": "met", "quote": ', Verdict)
    assert value is None
    assert error


def test_schema_violation_returns_error() -> None:
    value, error = parse_structured('{"status": "probably", "quote": "x"}', Verdict)
    assert value is None
    assert error is not None
    assert "status" in error


@pytest.mark.parametrize("text", ["", "   ", "<think>only thinking</think>"])
def test_empty_reply_returns_error(text: str) -> None:
    value, error = parse_structured(text, Verdict)
    assert value is None
    assert error


def test_strip_reasoning_leaves_normal_text_alone() -> None:
    assert strip_reasoning('{"a": 1}') == '{"a": 1}'


def test_nested_object_is_never_mistaken_for_the_answer() -> None:
    # Regression (reviewer): an inner object must not be tried before its container.
    text = '{"status": "not_met", "quote": "x", "alternatives": [{"status": "met", "quote": "y"}]}'
    value, _ = parse_structured(text, Verdict)
    assert value == Verdict(status="not_met", quote="x")


def test_deeply_nested_input_returns_error_not_exception() -> None:
    value, error = parse_structured('{"a":' * 100_000, Verdict)
    assert value is None
    assert error


def test_missing_field_returns_error() -> None:
    value, error = parse_structured('{"status": "met"}', Verdict)
    assert value is None
    assert error is not None
    assert "quote" in error
