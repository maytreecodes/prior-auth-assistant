# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

1. **Task 35: the split-word rule in AC1 damages real policy text. Your decision is needed before PR #57 can be merged (and Task 34 can start).**
   - **What AC1 says** (my proposal, which you approved): drop the hyphen when a line ends "<lowercase>-" and the next line starts lowercase, unless the word is a listed prefix ("non", "first", …).
   - **What the reviewer found on the real PDFs:** of 10 hyphens dropped, only 1 is right ("Neulas-"/"ta" → "Neulasta"). The other 9 create text the policy never says:
     - biosimilar names: "ustekinumab-aauz" → "ustekinumabaauz" (×3), "ranibizumab-nuna", "hyaluronidase-ocsq"
     - "life-threatening" → "lifethreatening"; "microprocessor-controlled"
     - two NCCN/FDA URLs
   - **Why it matters:** a biosimilar is told apart by its four-letter suffix (Mvasi is bevacizumab-awwb). A quote that crosses such a split would stop verifying, and the AI would see drug names that don't exist. No committed criterion crosses one today, which is why the sync still finds them all.
   - **Options:**
     - (a) keep the hyphen when the next part is a 4-letter lowercase suffix (biosimilars), and never join inside a URL
     - (b) **(my recommendation)** drop the hyphen only when the joined word also appears unhyphenated elsewhere in the same document ("treatment" does; "ustekinumabaauz" doesn't); keep it otherwise
     - (c) never drop the hyphen, only rejoin the line ("treat-ment"), which is safe but leaves odd words
   - **Trade-off:** (b) fixes all 10 real cases but needs AC1 and its tests changed (the synthetic test PDFs must contain the word elsewhere); (a) is narrower and may miss other patterns; (c) is simplest but quotes won't read naturally.
   - **Meanwhile:** your dev database was re-ingested with the current rule (for the live golden run), so its policy text now contains the damaged words (e.g. "ustekinumabaauz"); a demo quote could show one. After you decide, re-run `sync_registry.py` and `ingest_policies.py`.
   - **Task 34** (code cleanup) waits for this, and for all the stacked PRs to be merged.

## 🟡 When you're back

1. **Overnight build (2026-12-01): merge bottom-up, #50 → #51 → #52 → #53 → #54 → #55 → #56.** (`gh pr merge` stays denied in `.claude/settings.json`, so you chose "Stack instead".) That's Tasks 30, 31, 27, 28, 29, 32 and 33. **#57 (Task 35) must wait** for urgent item 1. Task 34 hasn't started: it needs everything merged first.
2. **For Task 34 (from tonight's session audit), when it starts:** move three rules still in `app/workflow/` into `app/domain/`: which preferred products the care-team note names (`alternatives`), the unsupported-code outcome loop (`pa_answers_only`) and the provider-failure label (`_missing_note`). Drop the stale AC1 item: the Task 27 note rule is already in the domain. Also: one `Catalog.products_by_code()` helper; the eval should import the note constants, not copy them; type the action reason codes as a `Literal`; re-record `case-after-drift.json`; settle what `drug_id` means; keep informational notes out of the case header.
3. **Task 32 question:** when the careful re-check (the slower second look at a risky answer) fails or gives no result, the Unknown is saved with no model reasons, although the first, fast answer had some. Keep the first answer's reasons on it (labelled "first pass")? It goes beyond Task 32's ACs, so I left it.
4. **Task 33:** please confirm two proposals: the log reason-code names (e.g. `wrong_status`, `nccn_unconfirmed`), and that an order that both adds a drug needing PA and swaps a product logs `new_drug`. Also: `drift_checked` isn't written on a job retry or when `replaces_case_id` isn't an active approval (no comparison runs); add a code for those?
5. **Task 29 question:** a missing prescriber statement now reads "Information missing", but the result stays "verified", so the plain reason ("no statement from the prescriber was found in the chart") never shows on screen; "Show proof" shows the raw note instead. Should it be marked "not verified", or should the note show on "Information missing" cards? The model's own "Why" text may also still say "not met".
6. **Task 28:**
   - **Proposal:** downgrading migration 0007 deletes unsupported-code rows.
   - **Your dev database is at migration 0008** (Task 28 added 0007, Task 35 added 0008; I also restarted the dev worker). `main` after merging #50–#56 has no 0008, so before you run it, while still on `feat/42-ingest-version-checks`, run `uv run alembic downgrade 0007` in `backend/` (keeps the Task 28 rows). For a branch without 0007, then run `uv run alembic downgrade 0006` (it deletes the unsupported-code rows).
7. **Task 27:**
   - **Proposal:** the PRD §9 G14 wording is mine. It now reads: "No preferred-product rules apply: a note says Mvasi is the insurer's preferred product (Task 27)." You only chose "Note, no rules".
   - **Follow-up:** if a Mvasi order fails (parse failure or citation failure) and goes to human review, the case header lists the preferred-product note as a review reason, although it explains nothing. Should informational notes stay out of the header? Not in the task's ACs.
   - **Follow-up:** the recorded UI fixture `frontend/src/test/fixtures/case-after-drift.json` still shows Mvasi with "met by code" `PPC-*` results, which the backend can no longer produce. Proposed for Task 34: re-record it, and point the caution tests at G03 Avastin.
8. **Task 26 (PR #49, merged):** please confirm the new `conflict_check` audit step and the two-conflict note wording ("conflicting EGFR and ALK results in the chart"). Both are my proposals.
9. **Task 30 (PR #50):** please confirm two proposals: the patient label without "· insurer", and Regimen on its own row.
10. **Phase 04:** not yet approved.
11. **Old cases** keep their old note wording until you rerun them (Tasks 23–24).
12. **Task 36 (PR #47):** please review the single-space join in the `data/sources.md` note (Claude's proposal). The `docs/02-design.md` §11 wording was resolved on 2026-12-01: Maitri approved "fingerprint (page text for HTML, whole file otherwise)", and it's updated in the PR.

## ✅ Resolved

- **2026-12-01: README fresh-clone test.** Claude cloned the repo into a temporary folder and followed the README with a separate database (`priorauth_readme`, dropped afterwards).
  - **What worked:** `uv sync`, migrations (schema and `vector` extension), registry sync, ingest, seed, `npm install`, and the API, worker and UI. Demo case 4 ran end to end to "No PA needed".
  - **What wasn't tested:** the machine already had Python, Docker and Node, so their installs weren't tried. The `.env` copy was blocked by a deny rule, and the clone used an environment variable instead.
  - **What it found:**
    - The two Aetna policy pages can't be downloaded with a matching hash. Maitri chose "Fingerprint the page text" (proposed Task 36).
    - The README was out of date: Tasks 1–15, old test counts, "~80 s" ingest.
    - It lacked the `npm.cmd` tip.

    Both README gaps are fixed in the same PR.
- **2026-12-01: `.env`.** Maitri: "`.env` is using the correct DATABASE_URL, I had updated it".

- **2026-12-01: review-queue walkthrough.** Maitri answered every open item, one by one:
  - **Urgent 1, activity log gap:** "Leave separate". The backup and the live log stay as two files.
  - **2u, Task 24 wording:** "Keep all".
  - **2r, Order & chart tab:** "Keep all three": age to today, labelled product names, `chart_viewed` log line.
  - **2q:** the 27 plain rule names and the exclusion wording: "Accept as is".
  - **2o:** Tasks 18 and 20: "Neither for now".
  - **2n:** the "taking longer than usual" note: "Keep as is" (15 s).
  - **2m:**
    - Speed target: "Met for prototype" (recorded in `docs/05-production-readiness.md`).
    - Evals: "Keep NIM only".
    - Follow-ups: "(a) only", save the model's reason for every Unknown (Task 32).
  - **2f, golden expectations:**
    - G08: "Force Unknown" (Task 26).
    - Mvasi product rules: "Only the ordered product's rule" (Task 27).
    - G10: "Decide PA for the known drugs" (Task 28).
    - G03: "Information missing" (Task 29).
    - G09, G15 and G06: "Accept all three".
  - **2b, semantic search:** "Supporting role only". Exact matching stays for citations.
  - **2c, insurer in a custom order:** "Filter patients by insurer" (Task 30).
  - **2d:** "Add the endpoint", `GET /simulation/regimens` (Task 31).
  - **2e:**
    - Approve vs resubmit: confirmed. Maitri asked where the packet is; it's saved in `submissions` and no screen shows it. "Add a 'Sent packet' view" (Task 25).
    - Human override of unverified results: "No override".
  - **2j, with items 2e, 7 and 9, the design doc vs the build:** "Accept, update the design doc". `docs/02-design.md` D3, §3, §7, §11, §12 and §15 are updated.
  - **2h, e2e recorded mode and its own database:** "Confirm both", plus a startup log line (Task 33).
  - **2i, 2g and 2l, small fixes:** preferred drug named in the note, timeout not "parse failure", log lines for refused actions (all Task 33). Shared eval reason codes: not chosen.
  - **2i (a), README on a fresh copy:** "Claude tests it" (open item 2 above).
  - **2k:**
    - PowerShell: "Type npm.cmd". The beginner's guide now recommends it.
    - Task 16's could-items: "None for now".
  - **2l, code-structure cleanup:** "Add a cleanup task" (Task 34).
  - **Item 2, reviewer follow-ups:** the PDF hyphen fix and the policy version check (Task 35). The FDA-label reference check and the narrower policy port: not chosen.
  - **9, drift:**
    - Stopping a drug: "Not drift".
    - A covered change: "Human review".
    - A plan change counts as drift, and a product code change is labelled as such: "Confirm both".
  - **4:** the helper packages: "Accept" (listed in design §15).
  - **5:** the model lineup: "Keep".
  - **6:** the HCPCS codes: "Accept".
  - **3:** the frontend-design plugin: "No".
  - **Not asked (already done or informational):** item 1 (stack merged), 2p (cascade decided), 7 (live results and speed, now covered by 2m), 10 (UI status), the "done" parts of item 2, and 4's check of the task list's test cases.

- **2026-11-30: 2t Task 23 cascade note.** Maitri: "keep the cascade note as is". With the cascade on, the "no usable answer" note appears only when the fast pass fails and the re-checks leave criteria unanswered, worded by how the fast pass failed.

- **2026-11-30: 2s Task 23 case header (PR #40).** Maitri answered all three: (1) "blocker" stays as human review only ("ok as is"); (2) old cases are cleaned too ("remove the old lines from old cases as well"), built as migration 0006 (AC5), so run `uv run alembic upgrade head` after merging; (3) a parse failure now adds a note ("yes add the note"), built as AC6.
- **2026-11-30: PR stack merged.** Maitri merged #13–#15, #16, #18, #25–#28 and #24. GitHub kept stacked PRs pointed at `feat/10-actions`, so two bridge PRs (#30, #31) carried #16, #18 and #25–#28 into `main`. Claude resolved #24's journal and queue conflicts.
- **2026-11-30: 2g timeout.** Maitri raised `llm.timeout_seconds` from 90 to 150 s. Result in the phase 04 run: path 11 → 12/15 and criteria 9 → 11/15; G11 and G12 now pass, while G01 and G13 still time out (see 2m).

- **2026-11-30 — PR #13 (`feat/08-workflow`), two citation rules:** Maitri decided that a citation's section label comes from her reviewed criteria file, not from chunk headings (PDF headings were page footers). And when a criterion's own section exists but lacks the text, the whole document is searched; Claude had recommended Unknown, and she chose fewer Unknowns.

- **2026-11-30 — PR #12 (`feat/07-domain`), five proposals:** Maitri accepted all ("accept all"). (1) The policy quote must be in the cited chunks and in the reviewed criterion text. (2) Equally short chunk runs: the first in the document wins. (3) The model reports a `human_review_if` exception with a yes/no flag (the prompt question comes in Task 8). (4) Fail-safe signals rank above *Not met*. (5) An exclusion is cleared when nothing in the chart shows it (Medium confidence).
- **2026-11-30 — PR #10 (`feat/05-pa-requirements`), three readings of the payer lists:** Maitri accepted all three as built. UHC "drugs that have a Q code" is read as any Q code (Medium); UHC's miscellaneous-code rule is mapped to J3490/J3590 (Medium); Aetna "not on the list" is Medium, not High. PR #10 merged.
- **2026-11-30 — PR #9 (`feat/04-criteria`):** Maitri signed off all six criteria files and merged the PR.
