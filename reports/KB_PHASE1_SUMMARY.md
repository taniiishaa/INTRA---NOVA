> **Superseded in part by `KB_PHASE2_SUMMARY.md` / `kb_resolution_status.md`.** Correction: generic-step policies are **450**, not 181 (the Phase 1 detector was too narrow); project-seed articles now import unpublished; flags are applied by default at import.

# Priority 1 — Knowledge-base data quality and safe integration: summary

Detailed reports: `kb_audit_report.md` (every check, with IDs) · `kb_duplicate_conflict_review.md` (68 scenario groups to decide) ·
`kb/policy_review_queue.csv` (per-policy readiness) · `kb/issue_records.csv` (every affected ID + source file).

## 1. What was found (verified against the supplied files)
| Earlier claim | Actual | |
|---|---:|---|
| 450 policies | 450 (450 unique IDs, 0 duplicate IDs) | confirmed |
| 381 duplicate policy_text | 381 extra copies (only 69 distinct texts) | confirmed — **but it is a per-subcategory template** |
| 103 repeated titles | 103 extra records in 79 title groups | confirmed — **all 79 differ in requirements** |
| 21 distinct answerable TEST queries | 21 (53 rows) | confirmed |

* **0 exact duplicate records** (identical in every substantive field) → **no consolidation was justified; nothing was merged or deleted.**
* **68 scenario groups / 449 policies** have several policies for one scenario with *different* prerequisites/escalation/priority/owner/step count. These are conflicts a human must resolve; the system does not pick a winner.
* Every `policy_text` says it is synthetic/demonstration content, "not an approved company policy". 181 policies' steps are pure template text.
* Query side: positive mappings always match the *category* but often not the *topic* (249 of 435 share no content word — heuristic); 101 positive mappings sit on `ticket_required` queries; 4 answerable queries have no policy; 106 query texts carry conflicting answer-type labels; the 3 splits have **no** exact or near (cos ≥ 0.85) text leakage; no query text is used as a policy.
* All 450 are `draft`/`pending_review` in the source: **none is authoritative**.

## 2. What changed
**Created:** `backend/knowledge/kb_audit.py` (read-only audit) · `kb_quality.py` (flags, reversible duplicate links, publish guard, retrieval safeguards, SQLite backup) · `kb_reports.py` · `scripts/kb_quality.py` (CLI) · `migrations/versions/0003_policy_review_flags_and_duplicate_links.py` · `tests/test_kb_quality.py` (34 tests) · `reports/*` (this folder).
**Modified:** `database/models.py` (+2 tables) · `database/importer.py` (KB-audit gate, drift report, flagged groups never auto-published) · `backend/knowledge/policy_service.py` (publish guard, stronger index fingerprint, `version_id`) · `backend/agents/knowledge_agent.py` (duplicate collapse, ambiguity detection, version in logs) · `backend/agents/orchestrator.py` (ambiguity → safe ticket fallback; `version`/`version_label` in sources) · `backend/retrieval/index.py` (`version_label` metadata) · `backend/routes/api_routes.py` (bulk publish skips conflict-group members) · `scripts/import_datasets.py` (backup by default, result JSON) · `scripts/publish_policies.py` (same skip rule) · `backend/app.py` (startup warning if migration 0003 missing).
**Not touched:** frontend/templates/static, the showcase, auth, routes' URLs, the embedding/RAG design, `seed_data/` (checksums verified identical before/after).

**Schema (migration 0003, additive only, no existing table altered):** `policy_review_flags` (audit flags with OPEN/RESOLVED/DISMISSED + reviewer/note) and `policy_duplicate_links` (reversible exact-duplicate → canonical record; `reverted_at` instead of deletion). Downgrade drops just these two tables.

