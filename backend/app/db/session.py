from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from app.config import ConfigError


def make_engine(database_url: str) -> Engine:
    """Create the engine. A malformed URL raises ConfigError without echoing the URL,
    which contains the password."""
    try:
        return create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 3})
    except (ArgumentError, ValueError):
        raise ConfigError("DATABASE_URL is not a valid SQLAlchemy URL") from None


def check_db(engine: Engine) -> bool:
    """True if the database answers `SELECT 1`. Never raises."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return False
    return True
