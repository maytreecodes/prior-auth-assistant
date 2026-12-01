"""Task 34 AC5: small helpers.

- one `Catalog.products_by_code()` (HCPCS → product name, in catalog order), used wherever code
  built that map itself;
- the eval imports the verification-note texts from where they're defined, never a copy;
- the action refusal reason codes are typed as a `Literal`, and every code used is in it.
"""

import ast
import inspect
import typing
from pathlib import Path

from app.config import REPO_ROOT
from app.registry.catalog import Catalog, Drug, Payer, Plan, Product, load_catalog

APP = REPO_ROOT / "backend" / "app"

# ---- Catalog.products_by_code() ------------------------------------------------------------


def test_ac5_products_by_code_maps_every_code_to_its_product_name_in_catalog_order() -> None:
    catalog = load_catalog()
    expected = [(p.hcpcs, p.name) for d in catalog.drugs for p in d.products]
    assert list(catalog.products_by_code().items()) == expected


def test_ac5_products_by_code_names_the_bevacizumab_products() -> None:
    products = load_catalog().products_by_code()
    assert products["J9035"] == "Avastin"
    assert products["Q5107"] == "Mvasi"
    assert list(products).index("J9035") < list(products).index("Q5107")  # catalog order


def test_edge_products_by_code_of_a_small_catalog() -> None:
    catalog = Catalog(
        payers=(
            Payer(
                id="p",
                name="P",
                plans=(Plan(id="p-1", plan_type="commercial", name="P1", supported=True),),
            ),
        ),
        drugs=(
            Drug(
                id="zeta",
                drug_class="c",
                role="target",
                products=(
                    Product(name="Zeta", hcpcs="J9999"),
                    Product(name="Zeta B", hcpcs="Q5999"),
                ),
            ),
            Drug(
                id="alpha",
                drug_class="c",
                role="backbone",
                products=(Product(name="alpha", hcpcs="J0001"),),
            ),
        ),
        documents=(),
    )
    assert list(catalog.products_by_code().items()) == [
        ("J9999", "Zeta"),
        ("Q5999", "Zeta B"),
        ("J0001", "alpha"),
    ]


def _comprehensions_over_products(path: Path) -> list[int]:
    """Lines where a comprehension iterates a catalog drug's `.products` itself."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in node.generators:
                if isinstance(gen.iter, ast.Attribute) and gen.iter.attr == "products":
                    lines.append(node.lineno)
    return lines


def test_ac5_only_the_registry_walks_catalog_products_to_build_a_code_map() -> None:
    """Today `api/simulation.py` and `workflow/drafts.py` each build HCPCS → product themselves."""
    found = [
        f"{path.relative_to(APP.parent).as_posix()}:{line}"
        for path in sorted(APP.rglob("*.py"))
        if "registry" not in path.relative_to(APP).parts
        for line in _comprehensions_over_products(path)
    ]
    assert found == [], "use Catalog.products_by_code():\n" + "\n".join(found)


# ---- the eval's verification-note texts come from where they're defined --------------------


def test_ac5_the_eval_uses_the_domain_note_constants_themselves() -> None:
    from app.domain.results import NO_RESULT_NOTE, PARSE_FAILURE_NOTE, UNREACHABLE_NOTE
    from evals.run import NOT_A_REJECTION

    for note in (NO_RESULT_NOTE, PARSE_FAILURE_NOTE, UNREACHABLE_NOTE):
        # Identity, not just equal text: the eval imports the constant instead of copying it.
        assert any(entry is note for entry in NOT_A_REJECTION), note


def test_ac5_the_eval_still_treats_the_moved_notes_as_not_a_rejection() -> None:
    from app.domain.results import NO_RESULT_NOTE, PARSE_FAILURE_NOTE, UNREACHABLE_NOTE
    from evals.run import NOT_A_REJECTION

    for note in (NO_RESULT_NOTE, PARSE_FAILURE_NOTE, UNREACHABLE_NOTE):
        assert note.startswith(NOT_A_REJECTION)
    # The per-document chunk note is built by the domain rule; its text still counts.
    from app.domain.citations import not_in_policy_chunks

    chunk_note = not_in_policy_chunks("c", "synthetic-doc", None).verification_note
    assert chunk_note.startswith(NOT_A_REJECTION)


# ---- the action refusal reason codes are a Literal -----------------------------------------


def _string_arg(call: ast.Call, position: int, keyword: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == keyword:
            return kw.value
    return call.args[position] if len(call.args) > position else None


def _reason_codes(path: Path, callee: str, position: int) -> list[tuple[int, object]]:
    """(line, reason) for each `callee(...)` call: a literal string, or the expression's source."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == callee
        ):
            arg = _string_arg(node, position, "reason_code")
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.append((node.lineno, arg.value))
            elif arg is not None:
                found.append((node.lineno, ast.unparse(arg)))
    return found


def test_ac5_action_reason_is_a_literal_type() -> None:
    from app.db.actions import ActionReason

    assert typing.get_origin(ActionReason) is typing.Literal
    assert all(isinstance(code, str) for code in typing.get_args(ActionReason))


def test_ac5_every_action_error_reason_code_is_in_the_literal() -> None:
    from app.db.actions import ActionReason

    allowed = set(typing.get_args(ActionReason))
    found = _reason_codes(APP / "db" / "actions.py", "ActionError", 2)
    assert len(found) >= 10  # the premise: the module refuses actions in many places
    literal = {code for _, code in found if code != "exc.reason_code"}
    assert literal <= allowed, sorted(literal - allowed)
    # The one non-literal reason passes a hand-off guard's own code through.
    assert {code for _, code in found} - literal <= {"exc.reason_code"}


def test_ac5_every_handoff_guard_reason_code_is_in_the_literal() -> None:
    """A guard's refusal reaches the log through `ActionError(409, ..., exc.reason_code)`, so the
    guard's codes, and its default, are action refusal reasons too."""
    from app.db.actions import ActionReason
    from app.domain.state_machine import HandoffBlocked

    allowed = set(typing.get_args(ActionReason))
    default = inspect.signature(HandoffBlocked.__init__).parameters["reason_code"].default
    assert default in allowed
    guards = _reason_codes(APP / "domain" / "state_machine.py", "HandoffBlocked", 1)
    assert guards, "the premise: the state machine raises HandoffBlocked with reason codes"
    assert all(isinstance(code, str) and code in allowed for _, code in guards), guards


def test_edge_the_literal_holds_no_code_that_is_never_used() -> None:
    from app.db.actions import ActionReason
    from app.domain.state_machine import HandoffBlocked

    used = {c for _, c in _reason_codes(APP / "db" / "actions.py", "ActionError", 2)}
    used |= {c for _, c in _reason_codes(APP / "domain" / "state_machine.py", "HandoffBlocked", 1)}
    used.add(inspect.signature(HandoffBlocked.__init__).parameters["reason_code"].default)
    assert set(typing.get_args(ActionReason)) <= used
