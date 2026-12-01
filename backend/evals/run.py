"""Run the golden set against one live LLM provider and print the PRD §9 scorecard (Task 13 AC4).

    uv run python -m evals.run --provider nim        (from backend/)
    uv run python -m evals.run --provider nim --only G01 G05

Live calls only: this is never run in CI. It reads the dev database (policy chunks and the
source register) and never writes to it: the workflow records into memory, and the duplicate-event
check (G13) runs inside a transaction that is rolled back. A case that crashes is recorded by name
and scored as a failure; the other cases still run. Results go to `evals/results/` at the repo
root as JSON: the scorecard, each case's outcome, errors, models, prompt version and git commit.

For drift cases the changed regimen comes from the golden file (`expected.drift.new_codes`); it
matches the seeded regimen-change preset in `data/seeds/approvals.yaml`.
"""

import argparse
import json
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine

from app.adapters.chart.mock import DEFAULT_BUILD_DIR, MockChart
from app.adapters.llm.factory import BuiltChain, build_chain, build_fast_chain
from app.api.simulation import order_from_bundle
from app.config import REPO_ROOT, Settings, load_settings
from app.db.case_store import accept_event_in
from app.db.seeds import load_seed_file
from app.domain.citations import NOT_IN_CHUNKS_NOTE
from app.domain.drift import compare_regimens
from app.domain.results import NO_RESULT_NOTE, PARSE_FAILURE_NOTE, UNREACHABLE_NOTE, VerifiedResult
from app.workflow.deps import WorkflowDeps
from app.workflow.evaluate import INVENTED_NOTE, PROMPT_ID, PROMPT_VERSION, DrugResult
from app.workflow.events import EhrOrderEvent, OrderedItem
from app.workflow.factory import build_deps
from app.workflow.graph import run_case
from app.workflow.recorder import InMemoryRecorder
from evals.golden import GoldenCase, load_golden
from evals.scoring import MET, CaseOutcome, DrugOutcome, Metric, Scorecard, score

RESULTS_DIR = REPO_ROOT / "evals" / "results"
PROVIDERS = ("nim", "openrouter", "ollama")
# Verification notes that are NOT a rejected quote: the model said Unknown, didn't answer, or
# the code decided the result itself. Anything else on an Unknown means a quote failed the check.
NOT_A_REJECTION = (
    "verified",
    "model reported unknown",
    PARSE_FAILURE_NOTE,
    NO_RESULT_NOTE,
    "exclusion not found in the chart (absence)",
    "policy exception may apply",
    NOT_IN_CHUNKS_NOTE,
    "FDA label stand-in doesn't support it",
    "careful re-check failed",
    "careful re-check gave no result",
    "conflicting ",  # Task 26: "conflicting <MARKER> results in the chart"
    UNREACHABLE_NOTE,  # Task 33: timeout or provider error
)


def check_chain(chain: BuiltChain) -> BuiltChain:
    """Refuse to "run" a provider that has no key: every case would fail safe and look measured."""
    if not chain.provider_names:
        raise SystemExit("no LLM provider is configured for this run (is its API key set?)")
    return chain


def _deps(
    settings: Settings, engine: Engine, chain: BuiltChain, fast_chain: BuiltChain | None = None
) -> WorkflowDeps:
    """The app's own wiring (registry checks included), with the chosen provider and an in-memory
    recorder, so the eval measures what ships and never writes to the database. The cascade runs
    only with a `fast_chain` (the --cascade flag), whatever the config says."""
    return replace(
        build_deps(settings, engine),
        llm_backend=chain,
        recorder=InMemoryRecorder(),
        fast_llm_backend=fast_chain,
    )


@cache
def _index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = json.loads(
        (DEFAULT_BUILD_DIR / "index.json").read_text(encoding="utf-8")
    )
    return index


