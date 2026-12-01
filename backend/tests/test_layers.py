"""Task 34 AC2: SQL lives in `app/db/`. No module in `app/api/` or `app/workflow/` calls
SQLAlchemy's `text(...)`.

The scanner reads each module's syntax tree (nothing is imported or run) and reports every call
to `sqlalchemy.text`, however it was imported (`from sqlalchemy import text`, an alias, or
`sqlalchemy.text` / `sa.text`), as `path:line`. Its own fixture shows it catches one.
"""

import ast
from pathlib import Path

from app.config import REPO_ROOT

APP = REPO_ROOT / "backend" / "app"
LAYERS_WITHOUT_SQL = ("api", "workflow")


def sql_text_calls(path: Path) -> list[int]:
    """Line numbers of every call to SQLAlchemy's `text` in one module."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()  # local names bound to sqlalchemy.text
    modules: set[str] = set()  # local names bound to the sqlalchemy package
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in ("sqlalchemy", "sqlalchemy.sql"):
            names |= {a.asname or a.name for a in node.names if a.name == "text"}
        elif isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "sqlalchemy"}
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        direct = isinstance(func, ast.Name) and func.id in names
        qualified = (
            isinstance(func, ast.Attribute)
            and func.attr == "text"
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
        )
        if direct or qualified:
            lines.append(node.lineno)
    return sorted(lines)


def violations(root: Path, layers: tuple[str, ...] = LAYERS_WITHOUT_SQL) -> list[str]:
    """`path:line` for every `text(` call in the given packages under `root`."""
    found = []
    for layer in layers:
        for path in sorted((root / layer).rglob("*.py")):
            rel = path.relative_to(root.parent).as_posix()
            found += [f"{rel}:{line}" for line in sql_text_calls(path)]
    return found


def test_ac2_no_module_in_api_or_workflow_calls_sqlalchemy_text() -> None:
    found = violations(APP)
    assert found == [], "SQL belongs in app/db/; move these:\n" + "\n".join(found)


def test_ac2_the_layers_checked_exist_and_hold_modules() -> None:
    # A renamed folder must not make the check above pass by scanning nothing.
    for layer in LAYERS_WITHOUT_SQL:
        assert list((APP / layer).rglob("*.py")), layer


def test_edge_the_scanner_catches_a_text_call_added_back(tmp_path: Path) -> None:
    root = tmp_path / "app"
    (root / "api").mkdir(parents=True)
    (root / "workflow").mkdir()
    (root / "db").mkdir()
    (root / "api" / "clean.py").write_text(
        '"""No SQL here."""\n\ndef text(value: str) -> str:\n    return value\n\n\ntext("not sql")\n',
        encoding="utf-8",
    )
    (root / "workflow" / "sneaky.py").write_text(
        "from sqlalchemy import Engine, text\n"
        "\n"
        "\n"
        "def count(engine: Engine) -> int:\n"
        "    with engine.connect() as conn:\n"
        '        return conn.execute(text("SELECT 1")).scalar_one()\n',
        encoding="utf-8",
    )
    (root / "workflow" / "aliased.py").write_text(
        "import sqlalchemy as sa\n"
        "from sqlalchemy import text as sql\n"
        "\n"
        'A = sa.text("SELECT 2")\n'
        'B = sql("SELECT 3")\n',
        encoding="utf-8",
    )
    (root / "db" / "allowed.py").write_text(
        'from sqlalchemy import text\n\nQ = text("SELECT 4")\n', encoding="utf-8"
    )
    assert violations(root) == [
        "app/workflow/aliased.py:4",
        "app/workflow/aliased.py:5",
        "app/workflow/sneaky.py:6",
    ]


def test_edge_the_scanner_ignores_a_local_function_named_text(tmp_path: Path) -> None:
    module = tmp_path / "m.py"
    module.write_text('def text(v: str) -> str:\n    return v\n\n\ntext("x")\n', encoding="utf-8")
    assert sql_text_calls(module) == []
