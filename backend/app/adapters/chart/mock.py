"""`MockChart` and `MockEligibility` over `data/patients/build/*.json` (synthetic only)."""

import json
import re
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT
from app.patients.build import PLAN_IN_PROGRAM_URL, PLAN_TYPE_URL
from app.ports.chart import (
    ChartRepository,
    EligibilityResult,
    FhirBundle,
    PatientNotFound,
    UnsupportedCoverage,
)

DEFAULT_BUILD_DIR = REPO_ROOT / "data" / "patients" / "build"
_SAFE_ID = re.compile(r"^[A-Za-z0-9\-]+$")


class MockChart:
    def __init__(self, build_dir: Path = DEFAULT_BUILD_DIR) -> None:
        self._dir = build_dir

    def get(self, patient_id: str) -> FhirBundle:
        # The id becomes a file name, so it must not be able to point outside the folder.
        if not _SAFE_ID.fullmatch(patient_id or "") or patient_id.lower() == "index":
            raise PatientNotFound(patient_id)
        path = self._dir / f"{patient_id}.json"
        if not path.is_file():
            raise PatientNotFound(patient_id)
        bundle: FhirBundle = json.loads(path.read_text(encoding="utf-8"))
        return bundle


def _extension(resource: dict[str, Any], url: str) -> Any:
    for ext in resource.get("extension", []):
        if ext.get("url") == url:
            return ext.get("valueBoolean", ext.get("valueString"))
    return None


class MockEligibility:
    def __init__(self, chart: ChartRepository) -> None:
        self._chart = chart

    def check(self, patient_id: str) -> EligibilityResult:
        bundle = self._chart.get(patient_id)
        active = [
            e["resource"]
            for e in bundle.get("entry", [])
            if e["resource"].get("resourceType") == "Coverage"
            and e["resource"].get("status") == "active"
        ]
        if len(active) != 1:
            raise UnsupportedCoverage(f"{patient_id}: {len(active)} active Coverage resources")
        coverage = active[0]
        plan_type = _extension(coverage, PLAN_TYPE_URL)
        in_program = _extension(coverage, PLAN_IN_PROGRAM_URL)
        if plan_type is None or in_program is None:
            # never guess: a Medicare plan read as commercial would get the wrong PA rules
            raise UnsupportedCoverage(f"{patient_id}: Coverage lacks plan type or program flag")
        try:
            return EligibilityResult(
                payer=coverage["payor"][0]["display"],
                plan_id=coverage["class"][0]["value"],
                plan_type=str(plan_type),
                member_id=coverage.get("subscriberId", ""),
                plan_in_program=bool(in_program),
                coverage_id=coverage["id"],
            )
        except (KeyError, IndexError):
            raise UnsupportedCoverage(f"{patient_id}: Coverage is missing payer or plan") from None
