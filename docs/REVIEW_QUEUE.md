# Review queue

What needs Maitri's review or decision. Claude updates this after every build task. Newest items go at the top of each section. Resolved items move to the bottom with the date.

## 🔴 Urgent (blocks progress)

_None right now._

## 🟡 When you're back

1. **Review and merge the PR stack bottom-up** (`feat/00-guardrails` first), using "Create a merge commit". Squash merging breaks the stack.
2. **PR #9 (`feat/04-criteria`) is ready to merge.** You signed off all six criteria files on 2026-11-30, and the real registry sync loads all six as `active`. What's left is your usual review and merge.
2a. **Follow-ups for later PRs from the round-2 changes (no action needed from you yet).** I'll apply these when we review each PR:
   - **Tasks 7/8 (PRs #12, #13):** fetch a criterion's own `document`; `human_review_if` shown in the chart → Unknown (human review); show `caution` with the result; apply Aetna's new product rules; take each citation's version and URL from the cited document.
   - **Registry sync:** also check that an `fda_label_ref` points at a real FDA label (today only `document:` is checked).
   - **Tasks 6/14:** regimen drug IDs come from the HCPCS lookup, so a Qlex order is `pembrolizumab-qlex`. A Keytruda → Qlex switch must stay a "product code changed" drift (G6), not a "drug added", at both payers.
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

## ✅ Resolved

_None yet._
