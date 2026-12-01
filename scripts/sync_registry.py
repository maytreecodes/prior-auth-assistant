"""Load config/payers.yaml, data/sources.md and data/criteria/ into the registry (design §11).

Run from backend/:  uv run python ../scripts/sync_registry.py
Refuses tampered or unregistered documents and unreviewed criteria (unless the demo switch is on).
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.db.session import make_engine  # noqa: E402
from app.logging_setup import configure_logging  # noqa: E402
from app.registry.catalog import load_catalog  # noqa: E402
from app.registry.sources import load_sources  # noqa: E402
from app.registry.sync import sync_registry  # noqa: E402


def main() -> None:
    settings = load_settings()
    configure_logging(settings.log_file, console=False)
    report = sync_registry(
        make_engine(settings.database_url),
        catalog=load_catalog(),
        sources=load_sources(),
        policies_dir=REPO_ROOT / "data" / "policies",
        criteria_dir=REPO_ROOT / "data" / "criteria",
        pa_requirements_dir=REPO_ROOT / "data" / "pa-requirements",
        demo_allow_unreviewed_criteria=settings.demo_allow_unreviewed_criteria,
        hyphen_keep_prefixes=settings.ingest.hyphen_keep_prefixes,
    )
    print("documents:")
    for doc_id, status in report.documents.items():
        print(f"  {status:16} {doc_id}")
    print("criteria:")
    for policy_id, status in report.criteria.items() or [("(none yet)", "")]:
        print(f"  {status:24} {policy_id}")
    print("PA requirement lists:")
    for plan_id, status in report.pa_lists.items() or [("(none yet)", "")]:
        print(f"  {status:24} {plan_id}")


if __name__ == "__main__":
    main()
