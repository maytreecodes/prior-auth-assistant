"""PA submission and notification ports (design §5).

Prototype: `MockCoverMyMeds` returns a reference number; decisions come from the clearly labelled
"Simulate insurer decision" control. `MockNotifier` only marks an outbox message sent. Production:
the CoverMyMeds handoff and status feed; secure messaging, fax or the EHR inbox.
"""

from typing import Any, Protocol


class PaSubmission(Protocol):
    def submit(self, packet: dict[str, Any]) -> str:
        """Hand the case packet to the submission system; returns its reference number."""
        ...


class Notifier(Protocol):
    def send(self, recipient: str, subject: str, body: str) -> str:
        """Deliver a reviewed message; returns a delivery reference. Never real email here."""
        ...