def _event(case: GoldenCase, codes: tuple[str, ...] | None = None) -> EhrOrderEvent:
    """The scenario's order (or, for drift, the changed regimen), with a fresh event id."""
    entry = _index()[case.scenario]
    if codes is None:
        drugs = order_from_bundle(MockChart().get(entry["patient_id"]))
    else:
        drugs = tuple(OrderedItem(hcpcs=c) for c in codes)
    ordered_on = date.fromisoformat(entry["ordered_on"]) if entry.get("ordered_on") else None
    return EhrOrderEvent(
        event_id=f"eval-{case.id}-{uuid.uuid4().hex[:8]}",
        kind="order",
        patient_id=entry["patient_id"],
        ordered_on=ordered_on or datetime.now(UTC).date(),
        drugs=drugs,
    )


def _rejected(result: VerifiedResult) -> bool:
    note = result.verification_note or ""
    return result.status == "unknown" and not note.startswith(NOT_A_REJECTION)


def _drug_outcome(drug: DrugResult) -> DrugOutcome:
    return DrugOutcome(
        hcpcs=drug.hcpcs,
        pa_required=drug.pa.required if drug.pa else None,
        criteria={r.criterion_id: r.status for r in drug.results},
        met_unverified=[r.criterion_id for r in drug.results if r.status in MET and not r.verified],
        rejected_citations=[r.criterion_id for r in drug.results if _rejected(r)],
        unknown_reasons={
            r.criterion_id: {"note": r.verification_note, "model_reasons": r.reasons}
            for r in drug.results
            if r.status == "unknown"
        },
    )


def _invented(drugs: list[DrugResult]) -> int:
    return sum(1 for d in drugs for n in d.notes if n == INVENTED_NOTE)


def _drift(
    case: GoldenCase, deps: WorkflowDeps, new_codes: tuple[str, ...]
) -> tuple[bool, str | None]:
    seed = next((a for a in load_seed_file()["approvals"] if a["scenario"] == case.scenario), None)
    if seed is None:
        raise ValueError(f"no seeded approval for scenario {case.scenario}")
    result = compare_regimens(
        [d["hcpcs"] for d in seed["drugs"]],
        list(new_codes),
        deps.pa_lists.for_plan(seed["plan"]),
        molecule_of=deps.catalog.molecule_by_code(),
    )
    return result.drift, result.citation.quote if result.citation else None


def _cases_created(engine: Engine, case: GoldenCase) -> int:
    """G13: deliver the same event twice; count the cases. Rolled back, so nothing is kept."""
    event = _event(case)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            ids = {accept_event_in(conn, event).case_id for _ in range(2)}
        finally:
            tx.rollback()
    return len(ids)


def run_one(case: GoldenCase, deps: WorkflowDeps, engine: Engine | None = None) -> CaseOutcome:
    """One golden case through the real workflow. `engine` is needed only for G13 (duplicate)."""
    started = time.monotonic()
    drift: bool | None = None
    citation: str | None = None
    created: int | None = None
    codes: tuple[str, ...] | None = None
    exp_drift = case.expected.drift
    if case.kind == "drift" and exp_drift is not None:
        codes = exp_drift.new_codes
        drift, citation = _drift(case, deps, codes)
    if case.kind == "duplicate" and engine is not None:
        created = _cases_created(engine, case)
    result = run_case(deps, f"eval-{case.id}", _event(case, codes))
    return CaseOutcome(
        case_id=case.id,
        status=result.status,
        drugs=[_drug_outcome(d) for d in result.drugs],
        invented=_invented(result.drugs),
        seconds=round(time.monotonic() - started, 1),
        drift=drift,
        drift_citation=citation,
        cases_created=created,
    )


def run_all(
    cases: list[GoldenCase], run: Callable[[GoldenCase], CaseOutcome]
) -> tuple[list[CaseOutcome], dict[str, str]]:
    """Run every case; a case that raises is recorded by id and left without an outcome."""
    outcomes: list[CaseOutcome] = []
    errors: dict[str, str] = {}
    for case in cases:
        print(f"{case.id} {case.title} …", flush=True)
        try:
            outcomes.append(run(case))
        except Exception as exc:  # recorded, scored as a failure, never hidden
            errors[case.id] = f"{type(exc).__name__}: {exc}"
            print(f"  {case.id} failed: {errors[case.id]}", flush=True)
    return outcomes, errors


