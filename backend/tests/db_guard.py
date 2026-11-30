"""Safety check so test fixtures can only ever drop a database whose name ends in `_test`."""

from sqlalchemy.engine import make_url


def assert_test_database(url: str) -> None:
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        raise RuntimeError(f"refusing to use database {name!r} for tests: name must end in _test")
