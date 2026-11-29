# prior-auth-assistant

Prior-auth assistant prototype for community oncology practices. It checks cancer drug orders against each insurer's real public policies and PA (prior authorization) lists, and returns grounded answers with citations. It's built to show AI-assisted engineering with Claude Code, RAG, and production-readiness thinking.

CoverMyMeds/FastAuth already handles PA submission at US Oncology. This agent does the work around submission and hands off to CoverMyMeds; it doesn't rebuild submission.

## Project status

**Current phase:** `01-prd` approved (2026-11-29), on branch `phase-1-prd` waiting for review and merge into `main`. **Next:** `02-design`.

| Phase | Status | Output |
|---|---|---|
| 00 — Idea | Done | [docs/00-idea.md](docs/00-idea.md) |
| 01 — PRD | **Approved 2026-11-29** | [docs/01-prd.md](docs/01-prd.md) |
| 02 — Design | Not started | `docs/02-design.md` |
| 03 — Build | Not started | `docs/03-tasks.md` |
| 04 — Testing | Not started | `docs/04-test-report.md` |

Each phase ends at a gate. Maitri approves it before the next phase starts. See [CLAUDE.md](CLAUDE.md) for how we work.

## Key decisions so far (PRD)

- **User:** the PA coordinator. The care team only receives notifications in v1.
- **Scope:**
  - cancers: lung (NSCLC) and colorectal
  - drugs: pembrolizumab (Keytruda) and bevacizumab (Avastin and biosimilars)
  - plans: UHC and Aetna commercial, plus one traditional Medicare "no PA required" case
  - out: Medicare Advantage
- **Real public sources:** the insurers' policies and PA lists. The licensed NCCN Compendium is replaced by public FDA labels, and the coordinator must confirm the NCCN listing before approving.
- **PA is decided per drug, per plan.** At Aetna the chemo backbone needs no PA. At UHC every drug needs PA, bundled into one regimen request.
- **Human in the loop.** The coordinator approves every handoff and every outgoing document request.
- **Demo cases:**
  - ready for review
  - missing evidence
  - not met
  - no PA required
  - authorization drift (stretch)
- **Golden set:** 15 synthetic test cases, including edge cases.

Full details are in [docs/01-prd.md](docs/01-prd.md).

## Open items

- Design: find a public CMS source for traditional Medicare "no PA required".
- Design: confirm the UHC policy URL matches policy 2026D0030AR (effective 09/01/2026).
- Before build: install the frontend-design plugin.

## Repo guide

- [docs/](docs/): phase docs, [build journal](docs/BUILD_JOURNAL.md) (who decided and built what), [production readiness](docs/05-production-readiness.md)
- `data/policies/`: public payer documents. This folder is gitignored; sources, retrieval dates and hashes are in [PRD §12](docs/01-prd.md#12-sources).

## Setup

Not yet. The stack is decided in the design phase, and setup and run steps will be added here.
