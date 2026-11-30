"""Create a fresh `priorauth_e2e` database for the Playwright smoke test (Task 14 AC7).

    uv run python ../scripts/e2e_setup.py        (from backend/; Docker Postgres must be up)

Drops and recreates `priorauth_e2e` in the project's own Postgres, then runs the same steps as a
normal setup against it: migrations, registry sync, policy ingest, seeded approvals. The dev
database (`priorauth`) is never touched. Run it before every smoke-test run: the drift test
retires the seeded approval, so a used database can't run it again.
"""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, make_url, text

BACKEND = Path(__file__).resolve().parents[1] / "backend"
# Same default as frontend/playwright.config.ts; E2E_DATABASE_URL overrides both.
E2E_URL = os.environ.get(
    "E2E_DATABASE_URL", "postgresql+psycopg://priorauth:priorauth@127.0.0.1:5432/priorauth_e2e"
)


def _recreate(url: str) -> None:
    parsed = make_url(url)
    # E2E_DATABASE_URL can point anywhere, so refuse any database not named priorauth_e2e.
    if parsed.database != "priorauth_e2e":
        raise SystemExit(f"refusing to recreate {parsed.database!r}")
    admin = create_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text('DROP DATABASE IF EXISTS "priorauth_e2e" WITH (FORCE)'))
        conn.execute(text('CREATE DATABASE "priorauth_e2e"'))
    admin.dispose()


def _run(*args: str) -> None:
    env = {**os.environ, "DATABASE_URL": E2E_URL}
    print("->", " ".join(args), flush=True)
    subprocess.run(args, cwd=BACKEND, env=env, check=True)  # noqa: S603 - fixed commands


def main() -> None:
    _recreate(E2E_URL)
    python = sys.executable
    _run(python, "-m", "alembic", "upgrade", "head")
    _run(python, "../scripts/sync_registry.py")
    _run(python, "../scripts/ingest_policies.py")
    _run(python, "../scripts/seed_demo.py")
    print(f"Ready: {make_url(E2E_URL).render_as_string(hide_password=True)}")


if __name__ == "__main__":
    main()
