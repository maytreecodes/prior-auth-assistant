# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

1. **The activity log lost 68 lines (2026-11-30, 06:47–08:19 UTC). Claude's mistake.** It doesn't block the build, but it affects your evidence trail, and only you can decide what to do.
   - **What happened:** to make this PR, Claude switched your folder to the local `main` branch. That local copy was stale, from before PR #23, and still tracked `docs/journal/activity.jsonl`. The switch replaced the log on disk with that old copy, and the `git pull` that followed deleted it. Claude's safety check had looked at GitHub's `main`, not the stale local copy.
   - **What's safe:** `docs/journal/activity.backup-2026-11-30-0647.jsonl` (573 lines, the log exactly as it was at 06:47 UTC) and the older `activity.backup-2026-11-30.jsonl`. Both are excluded from git. The hook recreated `activity.jsonl` at its next entry, and it has recorded as usual since 08:52 UTC (the overwrite happened at 08:19 UTC).
   - **What's lost:** 68 hook lines (the log had 641 lines just before the switch; the backup has 573), for your prompts and Claude's edits between 06:47 and 08:19 UTC (the PR #12 review and PR #13 work). The BUILD_JOURNAL entries for that period are intact.
   - **Your call:** (a) join the files yourself, backup first and then the new log, accepting the gap; or (b) leave them separate. Claude can't write the log (a deny rule), so it hasn't tried to rebuild anything.
   - **Fixed for the future:** Claude now switches to `main` with `git checkout -B main origin/main`, so a stale local copy is never checked out, and checks the *local* branch's tree before any switch.

## 🟡 When you're back

1. Done 2026-11-30: the stack and #24 are merged (see Resolved).
2u. **Task 24 plain labels (PR for `feat/27-friendly-labels`, added 2026-12-01): wording choices that are mine, not yours yet.**
   - **Three more "rules can't be used" notes** the task didn't list: "<drug>'s rules review is incomplete: it needs both a reviewer and a date", "none of the uses the policy covers for <drug> matches this patient", "more than one use the policy covers for <drug> could match; a person must choose".
   - **"Why not verified"**, beyond the task's three phrases (the task said "the citation couldn't be checked" for everything else, which wrongly implied a citation had failed):
     - model left it unknown → "the assistant couldn't decide this rule from the chart"
     - unreadable answer → "the assistant's answer couldn't be read"
     - the policy's own exception → "the policy says a person must check this: <condition>"
     - rule text missing from the policy → "the rule's text wasn't found in the policy"
     - FDA label → "the FDA label doesn't support this use"
     - a failed careful re-check still says "the citation couldn't be checked", as the task's tests require
   - **Still on screen, not covered by the task:** scenario IDs in the Simulate dialog (e.g. "G14-UHC-MVASI"), and IDs in two case halt reasons: "unsupported insurer/plan: cigna / cigna-commercial" and "no PA requirement list for plan '…'". Fix them, or leave them?
   - **Coverage that can't be read** now halts with "the patient's insurance coverage couldn't be read" (the old text started with the patient ID).
   - **Repeated drug name in the header:** a blocker reads "Keytruda: Keytruda's rules haven't been reviewed by a person yet", because the task wording puts the drug in the note and Task 23 adds it as a label. Option: drop it from the note.
   - Old cases keep their old note text; rerun a case to refresh it.
2r. **Task 22 Order & chart tab (PR for `feat/24-order-and-chart`, added 2026-11-30): three small build choices, yours to keep or change.**
   - The patient's age is counted to today, not to the order date.
   - The order's raw JSON includes product names added from the drug registry, and says so in its title. The rest is the stored event as received.
   - Viewing a chart writes one log line, `chart_viewed`, with only the case ID.
2q. **Task 21 plain-language case screen (PR for `feat/23-plain-case-screen`, added 2026-11-30): please skim.**
   - **The 27 plain rule names** in `config/criteria-labels.yaml`. They're display-only, and the policy wording stays under "Show proof". They're still clinical wording you haven't reviewed. The `reviewer` corrected 12 that left out parts of the rule (e.g. "or a medical reason", "or testing wasn't possible", "up to 24 months").
   - **Exclusion wording (Claude's addition to AC2):** an exclusion that applies says "Rules this out" (red); one that doesn't says "Doesn't apply" (green). Before this, an applying exclusion showed a green "Met".
   - **Smoke-test setting:** `--bypass-lock` on the e2e Vite command, so `npm run e2e` runs beside your dev app on 5173.
   - **Task 22 (order and chart tab)** is written up in `docs/03-tasks.md` in the same PR. It's built after this PR is merged.
2o. **To do, waiting for your go (added 2026-11-30):** proposed Task 18 (edit a draft before sending) and proposed Task 19 (speed cascade), described at the end of `docs/03-tasks.md`.
2n. **Task 17 progress panel (PR for `feat/18-checking-progress`): one wording question.** The "taking longer than usual" note appears after 15 s, as you asked, but the average case takes 89 s, so it will show on almost every case. Keep it, or reword it to "This can take 1–3 minutes on the free model…"? (Raised by the `reviewer`.)
2m. **Phase 04 test run (2026-11-30): your decisions** ([docs/04-test-report.md](04-test-report.md)).
   - **Demo case 1 / G01 / G13 still time out at 150 s on NIM alone.** The eval calls NIM only; the running app falls back to OpenRouter (today's live demo-1 did, and was correct). Recommendation: for the interview, pre-run the demo cases; after it, decide between letting evals use the fallback chain, a faster model, or checking each drug in parallel.
   - **The speed target (about 60 s per case) is missed:** mean 89 s, max 150 s, on the free model. Accept it for the prototype, or treat it as a production item.
   - **Speed experiment (17:21 UTC, reverted):** with the model's thinking off, cases took 6 s on average, but G12 came out wrongly *Ready for review* and G02 (demo 2) *Not met*; see the test report. Option: one more run with `reasoning_effort: low`, a middle setting.
   - **G05 failed once** (DSC-crc came back Unknown, not a timeout) and passed on a rerun. A one-off model result; the reason isn't saved. Follow-up: save the model's reason text for every Unknown.
   - **Correction to 2f, G10:** the case stops at the unsupported drug code (`split_regimen` halts), so no drug gets a PA decision. It isn't Aetna's list default, as 2f says. The G10 expectation question still stands.
   - The other open expectation questions in 2f (G08 and the rest) are unchanged.
2p. **Task 19 speed cascade (PR for `feat/21-speed-cascade`): turn it on by default? Decided 2026-11-30: yes ("yes turn it on by default"); now on in `config/settings.yaml`. Rules A–C confirmed by Maitri the same day ("risk rules A-C confirmed"). Resolved.** The live run with `--cascade` scored **15/15** correct paths (12/15 before), with 0 invented facts and every "met" cited. G12 and G02 were both right. Mean time was 47 s instead of 89 s, and the median 8 s, but 3 cases still took over 2 minutes ([test report](04-test-report.md)). It's off in the committed config until you decide. **Recommendation:** turn it on (`llm.cascade.enabled: true` in `config/settings.yaml`), then restart the worker. Two smaller points from the `reviewer`, logged in `docs/05-production-readiness.md`:
   - A careful re-check answered by Ollama has thinking off.
   - A `fast_reasoning_effort: low` setting would turn thinking on for Ollama.
2. **Follow-ups for later PRs from the round-2 changes (no action needed from you yet).** I'll apply these when we review each PR:
   - **Task 7 (PR #12): done 2026-11-30.** Rules for `human_review_if` (a reported exception → Unknown) and `caution` (carried on the result), and citations naming 1–3 consecutive chunks (your option (i)).
   - **Task 8 (PR #13): done 2026-11-30.** Chunks come through the policy port and are chosen by code; the cited document's register row gives version, URL and retrieval date; criteria with their own `document` are cited from it; prompt v3 asks about the `human_review_if` exception; `caution` is saved; Aetna's product rules are applied. Differences from the plan: the page is set by code (the model is never asked for it), and a criterion whose text isn't in any chunk is Unknown, not just a Met.
   - **Registry sync:** also check that an `fda_label_ref` points at a real FDA label (today only `document:` is checked).
   - **Policy port for the workflow (Task 8 `tech-lead` advisory, 2026-11-30):** the workflow gets the full `PolicyRetriever`, but production wiring has no embedder, so `search()` would fail at runtime. If search is added to the workflow (item 2b), first give the workflow a narrower read-only port (`document_chunks`, `document_info`), or wire an embedder.
   - **Citations (Task 8 `reviewer`, 2026-11-30, not fixed):** a citation's version comes from the source register, and nothing checks it matches the version the criteria file was reviewed against (`policy_version`), so after a policy update a stale criteria file would show the new version. And criterion text and `human_review_if` go into the prompt in plain quotes, so a `"` inside them breaks the quoting (reviewed policy text, low risk).
   - **Policy ingest (Task 3 code; found by the Task 7 `reviewer`, 2026-11-30):** the chunker splits sentences at line breaks first, so a PDF line-break hyphen ("treat-" / "ment") ends up as "treat- ment" inside a chunk, and the quote normaliser can no longer rejoin it. A criterion quoting "treatment" would then find no chunk and become Unknown (fails safe). The fix is to rejoin hyphenated line breaks before splitting, then re-ingest.
   - **Task 11 (PR #16):** regimen drug IDs come from the HCPCS lookup, so a Qlex order is `pembrolizumab-qlex`. A Keytruda → Qlex switch must stay a "product code changed" drift (G6), not a "drug added", at both payers. (Task 6 checked on 2026-11-30: its G6 overlay stores only the original J9271 order, so it needs no change.)
2b. **Where should semantic search be used? (your decision, no rush; raised 2026-11-30)** Under option (i), the workflow finds a criterion's policy chunks by exact text match, so the hybrid search from Task 3 isn't on the main path. My recommendation: keep exact matching for citations (it can't cite the wrong text), and use search only to show staff the surrounding policy text and for "not in the policy" checks like G7.
2c. **PR #14 (`feat/09-api`), proposal: the payer in a custom simulated order.** Design §13.1 says a custom order picks "patient, regimen and the payer". But the payer comes from the patient's insurance (the `Coverage` in the chart), not from the order; a real EHR order never names an insurer. Faking one would mean bending the real event path. Proposal: the custom-order dialog **filters patients by payer** (Task 12 UI), and the API takes no payer. If you want a real payer override instead, it needs a simulation-only coverage field on the event.
2d. **PR #14 (`feat/09-api`), proposal: where the custom-order dialog gets its drug list.** Today the custom order takes raw HCPCS codes, and no endpoint lists the supported drugs or regimens, so Task 12's dialog would have to hard-code them (drifting from `config/payers.yaml`). Proposal: a small read-only `GET /simulation/regimens` built from config (supported drugs with their codes, plus the demo regimens). It's a new endpoint beyond the design §12 list, so it waits for your yes. Without it, Task 12 builds the picker from `/simulation/scenarios` (each prepared patient's own regimen) only.
2e. **PR #15 (`feat/10-actions`), two things to confirm:**
   - **Approve vs resubmit (Task 10 AC2, AC8):** "Approve hand-off" now works only on a *Ready for review* case. A *Pended* case goes back through the new `POST /cases/{id}/resubmit`, which requires the information the insurer asked for. Before this, approve also accepted a pended case and sent the same packet again without it. One existing test changed from "allowed" to "refused" (409).
   - **Still open from round 1:** "resolve to Ready" can't push unverified results to the insurer (the case must be re-checked or fixed first). Would you rather allow a recorded human override?
   - **Follow-up (tech-lead advisory):** refused actions (409s on hand-off, resubmit, decision, resolve) leave no log line; add `handoff_refused`-style warnings with `case_id` and a reason code.
   - **Proposal:** add `POST /cases/{id}/resubmit` and the existing `POST /cases/{id}/resolve` to the design §12 API table (`docs/02-design.md`). They're in the task list but not the design table. (Claude did amend the approved design once: D10, in PR #13, to record your PR #12 and #13 citation decisions; see 2j.)
2f. **Task 13 golden set (new PR): expected outcomes to confirm.** The `test-author` wrote `evals/golden/G01.yaml` to `G15.yaml` from the PRD, the signed-off criteria, the PA lists and the patient overlays, before any code ran. These expectations need your reading:
   - **G08 (conflicting EGFR results):** the drivers criterion is expected **Unknown**. Today the model may mark it met, and the case still reaches human review through conflict detection. Should conflicting evidence force Unknown on that criterion?
   - **G07 and G05/G14 (product rules on a Mvasi order):** with Mvasi ordered, the code marks *every* rule that names Mvasi as preferred as met, including Aetna's rules about Avastin, Jobevne, Vegzelma and Zirabev. Should a rule about another product appear on a Mvasi request at all?
   - **G10 (unsupported drug, nivolumab):** PA needed is expected *undecided*. Today Aetna's list says "not on the list", but real Aetna lists Opdivo among PD1/PDL1 drugs.
   - **G09 (unsupported insurer):** expects no drugs evaluated. **G03 (no attestation in the chart):** expects *Not met*; *Missing evidence* is also defensible. **G15 (Pemfexy):** expects human review, because there are no pemetrexed criteria.
   - **G06 drift citation:** expects the citation to mention J9277.
2g. **Task 13 live golden run (2026-11-30, NIM): your decision on the timeout.** Result: path 11/15, criteria 9/15, PA needed 42/45 (per drug), invented criteria 0, mean 62 s (max 90 s). **Every Aetna Keytruda IV case (G01, G11, G12, G13, G15) came back with all criteria Unknown.** Diagnosis: the model call timed out. That prompt is the longest, the free NIM model takes about 90 s on it, and `timeout_seconds` is 90. A rerun of G01 passed (Ready for review) in 89.3 s. Not a logic bug. Options:
   - raise `llm.timeout_seconds` in `config/settings.yaml` (e.g. to 150)
   - let evals use the fallback chain (NIM, then OpenRouter), as production does
   - accept and record it

   Also to fix later (Task 13 `tech-lead` advisory): the eval's "invented" and "rejected citations" counts match the start of free-text verification notes written in the app; move those notes to named reason codes shared by the app and the eval.
   Also to fix later: a timed-out model call is labelled "parse failure" on the criteria (`app/workflow/evaluate.py`), which misled this diagnosis; it should say the provider was unavailable. The other failures (G08 drivers, G10 PA for the chemo drugs) are the open expectation questions in 2f.
2h. **PR #26 (`feat/14-e2e`), proposals to confirm:** Task 14 AC6 (recorded mode: the smoke test replays model answers from `data/recorded-llm/e2e.json`, keyed to the exact prompt; on only when `PRIOR_AUTH_RECORDED_LLM` is set) and AC7 (a separate `priorauth_e2e` database rebuilt by `npm run e2e`). Both were added by Claude to spell out design §15. Follow-up (not done): log a startup line when recorded mode is on, so a forgotten setting is visible.
2i. **Task 15 docs, to know:** (a) The README wasn't tested on a clean clone (the policy source files must be downloaded first); please follow it once on a fresh machine or folder. (b) The care-team note for a non-preferred product says "consider the insurer's preferred product" without naming it, although the criteria file records it (`preferred_products: [Q5107]`, Mvasi); demo-3's expected-path text names Mvasi. Fix later: put the preferred product in the note. (c) A model timeout shows as "parse failure" on the criteria (see 2g).
2j. **Where the build differs from the approved design (session audit, 2026-11-30): please confirm.** None of these were raised as proposals when they were built; no code change is needed to accept them:
   - **D10 (design §2) was amended in PR #13** to record your citation decisions. Its last sentence, "A criterion whose text is in none of its document's chunks is Unknown", is **Claude's rule** (Task 8), not yours; it's marked as such in the design.
   - **The case graph has fewer nodes than design §7 lists:** citation checks, confidence and routing run inside the `evaluate_criteria` step, not as separate `verify_citations` / `score_confidence` / `route` nodes; the case packet is built when the coordinator approves the hand-off (Task 10), not by a `build_packet` node.
   - **Drift is a plain function** (`app/workflow/drift_check.py`), not "a separate small graph" (§7).
   - **`scripts/reset_demo.py` (§11) wasn't built.** The reset is the README's `docker compose down -v` block; demo case 5 runs once per reset. A small follow-up if you want it.
   - **`POST /simulation/regimen-change`** isn't in the §12 API table (nor `/resubmit` or `/resolve`, see 2e).
   Recommendation: accept these and let Claude update §7, §11 and §12 to match.
2k. **Two decisions from PR #28:** (a) the PowerShell script setting (use `npm.cmd`, or allow local scripts for your user; see the top of `docs/beginners-guide.md`); (b) Task 16 (the "could" list) was skipped. Build any of it?
2l. **Follow-ups from the session audit (advisory, not done):**
   - when the model call fails, no log line is written and the criteria say "parse failure" even for a timeout
   - hand-off, send, decision, resolve and drift write few or no log lines
   - some business rules sit in `app/workflow/` instead of `app/domain/` (the FDA stand-in adjustment, the product rule decided by code, "text in no chunk → Unknown", case confidence, "PA needed but no criteria → review", "plan changed → drift")
   - raw SQL in `api/simulation.py` and `workflow/drift_check.py`, instead of `app/db/`
   - `drug_id` means three things (catalog id; product name in seeded rows; HCPCS in drift alerts)
   - PR descriptions run 410–510 words, over both length rules
   - this file has no item 8: numbers are kept because PRs cite them
3. **Optional:** install the frontend-design plugin (`/plugin`) for a UI polish pass.
4. **PR 01 (`feat/01-skeleton`), small things to confirm:**
   - Four helper packages were added beyond the pinned list in the design (`uvicorn`, `pyyaml`, `httpx`, `types-pyyaml`). They're needed to run the planned commands and read the YAML config.
   - `docs/03-tasks.md` is the task list I'm building from. Check that the test cases per task match what you expect.
5. **PR 02 (`feat/02-llm-adapter`):**
   - **Models picked by the smoke test:** NIM `nvidia/nemotron-3.5-lightning-30b-a3b` (primary), OpenRouter `nvidia/nemotron-3.5-lightning:free` (backup), Ollama `qwen3:4b` with thinking turned off (fallback only: 67% correct, 33% verbatim quotes in the smoke test). The backup is the same model family as the primary, because the free Gemma model returned HTTP 429 on every call. You may prefer a different family for the backup.
   - **Your `.env`:** if `DATABASE_URL` says `localhost`, change it to `127.0.0.1`. Postgres is now bound to IPv4 localhost only, and `localhost` can try IPv6 first and stall for a few seconds per connection.
6. **PR 03 (`feat/03-registry-rag`):**
   - **HCPCS codes in `config/payers.yaml`** come from the policies' own code lists. Worth a glance, especially the bevacizumab biosimilars and the branded pemetrexed (Pemfexy J9304, used for golden case G15).
   - **Retrieval can't decide "not in the policy" on its own.** On the real documents, unrelated medical questions still score about 0.7 against Aetna's precert list (real matches score 0.74–0.79). So golden case G7 will rest on the reviewed criteria list plus searching only the covering policy. Production would want a stronger embedding model or a reranker. No action is needed now; this is just so the G7 result isn't a surprise.
   - **New sources registered** in `data/sources.md`: the Aetna CPB 0890 HTML (same version as your PDF) and the FDA labels for Keytruda and Avastin (from DailyMed).
7. **PR 08 (`feat/08-workflow`):**
   - **Design change to approve (Proposal):** I didn't use a LangGraph checkpointer. The case tables are the record, and a crashed job simply re-runs. The design doc (§2 D3, §11 table list, §15 versions) still mentions it. If you agree, I'll update the design doc. I haven't edited §2, §11 or §15 for this; D10 was amended in PR #13 (see 2j).
   - **Speed:** about 61–196 s per case on the free models (NIM, with OpenRouter as fallback), over the PRD's ~60 s target. The model's response time is the bottleneck. Options for later: a faster model, or checking each drug in parallel.
   - **Live results so far:** demo-1 Ready, demo-2 Needs docs, G11 Not met and (2026-11-30, round 2) G14 Ready, all correct after two fixes the first live run exposed (bracketed IDs, and a worked example in prompt v2).
9. **PR 11 (`feat/11-drift`), three drift behaviours to confirm (Proposals):**
   - **Stopping a drug isn't drift.** Only an added code that needs PA is, or a product code change such as J9271 → J9277.
   - **A change the approval still covers stops the new case in *Needs human review*,** marked "covered by existing approval …", so no second PA request can be handed off. The alternative would be to close it as a no-op.
   - **A plan change since the approval counts as drift,** because an approval belongs to a plan.
   - **Follow-ups from the Task 11 `tech-lead` (advisory, not done):** the retry audit step could quote the original cited drift reason; drift branches have no log lines; nothing checks that `molecule` names a real drug (a typo would silently change the citation); `compare_regimens`' `molecule_of` could be required; the drift alert stores HCPCS codes in `outbox.drug_id`.
   - **Proposal (design doc):** `docs/02-design.md` says approvals are "Seeded for G5"; the seeds are demo case 5 and G6.
   - **(Added 2026-11-30, round 2) A new product code for the same medicine is a "product code change", not a "new drug".** Examples: Keytruda J9271 → Keytruda Qlex J9277, or Avastin J9035 → Mvasi Q5107. It's still drift (the approval covers specific codes), but the alert cites the payer's PA-list row for the new code (UHC: "Injectable chemotherapy drugs (J9000-J9999)"). UHC's "Adding a new injectable chemotherapy drug… will require new authorization" is cited only when a different medicine is added. A new optional `molecule` field in `config/payers.yaml` links Keytruda Qlex to pembrolizumab. This is a policy reading: confirm it.
10. **PR 12 (`feat/12-ui`), UI status after round 2 (2026-11-30):**
    - **Done this round:** the scenario cards show the cancer and expected path; a pended case has a Resubmit form; reviewer cautions show next to their criterion.
    - **Still waiting on your decisions:** custom orders have no payer choice (proposal REVIEW_QUEUE 2c: filter patients by payer); payer display names and the custom-order regimen list are hard-coded in the UI (proposal 2d: `GET /simulation/regimens`).
    - **No longer applies:** the earlier note about reviewing the criteria files before a full run. You signed them off, so live cases run end to end.

## ✅ Resolved

- **2026-11-30: 2t Task 23 cascade note.** Maitri: "keep the cascade note as is". With the cascade on, the "no usable answer" note appears only when the fast pass fails and the re-checks leave criteria unanswered, worded by how the fast pass failed.

- **2026-11-30: 2s Task 23 case header (PR #40).** Maitri answered all three: (1) "blocker" stays as human review only ("ok as is"); (2) old cases are cleaned too ("remove the old lines from old cases as well"), built as migration 0006 (AC5), so run `uv run alembic upgrade head` after merging; (3) a parse failure now adds a note ("yes add the note"), built as AC6.
- **2026-11-30: PR stack merged.** Maitri merged #13–#15, #16, #18, #25–#28 and #24. GitHub kept stacked PRs pointed at `feat/10-actions`, so two bridge PRs (#30, #31) carried #16, #18 and #25–#28 into `main`. Claude resolved #24's journal and queue conflicts.
- **2026-11-30: 2g timeout.** Maitri raised `llm.timeout_seconds` from 90 to 150 s. Result in the phase 04 run: path 11 → 12/15 and criteria 9 → 11/15; G11 and G12 now pass, while G01 and G13 still time out (see 2m).

- **2026-11-30 — PR #13 (`feat/08-workflow`), two citation rules:** Maitri decided that a citation's section label comes from her reviewed criteria file, not from chunk headings (PDF headings were page footers). And when a criterion's own section exists but lacks the text, the whole document is searched; Claude had recommended Unknown, and she chose fewer Unknowns.

- **2026-11-30 — PR #12 (`feat/07-domain`), five proposals:** Maitri accepted all ("accept all"). (1) The policy quote must be in the cited chunks and in the reviewed criterion text. (2) Equally short chunk runs: the first in the document wins. (3) The model reports a `human_review_if` exception with a yes/no flag (the prompt question comes in Task 8). (4) Fail-safe signals rank above *Not met*. (5) An exclusion is cleared when nothing in the chart shows it (Medium confidence).
- **2026-11-30 — PR #10 (`feat/05-pa-requirements`), three readings of the payer lists:** Maitri accepted all three as built. UHC "drugs that have a Q code" is read as any Q code (Medium); UHC's miscellaneous-code rule is mapped to J3490/J3590 (Medium); Aetna "not on the list" is Medium, not High. PR #10 merged.
- **2026-11-30 — PR #9 (`feat/04-criteria`):** Maitri signed off all six criteria files and merged the PR.
