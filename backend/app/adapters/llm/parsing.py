"""Turn a model's raw reply into a validated Pydantic object.

Free models often wrap JSON in reasoning (`<think>…</think>`), code fences or prose (design §10).
We strip reasoning, then try candidate JSON objects from last to first and keep the first one that
passes the schema.
"""

import json
import re

from pydantic import BaseModel, ValidationError

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_DECODER = json.JSONDecoder()


def strip_reasoning(text: str) -> str:
    text = _THINK_BLOCK.sub("", text)
    # A model may emit only the closing tag ("reasoning…</think>answer").
    if "</think>" in text.lower():
        text = re.split(r"</think>", text, flags=re.IGNORECASE)[-1]
    # An unterminated <think> means the answer never arrived.
    if "<think>" in text.lower():
        text = re.split(r"<think>", text, flags=re.IGNORECASE)[0]
    return text.strip()


def _json_objects(text: str) -> list[object]:
    """Top-level JSON objects in the text, in order. Objects nested inside a decoded object are
    skipped, so an inner {"status": "met"} can never stand in for its container."""
    found: list[object] = []
    pos = text.find("{")
    while pos != -1:
        try:
            obj, end = _DECODER.raw_decode(text, pos)
        except json.JSONDecodeError:
            pos = text.find("{", pos + 1)
            continue
        except RecursionError:
            break  # pathologically nested input: stop rather than retry every inner '{'
        found.append(obj)
        pos = text.find("{", end)
    return found


def _candidates(text: str) -> list[object]:
    fenced = [obj for block in _FENCE.findall(text) for obj in _json_objects(block)]
    return list(reversed(fenced or _json_objects(text)))


def parse_structured[T: BaseModel](text: str, schema: type[T]) -> tuple[T | None, str | None]:
    """Return (value, None) on success or (None, error) — never raises."""
    cleaned = strip_reasoning(text)
    if not cleaned:
        return None, "empty reply"
    candidates = _candidates(cleaned)
    if not candidates:
        return None, "no JSON object found in the reply"
    first_error = ""
    for obj in candidates:
        try:
            return schema.model_validate(obj), None
        except ValidationError as exc:
            if not first_error:
                fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in exc.errors())
                first_error = f"JSON did not match the schema (fields: {fields})"
    return None, first_error
