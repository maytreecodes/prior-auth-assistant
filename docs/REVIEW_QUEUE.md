# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

_None right now._

## 🟡 When you're back

1. **Review and merge the PR stack bottom-up** (`feat/00-guardrails` first), using "Create a merge commit". Squash merging breaks the stack.
2. **Follow-ups for later PRs from the round-2 changes (no action needed from you yet).** I'll apply these when we review each PR:
   - **Task 7 (PR #12): done 2026-11-30.** Rules for `human_review_if` (a reported exception → Unknown) and `caution` (carried on the result), and citations naming 1–3 consecutive chunks (your option (i)).
   - **Task 8 (PR #13):** fetch a criterion's own `document`; add a port method that returns a document's chunks in order and pass them to the verifier (no chunks → every Met is Unknown); record `retrieved_chunk_ids` on the audit step; ask the model whether the chart shows the `human_review_if` exception (`exception_reported`) and pass `human_review_if` and `caution` to the verifier; tell the model to cite the page of the first cited chunk (a later page is refused); apply Aetna's new product rules; take each citation's version and URL from the cited document.
   - **Registry sync:** also check that an `fda_label_ref` points at a real FDA label (today only `document:` is checked).
   - **Policy ingest (Task 3 code; found by the Task 7 `reviewer`, 2026-11-30):** the chunker splits sentences at line breaks first, so a PDF line-break hyphen ("treat-" / "ment") ends up as "treat- ment" inside a chunk, and the quote normaliser can no longer rejoin it. A criterion quoting "treatment" would then find no chunk and become Unknown (fails safe). The fix is to rejoin hyphenated line breaks before splitting, then re-ingest.
   - **Task 11 (PR #16):** regimen drug IDs come from the HCPCS lookup, so a Qlex order is `pembrolizumab-qlex`. A Keytruda → Qlex switch must stay a "product code changed" drift (G6), not a "drug added", at both payers. (Task 6 checked on 2026-11-30: its G6 overlay stores only the original J9271 order, so it needs no change.)
2a. **PR #12 (`feat/07-domain`), proposals to decide:**
   - the policy quote must be in the cited chunks **and** in the reviewed criterion text
   - when two runs of chunks are equally short, the first in the document wins
   - the model reports a `human_review_if` exception with a yes/no flag (the prompt question is added in Task 8)
   - from round 1: fail-safe signals (parse failure, conflicting chart data, unsupported payer or drug) rank above *Not met*, so an untrustworthy result is never shown as a confident denial; an exclusion is cleared when nothing in the chart shows it (Medium confidence)
2b. **Where should semantic search be used? (your decision, no rush; raised 2026-11-30)** Under option (i), the workflow finds a criterion's policy chunks by exact text match, so the hybrid search from Task 3 isn't on the main path. My recommendation: keep exact matching for citations (it can't cite the wrong text), and use search only to show staff the surrounding policy text and for "not in the policy" checks like G7.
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
## ✅ Resolved

- **2026-11-30 — PR #10 (`feat/05-pa-requirements`), three readings of the payer lists:** Maitri accepted all three as built. UHC "drugs that have a Q code" is read as any Q code (Medium); UHC's miscellaneous-code rule is mapped to J3490/J3590 (Medium); Aetna "not on the list" is Medium, not High. PR #10 merged.
- **2026-11-30 — PR #9 (`feat/04-criteria`):** Maitri signed off all six criteria files and merged the PR.
