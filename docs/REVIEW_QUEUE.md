# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

_None right now._

## 🟡 When you're back

1. **Review and merge the PR stack bottom-up** (`feat/00-guardrails` first), using "Create a merge commit". Squash merging breaks the stack.
2. **Criteria sign-off (PR 4, `feat/04-criteria`).** Check each extracted criterion in `data/criteria/*.yaml` against its policy. When satisfied, set `reviewed_by: maitri` and `reviewed_on: <date>` in each file. Until then, real cases stop at *Needs human review*, unless you turn on the demo switch (`DEMO_ALLOW_UNREVIEWED_CRITERIA=true` in your `.env`), which shows a red banner and blocks handoff.
3. **Optional:** install the frontend-design plugin (`/plugin`) for a UI polish pass.
4. **PR 01 (`feat/01-skeleton`), small things to confirm:**
   - Four helper packages were added beyond the pinned list in the design (`uvicorn`, `pyyaml`, `httpx`, `types-pyyaml`). They're needed to run the planned commands and read the YAML config.
   - `docs/03-tasks.md` is the task list I'm building from. Check that the test cases per task match what you expect.

## ✅ Resolved

_None yet._
