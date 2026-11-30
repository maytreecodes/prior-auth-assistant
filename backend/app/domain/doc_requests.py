"""Who should a document request go to? (PRD FR-10) Chosen by rule, never by the model.

- A note saying a result is pending at an outside / reference lab → the outside lab.
- A note saying records are with the referring practice → the referring provider.
- Otherwise → internal staff (e.g. the result may already be in the practice, just not filed).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.citations import resolve_path
from app.ports.chart import FhirBundle

Recipient = Literal["outside_lab", "referring_provider", "internal_staff"]

_OUTSIDE_LAB = re.compile(r"(outside|reference|external) lab(oratory)?", re.I)
_PENDING = re.compile(r"pending|sent to|awaiting", re.I)
_REFERRING = re.compile(r"referring (provider|practice|physician)|outside records", re.I)


@dataclass(frozen=True)
class RecipientChoice:
    recipient: Recipient
    reason: str
    evidence_resource: str | None = None


def choose_recipient(bundle: FhirBundle, cited: Sequence[str] = ()) -> RecipientChoice:
    """`cited` are the resources the missing-evidence result points to (e.g. the pending-lab
    note). They decide first; only if none names a source is the whole chart scanned."""
    notes: list[tuple[str, str]] = []
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") == "DocumentReference":
            text = resolve_path(r, "content[0].attachment.data")
            if text:
                notes.append((f"DocumentReference/{r.get('id')}", text))
    cited_notes = [(ref, text) for ref, text in notes if ref in cited]
    for group in (cited_notes, notes):
        choice = _first_source(group)
        if choice is not None:
            return choice
    return RecipientChoice("internal_staff", "no outside source of the missing evidence is named")


def _first_source(notes: list[tuple[str, str]]) -> RecipientChoice | None:
    for ref, text in notes:
        if _OUTSIDE_LAB.search(text) and _PENDING.search(text):
            return RecipientChoice("outside_lab", "a result is pending at an outside lab", ref)
    for ref, text in notes:
        if _REFERRING.search(text):
            return RecipientChoice(
                "referring_provider", "records are with the referring provider", ref
            )
    return None