## 3. Behaviour rules now enforced
* Only versions with status **PUBLISHED** (via `policies.published_version_id`) are indexed. DRAFT, PENDING_REVIEW, APPROVED-but-unpublished, REJECTED and ARCHIVED never are (APPROVED is a transit state before publish; this was already so and is now tested).
* The index refreshes by itself when versions, publication, flags or duplicate links change (fingerprint check; tested without manual invalidation).
* A duplicate link is refused unless content is identical; linked duplicates are suppressed from NOVA results while the canonical is live; revert restores them.
* **Open conflict flags:** (a) individual publish of a 2nd member of a group is refused until a reviewer resolves the group; (b) bulk publish skips *every* member of an unresolved group; (c) if 2+ live members of one group match a question, NOVA does not answer and uses its existing ticket fallback with an explicit reason.
* Flags are **opt-in** (`python -m scripts.kb_quality apply-flags`). Without them, behaviour is identical to before.

> **Practical consequence for demos:** if you bulk-publish all 450 (`setup --demo`) *and then* apply flags, NOVA will decline most questions with a ticket, because competing policies for the same topic are all live. That is the safe behaviour working as designed. Resolve the 68 groups (publish one each, or `resolve-group` with a reviewer's note) to get answers back.

## 4. Import results (real runs, fresh SQLite DB, `alembic upgrade head` 0001→0003)
First run: 450 dataset policies imported (+40 project-seed articles), 750 employees, 40 admins, 550 labelled queries (385/85/80), 985 mappings, 0 errors, 0 published from the dataset. Repeat run: 450 skipped, 0 imported, 0 drift. Files: `kb/import_result_first_run.json`, `kb/import_result_repeat_run.json`.
Upgrade of a pre-existing 0002 database (490 policies, 750 users, 50 tickets…): all row counts identical after `alembic upgrade head`; backup file taken and verified to contain the pre-change data.

## 5. Tests (actually executed)
Baseline before changes: **160 passed, 0 failed.** After: **194 passed, 0 failed, 0 skipped, 0 errors** (160 existing + 34 new), full suite run twice on final code (and the new file 3×). One transient failure seen once in a scratch probe harness was not reproducible (68/68 on a repeat). Not tested: **PostgreSQL** (migration/imports verified on SQLite only); admin web UI for flags (none built — CLI only).

## 6. Run it
```
alembic upgrade head                                  # adds the 2 tables (existing data untouched)
python -m scripts.kb_quality audit                    # read-only; rewrites reports/
python -m scripts.import_datasets                     # idempotent; backs up SQLite first; nothing published
python -m scripts.kb_quality apply-flags              # backup + record conflict flags (opt-in)
python -m scripts.kb_quality status                   # counts by status, open groups, live index size
python -m scripts.kb_quality resolve-group --group "cloud services|cloud backup" --reviewer ADM0001 --note "why"
python -m scripts.kb_quality link-duplicate --duplicate POLxxxx --canonical POLyyyy --reviewer ADM0001 --reason "why"
python -m pytest -q tests                             # full suite;  tests/test_kb_quality.py = new tests only
```

## 7. Remaining issues that need a human
1. **Decide whether synthetic content may be treated as company policy at all** (every record self-declares it is not).
2. **68 conflict groups** (449 policies): choose/reconcile one per group (`scenario_groups.csv`). Only 1 policy (POL0171) has no group.
3. 181 policies have generic template steps; 356 have a `review_date` already passed (as of 2026-10-20).
4. Retrieval test labels are category-level: relabel before using them for accuracy claims (249 suspect mappings, 101 on `ticket_required`, 4 answerable without policy, 106 conflicting-label texts, only 21 distinct TEST texts).
5. Category "Email and communication" (27 policies) has no specialised admin (fallback routing).
6. The 40 hand-written project-seed articles are published at import with no recorded reviewer; record a review if the viva requires it.
7. Informational: 171 near-duplicate pairs, 324 authoring-team/owner mismatches (heuristic).
8. No admin-UI for flags/groups yet (CLI only); PostgreSQL run still to be done.