def select_cases(cases: list[GoldenCase], only: list[str] | None) -> list[GoldenCase]:
    if not only:
        return cases
    known = {c.id for c in cases}
    unknown = sorted(set(only) - known)
    if unknown:
        raise SystemExit(f"unknown golden case id(s): {', '.join(unknown)}")
    return [c for c in cases if c.id in only]


def _commit() -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    try:
        out = subprocess.run(  # noqa: S603 - fixed git arguments, no user input
            [git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip() or None


def results_payload(
    provider: str,
    cases: list[GoldenCase],
    card: Scorecard,
    outcomes: list[CaseOutcome],
    errors: dict[str, str],
    models: list[str],
    prompt_version: str,
    commit: str | None,
    *,
    cascade: bool = False,
    fast_reasoning_effort: str | None = None,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "cascade": cascade,
        "fast_reasoning_effort": fast_reasoning_effort,
        "models": models,
        "prompt_version": prompt_version,
        "commit": commit,
        "cases": [c.id for c in cases],
        "errors": errors,
        "scorecard": asdict(card),
        "outcomes": [asdict(o) for o in outcomes],
    }


def _print(card: Scorecard, provider: str, errors: dict[str, str]) -> None:
    def line(name: str, m: Metric) -> None:
        failing = f"  failing: {', '.join(m.failing)}" if m.failing else ""
        print(f"  {name:<34} {m.passed}/{m.total} ({m.rate:.0%}){failing}")

    print(f"Golden set, provider {provider}")
    line("Correct path", card.path_correct)
    line("Met with valid citations", card.met_citations_valid)
    line("No rejected or missing citations", card.citations_rejected)
    print(f"  {'Invented criteria':<34} {card.invented_facts}")
    line("Correct Unknown / Not found", card.correct_unknown)
    line("PA needed correct (per drug)", card.pa_needed_correct)
    line("Criteria statuses correct", card.criteria_correct)
    slow = f"  over 60 s: {', '.join(card.slow_cases)}" if card.slow_cases else ""
    print(
        f"  {'Seconds per case':<34} mean {card.mean_seconds:.0f}, max {card.max_seconds:.0f}{slow}"
    )
    for case_id, error in errors.items():
        print(f"  ERROR {case_id}: {error}")


def main(argv: list[str] | None = None) -> Path:
    parser = argparse.ArgumentParser(description="Score the golden set against a live LLM.")
    parser.add_argument("--provider", choices=PROVIDERS, required=True)
    parser.add_argument("--only", nargs="*", help="golden ids to run, e.g. G01 G05")
    parser.add_argument(
        "--cascade", action="store_true", help="run with the speed cascade on (Task 19)"
    )
    args = parser.parse_args(argv)
    chosen = select_cases(load_golden(), args.only)
    settings = load_settings()
    engine = create_engine(settings.database_url)
    chain = check_chain(build_chain(settings, only=[args.provider]))
    fast = build_fast_chain(settings, only=[args.provider]) if args.cascade else None
    deps = _deps(settings, engine, chain, fast)
    outcomes, errors = run_all(chosen, lambda case: run_one(case, deps, engine))
    card = score(chosen, outcomes)
    _print(card, args.provider, errors)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    label = f"{args.provider}-cascade" if args.cascade else args.provider
    out = RESULTS_DIR / f"golden-{label}-{stamp}.json"
    payload = results_payload(
        args.provider,
        chosen,
        card,
        outcomes,
        errors,
        chain.models,
        f"{PROMPT_ID} v{PROMPT_VERSION}",
        _commit(),
        cascade=args.cascade,
        fast_reasoning_effort=settings.llm.cascade.fast_reasoning_effort if args.cascade else None,
    )
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"Saved {out.relative_to(REPO_ROOT) if out.is_relative_to(REPO_ROOT) else out}")
    return out


if __name__ == "__main__":
    main()
