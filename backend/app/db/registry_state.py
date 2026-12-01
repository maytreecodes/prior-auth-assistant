"""What the last registry sync approved: the criteria files and PA lists the workflow may use."""

from sqlalchemy import Engine, text


def active_criteria_and_plans(engine: Engine) -> tuple[dict[str, str], set[str]]:
    """The active criteria sets' file hashes, and the plans whose PA list is active."""
    with engine.connect() as conn:
        hashes = {
            r.id: r.file_sha256
            for r in conn.execute(text("SELECT id, file_sha256 FROM criteria_sets WHERE active"))
        }
        plans = {
            r.plan_id
            for r in conn.execute(
                text("SELECT plan_id FROM pa_requirement_sets WHERE status = 'active'")
            )
        }
    return hashes, plans
