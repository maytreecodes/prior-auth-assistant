"""`MockCoverMyMeds` and `MockNotifier` (design §5). Nothing leaves the machine."""

import uuid
from typing import Any

from app.logging_setup import get_logger

log = get_logger()


class MockCoverMyMeds:
    """Accepts a packet and returns a reference. Decisions are simulated separately (FR-9)."""

    def submit(self, packet: dict[str, Any]) -> str:
        reference = f"CMM-{uuid.uuid4().hex[:10].upper()}"
        log.info("mock_covermymeds_submitted", case_id=packet.get("case_id"), reference=reference)
        return reference


class MockNotifier:
    """Stands in for secure messaging / fax / EHR inbox. The outbox row is the only record."""

    def send(self, recipient: str, subject: str, body: str) -> str:
        reference = f"MSG-{uuid.uuid4().hex[:10].upper()}"
        log.info("mock_notifier_sent", recipient=recipient, reference=reference)
        return reference
