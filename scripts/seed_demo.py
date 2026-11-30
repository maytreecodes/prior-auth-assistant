"""Load the seeded approvals (test data for the drift demo case 5 and golden G6).

Run from backend/ after the migrations:  uv run python ../scripts/seed_demo.py
Idempotent. The seeded cases are marked (actor "seed", source "seed") so they can't be mistaken
for real decisions.
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import load_settings  # noqa: E402
from app.db.seeds import load_seed_approvals  # noqa: E402
from app.db.session import make_engine  # noqa: E402


def main() -> None:
    seeded = load_seed_approvals(make_engine(load_settings().database_url))
    for scenario, case_id in seeded.items():
        print(f"  {scenario:24} {case_id}  APPROVED (seeded)")


if __name__ == "__main__":
    main()
