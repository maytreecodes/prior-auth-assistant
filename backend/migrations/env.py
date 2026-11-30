"""Alembic environment. The database URL comes from settings (env var DATABASE_URL), never alembic.ini."""

from alembic import context

from app.config import load_settings
from app.db import models  # noqa: F401  (registers tables on Base.metadata)
from app.db.base import Base
from app.db.session import make_engine

config = context.config
database_url = config.attributes.get("database_url") or load_settings().database_url

if context.is_offline_mode():
    # `alembic upgrade head --sql`: render the SQL without connecting to a database.
    context.configure(url=database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    connectable = make_engine(database_url)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()
