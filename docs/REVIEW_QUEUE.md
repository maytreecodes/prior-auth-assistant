# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

_None right now._

## 🟡 When you're back

1. **Review and merge the PR stack bottom-up** (`feat/00-guardrails` first), using "Create a merge commit". Squash merging breaks the stack.
2. **Criteria sign-off (PR 4, `feat/04-criteria`). This is the biggest review item.**
   - **The files:** four criteria files in `data/criteria/`, one per policy × drug:
     - `aetna-cpb-0890--pembrolizumab.yaml`
     - `aetna-cpb-0685--bevacizumab.yaml`
     - `uhc-oncology-medication--bevacizumab.yaml`
     - `uhc-oncology-medication--pembrolizumab.yaml`
   - **Already checked automatically:** every quote is verified **word for word** against the policy text, and the sync refuses any file that fails, even with the demo switch on.
   - **What only you can check:** that each criterion is the **right** one, in scope, and attached to the right indication.
   - **The open questions** are listed at the bottom of each file, about 4–6 per file. These need your decision:
     - The Aetna labels (e.g. II.U.1.c) are derived from the HTML list nesting. Confirm them on the live page.
     - Keytruda Qlex (J9277) has slightly different wording in its own section. Does it need its own file?
     - UHC's preferred-product table lost its columns when the text was extracted, so "Mvasi is preferred" is read from column order. Confirm it against the PDF, page 2.
     - The Avastin FDA label names carboplatin + paclitaxel for lung cancer, not pemetrexed.
   - **When you're satisfied:** set `reviewed_by: maitri` and `reviewed_on: <date>` in each file. Until then, real cases stop at *Needs human review*, unless you turn on the demo switch (`DEMO_ALLOW_UNREVIEWED_CRITERIA=true` in your `.env`), which shows a red banner and blocks handoff.
   - **To re-check after editing:** run `cd backend; uv run python ../scripts/check_criteria.py`.
   - **One edit I made after the analyst:** in three files, "or" lists in `evidence_needed` now use `|`, e.g. `"biomarker:MSI|biomarker:MMR|biomarker:POLE"` means any one of these. No policy text was changed.
   - **Known limit:** quotes are checked against the whole document, not the cited section. The driver-mutation sentence appears four times in CPB 0890, so a wrong section label wouldn't be caught. Please check the `section` labels as you review.
   - **File naming:** the files are named `<document>--<drug>.yaml`, because one UHC policy covers both drugs. `.claude/agents/policy-analyst.md` still says `<payer>-<policy-id>.yaml`. Proposal: update that line. I haven't edited it, since agent files need your approval.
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
7. **PR 05 (`feat/05-pa-requirements`), three readings of the payer lists to confirm:**
   - **UHC "Injectable chemotherapy drugs that have a Q code":** I read this as *any* Q code, which covers the bevacizumab biosimilars. That gives the right answer for our drugs but would over-include non-chemo Q codes, so it's marked Medium confidence.
   - **UHC "miscellaneous HCPCS code" rule:** mapped to J3490/J3590, the codes for drugs that don't have their own code yet. Also Medium.
   - **Aetna "not on the list" is Medium, not High:** the list itself says newly approved drugs may need precertification review.
8. **PR 08 (`feat/08-workflow`):**
   - **Design change to approve (Proposal):** I didn't use a LangGraph checkpointer. The case tables are the record, and a crashed job simply re-runs. The design doc (§2 D3, §11 table list, §15 versions) still mentions it. If you agree, I'll update the design doc. I haven't edited it, because the design is approved.
   - **Speed:** about 75–88 s per case on the free NIM model, over the PRD's ~60 s target. The model's response time is the bottleneck. Options for later: a faster model, or checking each drug in parallel.
   - **Live results so far:** demo-1 Ready, demo-2 Needs docs and G11 Not met, all correct after two fixes the live run exposed (bracketed IDs, and a worked example in prompt v2).
9. **PR 11 (`feat/11-drift`), three drift behaviours to confirm (Proposals):**
   - **Stopping a drug isn't drift.** Only an added code that needs PA is, or a product code change such as J9271 → J9277.
   - **A change the approval still covers stops the new case in *Needs human review*,** marked "covered by existing approval …", so no second PA request can be handed off. The alternative would be to close it as a no-op.
   - **A plan change since the approval counts as drift,** because an approval belongs to a plan.
10. **PR 12 (`feat/12-ui`), UI choices to confirm (Proposals):**
    - **Custom order has no payer choice.** Design §13.1 says "patient, regimen and the payer", but the backend takes the payer from the patient's coverage (as a real EHR order would). Recommendation: keep it and correct §13.1. The alternative is a payer override that doesn't exist in production.
    - **Scenario cards show the title but not a separate "expected path".** The index has no expected-path field yet; Task 13's golden set will. Recommendation: add it then.
    - **A pended case has no resubmit button.** The state machine allows PENDED → SUBMITTED, but no API action exists. The UI says resubmission happens in CoverMyMeds. Adding a resubmit action would be a scope change.
    - **Known gap:** payer display names and the custom-order regimen list are hard-coded in the UI (copied from `config/payers.yaml` and the catalog). An API field would fix this. Logged in production readiness at Task 15.
    - **To see a full run in the UI,** review the criteria files (or turn on your demo switch locally). Until then every live case stops safely in *Needs human review* (see `docs/screenshots/task-12/`).

## ✅ Resolved

_None yet._
