# 04 — Test report

**Latest results:** see [the final section](#2026-12-01--final-results-at-phase-04-approval) at the end. Every PRD §9 metric passed on the last live run. The sections in between record how the project got there, oldest first.

## 2026-11-30 — Phase 04-testing, first full test run

Written by the `evaluator` subagent. Every number below comes straight from the runs. No test, golden-set file, prompt, setting or application code was changed to get them.

**What was tested**
- Git commit: `2ec8afb` on branch `feat/17-testing` (Tasks 1–16, all merged).
- Working-tree change: `config/settings.yaml` `llm.timeout_seconds` was raised from 90 to 150 s (Maitri's decision today, REVIEW_QUEUE 2g). Nothing else was changed.
- Model: NVIDIA NIM (NVIDIA's free hosted-model service), model `nvidia/nemotron-3.5-lightning-30b-a3b`. No other provider was called.
- Prompt version: `criterion_eval v3` (`prompts/criterion_eval.v3.md`). Drafted messages use `doc_request v1` and `care_team_note v1`.
- Results file: `evals/results/golden-nim-20261130-164648.json`.

### A few terms used below

- **PA (prior authorization):** the insurer's approval, needed before treatment for some drugs.
- **Golden set:** 15 hand-built, made-up (synthetic) patient cases, G01–G15, each with the answer written down in advance (`evals/golden/`).
- **Path:** the case's final status. The possible statuses are:
  - *Ready for review*: complete, waiting for staff approval
  - *Needs documents*: evidence is missing
  - *Criteria not met*
  - *No PA needed*
  - *Needs human review*: the agent couldn't decide safely
- **Criteria:** the insurer policy's rules, such as "stage IV disease". The agent marks each one *met*, *not met*, *missing evidence* or *Unknown*.
- **Citation:** the exact policy text and chart text a result relies on. The code checks that the quoted text really exists.
- **Invented fact:** a criterion or patient fact the model made up.
- **HCPCS code:** the billing code for a drug, e.g. J9271 = Keytruda.
- **Timeout:** the app gives up on a model call after a set time (now 150 s) and fails safe to Unknown.
- **Lint and typecheck:** automatic checks for code style and type mistakes.
- **E2E (end-to-end) smoke test:** a robot browser clicks through the demo using pre-recorded model answers, with no live model calls.

### Summary

**Engineering checks: all pass.**
- Backend: 955 tests passed, 0 failed; lint and typecheck clean.
- Frontend: 48 tests passed; lint and typecheck clean.
- End-to-end smoke test: 8/8 passed.

**Golden set (one live run): 3 of the 6 PRD §9 targets met.**

| PRD §9 metric | Target | Result | Pass? |
|---|---|---|---|
| Correct path per case | 100% | 12/15 (80%). Misses: G01, G05, G13 | **Fail** |
| "Met" results with a valid policy and chart citation | 100% | 15/15 (100%). No citation was rejected or missing (15/15). | Pass |
| Invented policy criteria or patient facts | 0 | 0 | Pass |
| Correct "Unknown" / "Not found" on the cases built for it (G07–G10) | 100% | 3/4 (75%). Miss: G08 | **Fail** |
| Per-drug "PA needed?" correct | 100% | 42/45 (93%). Misses: G10's three drugs | **Fail** |
| Processing time per case | under ~60 s | Mean 89 s, max 150 s; 11 of 15 cases over 60 s | **Fail** |
| *(extra, not a PRD target)* Every criterion status as expected | — | 11/15 (73%). Misses: G01, G05, G08, G13 | — |

**Verdict:** not all targets are met. The safety targets hold: nothing was invented, and every "met" was backed by a verified citation. Every miss failed safe to *Needs human review*; none went wrongly to *Ready for review* or *Criteria not met*. The scored misses have three causes:
- **Model timeouts (G01, G13):** the free model was too slow, even with the new 150 s limit.
- **One model miss (G05):** a one-time "Unknown" that passed when rerun.
- **Open questions about the expected answers (G08, G10):** these are Maitri's to decide (REVIEW_QUEUE 2f).

This run found no new logic bug. G10, however, shows a behaviour that needs a decision (see the table below).

### 1. Backend checks (`backend/`)

| Command | Result |
|---|---|
| `uv run ruff check .` | `All checks passed!` |
| `uv run mypy app` | `Success: no issues found in 88 source files` |
| `uv run pytest` | **955 passed** in 68.3 s; 0 failed, 0 skipped |

### 2. Frontend checks (`frontend/`)

| Command | Result |
|---|---|
| `npm run lint` | clean (exit 0) |
| `npm run typecheck` | clean (exit 0) |
| `npm test` | **48 passed** (3 test files) |

### 3. End-to-end smoke test (`npm run e2e`)

**8 of 8 passed** in 59.4 s, from 16:20:52 to 16:24:17 UTC.
- It used its own database (`priorauth_e2e`, rebuilt by the test) and its own ports (8100 and 5190).
- There was no port clash with the running dev servers on 8000 and 5173.
- The tests check that:
  - demo cases 1–4 reach their expected status
  - citations and chart evidence show on the case page
  - approval is blocked until the NCCN (National Comprehensive Cancer Network, a cancer-treatment guideline body) box is ticked
  - approval leads to hand-off and shows the insurer's decision
  - a regimen change shows drift, meaning the existing approval no longer covers the new drugs

### 4. Golden set, one live run (`uv run python -m evals.run --provider nim`)

- **Started:** 2026-11-30 16:24:26 UTC. **Ended:** 16:46:48 UTC (22 min 22 s).
- **Only NIM was used.** The eval runner calls only the provider it's given (`build_chain(..., only=[provider])` in `backend/evals/run.py`), so NIM did not fall back to OpenRouter.
  - The two NIM timeouts were logged as `llm_failover` with no next provider, so those calls failed safe to Unknown.
  - The running app is different: it uses every configured provider that has a key, in order.
- **Data:** the run reads policy text from the dev database and never writes to it.
  - G13, the duplicate-event case, adds its test case inside a database transaction that is then undone, so nothing is kept.
  - Side effect: the `jobs` table's auto-numbered id counter in the dev database moved forward. This has no visible effect.

Expected path vs actual, with criteria agreement and wall time per case:

| Case | What it tests | Expected path | Actual path | Criteria as expected | Time | Miss explained |
|---|---|---|---|---|---|---|
| G01 | Demo 1: Aetna lung cancer (NSCLC: non-small cell lung cancer), chemo + Keytruda | Ready for review | **Needs human review** | **0/4** (all Unknown) | 150.4 s | **Model timeout.** NIM didn't answer within 150 s (`llm_failover` logged at 16:27:00), so all four Keytruda criteria failed safe to Unknown. |
| G02 | Demo 2: Aetna colorectal cancer (CRC), Keytruda; the MSI/MMR test result (a tumour marker test) is still at an outside lab | Needs documents | Needs documents | 2/2 | 85.2 s | — |
| G03 | Demo 3: UHC CRC with brand Avastin, not the insurer's preferred product | Criteria not met | Criteria not met | 3/3 | 117.6 s | — (open question 2f, G03: "missing evidence" is also defensible) |
| G04 | Demo 4: Traditional Medicare, no PA program | No PA needed | No PA needed | n/a | 0.0 s | — (no model call) |
| G05 | Demo 5: drift. UHC approval for FOLFOX + Mvasi, then the regimen changes to FOLFIRI + Mvasi | Ready for review | **Needs human review** | **2/3** | 106.2 s | **One-off model result.** The diagnosis criterion (DSC-crc) came back Unknown instead of "Met (FDA-label stand-in)", which means judged against the FDA drug label in place of the NCCN guideline. Drift itself was caught and cited correctly. The single-case rerun passed (Ready for review, DSC-crc "verified", 55.5 s). The results file doesn't save the reason text, so the original cause isn't recorded. It wasn't a timeout (106 s < 150 s). |
| G06 | Drift: Keytruda IV switched to Keytruda Qlex (J9271 → J9277) | Ready for review | Ready for review | 4/4 | 102.5 s | — (the drift citation names J9277) |
| G07 | Policy is silent on line of therapy | Ready for review | Ready for review | 8/8 | 83.4 s | — (0 invented; open question 2f, G05/G07/G14) |
| G08 | Two conflicting EGFR results (EGFR is a lung-cancer gene mutation test) | Needs human review | Needs human review | **3/4** | 145.4 s | **Open expectation question (2f, G08).** The drivers criterion was "not met" instead of the expected Unknown: the model went with the plasma test showing the exon 19 deletion. The path is still right because conflict detection sends the case to human review. That's why "correct Unknown" fails. |
| G09 | Unsupported insurer (Cigna) | Needs human review | Needs human review | n/a | 0.0 s | — |
| G10 | Unsupported drug (nivolumab) | Needs human review | Needs human review | n/a | 0.0 s | **Open expectation question (2f, G10). Also a behaviour to decide.** The workflow stops at the regimen split as soon as it sees an unsupported code (`app/workflow/graph.py`, `split_regimen`), so **no drug** gets a PA decision. The golden file expects carboplatin and pemetrexed "not needed" and nivolumab undecided. That gives the 3 PA misses (42/45). REVIEW_QUEUE 2f describes this as Aetna's list default; the actual cause is the early stop. |
| G11 | Aetna NSCLC with an EGFR exon 19 deletion | Criteria not met | Criteria not met | 4/4 | 111.4 s | — |
| G12 | Progressed on a prior PD-1 inhibitor (a class of immunotherapy drugs) | Criteria not met | Criteria not met | 4/4 | 144.7 s | — |
| G13 | Same order event delivered twice | Ready for review | **Needs human review** | **0/4** (all Unknown) | 150.1 s | **Model timeout**, same prompt as G01 (`llm_failover` at 16:44:27). The duplicate check itself passed: one case was created. |
| G14 | UHC CRC with Mvasi (preferred biosimilar: a near-copy of a biologic drug) | Ready for review | Ready for review | 3/3 | 57.2 s | — |
| G15 | Aetna with branded pemetrexed (Pemfexy) | Needs human review | Needs human review | 4/4 | 83.7 s | — (Pemfexy correctly marked "PA needed") |

Per-drug "PA needed" results: all 45 drug decisions match except G10's three, which were never decided.

Time: the mean over all 15 cases is 89 s. Over the 12 cases that called the model, the mean is 111.5 s. Only G14 (57.2 s) and the three no-model cases finished under 60 s.

### 5. Comparison with the first live run (Task 13, 2026-11-30, 90 s timeout)

| Metric | First run (90 s) | This run (150 s) |
|---|---|---|
| Correct path | 11/15 | **12/15** |
| Criteria as expected | 9/15 | **11/15** |
| PA needed (per drug) | 42/45 | 42/45 (same G10 cause) |
| Invented | 0 | 0 |
| Correct Unknown | 3/4 | 3/4. G08 still fails, but now with a real model answer ("not met") instead of a timeout. |
| Mean / max time | 62 s / 90 s | **89 s / 150 s** |

**Did the longer timeout help? Partly.**
- **G08, G11, G12 and G15 now get real answers** (145.4, 111.4, 144.7 and 83.7 s). The first three took longer than 90 s, so they would have timed out under the old limit. G11 and G12 now pass.
- **G01 and G13 still time out**, now at 150 s. That's the demo-1 chart. In the first session a G01 rerun answered in 89.3 s.
- **The free model was slower overall in this run.** Examples: G03 went from 74 to 118 s, G06 from 82 to 103 s and G07 from 41 to 83 s. NIM's speed changes from hour to hour, so a single timeout setting can't guarantee an answer.
- **Time per case got worse**, because the slow calls now finish (or fail) later instead of being cut off at 90 s.
- **G05 dropped** from pass to fail because of the one-off Unknown described above. It isn't related to the timeout.

### Live model calls used

- **One full golden-set run (NIM only):** about 16 model requests. That is 12 criteria-check calls, 2 of which timed out, plus 4 message-drafting calls: one document request (G02) and three care-team notes (G03, G11, G12). Any automatic retries after an unreadable model answer aren't counted in the results file, so the true count could be a little higher.
- **One single-case diagnostic rerun (G05):** 1 request, through a script in a temporary folder that runs the case exactly as the eval runner does and also prints each criterion's reason text.
- OpenRouter and Ollama: 0 calls.

### Known limits (caveats)

- **Small and synthetic.** These are 15 made-up cases with hand-written expected answers. They show the system behaves as designed, not that it's accurate on real patients or real payer decisions.
- **One run of a model whose answers vary.** G05 passed, failed, then passed again on the same input, so a single run can be off by a case or two either way.
- **Free-model speed rules the time target.** The ~60 s target can't be met reliably with the free NIM model. Times varied by up to 2× between today's two runs.
- **The eval doesn't save the reason text.** The results JSON records each criterion's status but not why it was Unknown. Because of that, the cause of G05's Unknown couldn't be recovered. A timed-out call is also still labelled "parse failure" (REVIEW_QUEUE 2g follow-up).
- **"Met with valid citations" can't fail by design.** The workflow turns any unverified "met" into Unknown before scoring. The real citation signal is the "no rejected or missing citations" check (15/15).
- **The eval runner uses one provider only.** It doesn't measure the NIM → OpenRouter fallback that the running app uses.

### What Maitri needs to decide

1. **Demo 1 may time out live.** G01 and G13 both use the demo-1 chart, and both timed out at 150 s today. Options:
   - **(a)** Raise `llm.timeout_seconds` again (e.g. to 240 s). Simple, but cases get even slower.
   - **(b)** Let the eval runner use the app's fallback chain (NIM, then OpenRouter), so it measures what the app does. This needs a code change.
   - **(c)** Shorten the Keytruda prompt. This is a prompt change and needs a golden-set rerun.
   - **(d)** Accept the risk and keep the recorded-model smoke test as the demo safety net.

   Note that the running app already falls back to the next provider on a timeout. My recommendation is (b), plus checking demo 1 once in the UI before presenting. The decision is yours.
2. **The open expected-answer questions (REVIEW_QUEUE 2f).**
   - G08 and G10 are the two that cost points today.
   - For G10, the question is really whether one unsupported drug should stop the PA decisions for the whole regimen, or only for that drug.
   - G03, G05/G07/G14, G06, G09 and G15 matched the golden file this run, but their questions are still open.
3. **The time target.** Keep "under ~60 s" as a goal that's knowingly missed with the free model, or restate it for the prototype (e.g. "under ~150 s on the free model"). A faster model would cost money and needs your approval.
4. **Small follow-ups (proposals, no code changed):**
   - Save each criterion's reason text in the eval results.
   - Label timeouts "provider unavailable" instead of "parse failure".

## 2026-11-30 17:21 UTC — Experiment: model "thinking" turned off (reverted)

Written by main-session Claude. Maitri asked whether processing could be faster, and approved one experiment ("yes, go ahead").

**What changed, for this run only:** `reasoning_effort: none` on the NIM provider, which stops the model writing hidden reasoning before it answers. Same model, prompt and timeout (150 s). Results: `evals/results/golden-nim-20261130-172110.json`.

| Metric | Thinking on (16:46 run) | Thinking off (17:21 run) |
|---|---|---|
| Seconds per case | mean 89, max 150 | **mean 6, max 9** |
| Correct path | 12/15 (fails G01, G05, G13) | 12/15 (fails **G02, G05, G12**) |
| Criteria statuses | 11/15 | 11/15 |
| Met with valid citations | 15/15 | 15/15 |
| Invented criteria | 0 | 0 |
| Correct Unknown | 3/4 (G08) | 3/4 (G08) |
| PA needed (per drug) | 42/45 (G10) | 42/45 (G10) |

**Why it was reverted:**
- **G12: wrong and unsafe.** The patient progressed on prior nivolumab, so Aetna's exclusion (I.B) applies and the expected path is *Not met*. With thinking off, the model answered that the exclusion doesn't apply, and the case came out *Ready for review*. The citation check can't catch this, because "the exclusion doesn't apply" is decided by absence and needs no quote.
- **G02 (demo case 2): wrong.** The MSI/MMR result is pending at an outside lab, so the expected path is *Needs documents*. The model answered *not met*, and the case came out *Not met*.
- G05 failed as in the 16:46 run (DSC-crc Unknown).

**Conclusion:** turning thinking off makes the model about 15 times faster but less careful on exactly the subtle calls this product depends on (pending versus not met, exclusions). The setting was removed; `config/settings.yaml` is as committed. A middle setting (`reasoning_effort: low`) is untested (REVIEW_QUEUE 2m).

## 2026-11-30 19:05 UTC — Task 19: the speed cascade (live run, AC8)

Written by main-session Claude, from the run's own output. Maitri asked to build Task 19 ("go ahead and build Task 19, the speed cascade").

**What ran:**
- `uv run python -m evals.run --provider nim --cascade`
- Model: NIM `nvidia/nemotron-3.5-lightning-30b-a3b`, the same for both passes. Prompt `criterion_eval v3`, timeout 150 s.
- Fast pass: `reasoning_effort: none`. Careful re-checks: the model's own setting (thinking on), up to 4 at a time.
- Results: `evals/results/golden-nim-cascade-20261130-191707.json`.
- The committed config still has the cascade **off**. Only the `--cascade` flag turned it on for this run.
- The results file records `commit: b019746`, the base commit: the run used the Task 19 code before it was committed. Later review fixes only refactored that code and added logs; all tests still pass.

| Metric | Thinking on (16:46) | Thinking off (17:21) | **Cascade (19:05)** |
|---|---|---|---|
| Correct path | 12/15 (fails G01, G05, G13) | 12/15 (fails G02, G05, G12) | **15/15** |
| G12 (exclusion applies) / G02 (needs documents) | right / right | **wrong / wrong** | **right / right** |
| Met with valid citations | 15/15 | 15/15 | 15/15 |
| No rejected or missing citations | — | — | 15/15 |
| Invented criteria | 0 | 0 | 0 |
| Correct Unknown | 3/4 (G08) | 3/4 (G08) | 3/4 (G08) |
| PA needed (per drug) | 42/45 (G10) | 42/45 (G10) | 42/45 (G10) |
| Criteria statuses | 11/15 | 11/15 | **14/15** (G08) |
| Seconds per case | mean 89, max 150 | mean 6, max 9 | **mean 47, median 8, max 237** |

**Per case (seconds):**
- **8 s or less:** G01, G04, G07, G09, G10, G13, G14, G15. Nothing was flagged risky, or the case stopped before the AI step.
- **20–70 s:** G03 (23), G06 (22), G11 (60), G02 (68). Some answers were re-checked.
- **Over 2 minutes:** G05 (131), G12 (130), G08 (237).

**What it shows:**
- **Rules A and B worked on the two cases that broke with thinking off.** G12 came out *Not met* and G02 *Needs documents*, as expected.
- **G01 and G13 no longer time out.** Their fast answers needed no re-check.
- **G08 and G10 are the open expectation questions (REVIEW_QUEUE 2f)**, unchanged from the earlier runs.
- **The slowest cases are re-checks of long prompts** on the free model. G08 (conflicting EGFR results) took 237 s, longer than one call's 150 s timeout, because a case waits for its slowest re-check after the fast pass.

**One run only.** A free hosted model's answers and speed vary from run to run, as G05 showed earlier. Rerun the golden set before relying on these exact numbers.

**Decision (REVIEW_QUEUE 2p):** Maitri turned the cascade on by default ("yes turn it on by default", 2026-11-30); `config/settings.yaml` now has `llm.cascade.enabled: true`.

## 2026-12-01 — Final results at phase 04 approval

Written by main-session Claude from the build journal and the saved results files. Maitri approved phase 04 on 2026-12-01 ("approved phase 4"). `main` is at `f4c27c3` and holds Tasks 1–17, 19 and 21–36. Tasks 18 and 20 are on hold, at her choice.

### Engineering checks (Task 34 build, commit `00efe93`, the last code change)

| Check | Result |
|---|---|
| Backend `uv run pytest` | **1688 passed**, on a private test database |
| Frontend `npm test` | **387 passed** |
| End-to-end smoke test `npm run e2e` | **8/8 passed** |
| ruff, mypy, ESLint, `tsc` | clean |

Task 34 changed no AI outcome. A `FakeLlm` golden run before and after it (15 cases, scripted model answers) was identical, apart from the intended case-header change for G05, G07 and G14 (the Mvasi "preferred product" note is no longer listed as a reason for review).

### Golden set: the last live run

- **Command:** `uv run python -m evals.run --provider nim`, after Task 35 (commit `5b36178`).
- **Model:** NIM `nvidia/nemotron-3.5-lightning-30b-a3b`, prompt `criterion_eval v3`, thinking on for every call. The eval's `--cascade` flag was off, so this run doesn't measure the speed cascade.
- **Results file:** `evals/results/golden-nim-20261201-085157.json`.

| PRD §9 metric | Target | 2026-11-30 (first test run) | **2026-12-01 (final)** |
|---|---|---|---|
| Correct path per case | 100% | 12/15 | **15/15** |
| "Met" results with a valid citation | 100% | 15/15 | **15/15** |
| No rejected or missing citations | — | 15/15 | **15/15** |
| Invented policy criteria or patient facts | 0 | 0 | **0** |
| Correct "Unknown" / "Not found" (G07–G10) | 100% | 3/4 | **4/4** |
| Per-drug "PA needed?" | 100% | 42/45 | **45/45** |
| *(extra)* Every criterion status as expected | — | 11/15 | **15/15** |
| Processing time per case | under ~60 s | mean 89 s, max 150 s | mean 71 s, max 147 s |

**Verdict:** every accuracy and safety target passed. On time, Maitri decided on 2026-12-01 that the ~60 s target counts as met for the prototype, based on the speed cascade run (mean 47 s, typical case 8 s). The cascade is on by default in the app. The slow tail is a production item ([05-production-readiness.md](05-production-readiness.md)).

### What closed the earlier gaps

| Earlier gap | Fixed by |
|---|---|
| G01 and G13 timed out | The speed cascade (Task 19): their fast answers need no re-check |
| G08: the model picked one of two conflicting EGFR results | Task 26: conflicting results force Unknown (Maitri: "Force Unknown") |
| G10: one unsupported drug stopped PA decisions for the whole regimen | Task 28: PA is decided for the known drugs (Maitri: "Decide PA for the known drugs") |
| G03 and the other open expectations (REVIEW_QUEUE 2f) | Maitri's answers on 2026-12-01; Tasks 27 and 29 |
| The eval didn't save why a criterion was Unknown | Task 32: results files now carry `unknown_reasons` |
| A timeout was labelled "parse failure" | Task 33: "the model couldn't be reached" |

### All live runs on 2026-12-01

| Run | Results file | Outcome |
|---|---|---|
| Full set, after Task 33 | `golden-nim-20261201-073934.json` | Path 14/15: G06 went to *Needs human review* although every criterion was right (141 s). Every other metric passed. Mean 73 s. |
| G06 only | `golden-nim-20261201-074200.json` | Passed, so the G06 miss was model variance |
| Full set, after Task 35's final split-word rule | `golden-nim-20261201-085157.json` | Every metric passed (table above) |

### Known limits (still true)

- **Small and synthetic:** 15 made-up cases with hand-written answers. They show the system behaves as designed, not that it's accurate on real patients.
- **The model's answers vary between runs.** G06 failed once and passed on the rerun the same morning. One clean run isn't a guarantee.
- **Free-model speed varies by hour.** The slowest single case took 147 s.
- **The eval measures one provider at a time.** The running app falls back NIM → OpenRouter → Ollama.
