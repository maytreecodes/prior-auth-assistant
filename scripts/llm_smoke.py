"""Live LLM smoke test: choose a model per provider (Task 2, design §10). Not run in CI.

Three tiny synthetic cases with known answers (met / missing evidence / not met). For each model
it measures JSON reliability, correct status, verbatim quotes and latency, prints a table and
writes `evals/results/llm-smoke-<timestamp>.json`. API keys are read from settings, never printed.

Run from backend/:
    uv run python ../scripts/llm_smoke.py --provider nim --models a,b --repeats 2
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from pydantic import BaseModel  # noqa: E402

from app.adapters.llm.chain import ProviderChain  # noqa: E402
from app.adapters.llm.factory import make_backend  # noqa: E402
from app.adapters.llm.rate_limiter import RateLimiter  # noqa: E402
from app.adapters.llm.structured import StructuredLlm  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.ports.llm import LlmSuccess  # noqa: E402
from app.prompts import load_prompt  # noqa: E402


class SmokeVerdict(BaseModel):
    status: Literal["met", "not_met", "missing_evidence", "unknown"]
    policy_quote: str
    chart_quote: str
    reasons: str


CASES = [
    {
        "name": "met",
        "expected": "met",
        "policy": "Pembrolizumab is used in combination with pemetrexed and either carboplatin "
        "or cisplatin for nonsquamous cell histology.",
        "chart": "Observation/hist-1 · Histology: adenocarcinoma, nonsquamous\n"
        "MedicationRequest/mr-1 · pembrolizumab 200 mg IV every 3 weeks\n"
        "MedicationRequest/mr-2 · pemetrexed 500 mg/m2 IV every 3 weeks\n"
        "MedicationRequest/mr-3 · carboplatin AUC 5 IV every 3 weeks",
    },
    {
        "name": "missing_evidence",
        "expected": "missing_evidence",
        "policy": "The tumor is microsatellite instability-high (MSI-H) or mismatch repair "
        "deficient (dMMR).",
        "chart": "Condition/c-1 · Metastatic adenocarcinoma of the colon\n"
        "DocumentReference/d-1 · MSI/MMR testing sent to outside lab on 11/20; result pending",
    },
    {
        "name": "not_met",
        "expected": "not_met",
        "policy": "There are no EGFR exon 19 deletions or exon 21 L858R mutations.",
        "chart": "Observation/egfr-1 · EGFR mutation analysis: exon 19 deletion detected\n"
        "Observation/alk-1 · ALK rearrangement: not detected",
    },
]


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _quotes_ok(v: SmokeVerdict, case: dict[str, str]) -> bool:
    policy_ok = bool(v.policy_quote) and _norm(v.policy_quote) in _norm(case["policy"])
    if v.status == "missing_evidence":
        chart_ok = v.chart_quote == "" or _norm(v.chart_quote) in _norm(case["chart"])
    else:
        chart_ok = bool(v.chart_quote) and _norm(v.chart_quote) in _norm(case["chart"])
    return policy_ok and chart_ok


def run_model(provider_name: str, model: str, repeats: int) -> dict[str, object]:
    settings = load_settings()
    provider = next(p for p in settings.llm.providers if p.name == provider_name)
    backend = make_backend(settings, provider, model)
    if backend is None:
        return {"provider": provider_name, "model": model, "error": "no API key configured"}
    llm = StructuredLlm(
        ProviderChain(
            [(backend, RateLimiter(provider.requests_per_minute))],
            backoff_seconds=settings.llm.backoff_seconds,
        )
    )
    prompt = load_prompt("llm_smoke", 1)
    rows = []
    for _ in range(repeats):
        for case in CASES:
            started = time.monotonic()
            result = llm.complete(
                prompt.render(policy_text=case["policy"], chart_text=case["chart"]), SmokeVerdict
            )
            seconds = round(time.monotonic() - started, 1)
            if isinstance(result, LlmSuccess):
                rows.append(
                    {
                        "case": case["name"],
                        "parsed": True,
                        "attempts": result.attempts,
                        "correct": result.value.status == case["expected"],
                        "quotes_verbatim": _quotes_ok(result.value, case),
                        "status": result.value.status,
                        "seconds": seconds,
                    }
                )
            else:
                rows.append(
                    {
                        "case": case["name"],
                        "parsed": False,
                        "failure": result.kind,
                        "reason": result.reason[:200],
                        "seconds": seconds,
                    }
                )
    n = len(rows)
    return {
        "provider": provider_name,
        "model": model,
        "calls": n,
        "parsed": sum(bool(r["parsed"]) for r in rows) / n,
        "first_try_json": sum(r.get("attempts") == 1 for r in rows) / n,
        "correct": sum(bool(r.get("correct")) for r in rows) / n,
        "quotes_verbatim": sum(bool(r.get("quotes_verbatim")) for r in rows) / n,
        "avg_seconds": round(sum(float(str(r["seconds"])) for r in rows) / n, 1),
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", required=True, choices=["nim", "openrouter", "ollama"])
    parser.add_argument("--models", help="comma-separated; default: the configured model")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()

    settings = load_settings()
    configured = next(p.model for p in settings.llm.providers if p.name == args.provider)
    models = args.models.split(",") if args.models else [configured]
    results = [run_model(args.provider, m, args.repeats) for m in models]

    print(f"{'model':55} parsed 1st-try correct verbatim  avg_s")
    for r in results:
        if "error" in r:
            print(f"{r['model']:55} {r['error']}")
            continue
        print(
            f"{r['model']:55} {r['parsed']:6.0%} {r['first_try_json']:7.0%} "
            f"{r['correct']:7.0%} {r['quotes_verbatim']:8.0%} {r['avg_seconds']:6}"
        )
    out_dir = REPO_ROOT / "evals" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = out_dir / f"llm-smoke-{args.provider}-{stamp}.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
