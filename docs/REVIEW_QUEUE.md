# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

None.

## 🟡 When you're back

1. **To do:** Task 25 is being built now (Maitri: "start build task 25"). Proposed Task 36 (the README blocker, see Resolved) is suggested next. Tasks 18, 20 and 26–35 wait for your go; all are at the end of `docs/03-tasks.md`.
2. **Phase 04:** not yet approved.
3. **Old cases** keep their old note wording until you rerun them (Tasks 23–24).
4. **Task 36 (PR for `feat/32-policy-text-fingerprint`):** proposed wording for `docs/02-design.md` §11: the sync refuses a document whose "fingerprint (page text for HTML, whole file otherwise)" doesn't match, instead of "file hash". Also review the single-space join in the `data/sources.md` note (Claude's proposal).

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
