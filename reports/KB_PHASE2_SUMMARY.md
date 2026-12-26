# Phase 2 — resolving the remaining knowledge-base issues

Companion files: `kb_resolution_status.md` (resolved vs remaining, computed from the data) · `kb_audit_report.md` · `kb_duplicate_conflict_review.md` · `evaluation/` (derived evaluation set + review queue) · `kb/` (CSV/JSON detail, import results).

## 1. Honest headline
Most of the audit list **cannot be resolved by code without inventing company policy**, and nothing was invented. What was done instead:
the unsafe paths were closed, every open item was turned into a countable review queue, and a working admin screen now lets a reviewer decide. Items that code *can* settle were settled and are demonstrated below.

| Item | Result |
|---|---|
| 68 conflict groups / 79 repeated-title groups | **0 exact duplicates exist → nothing linked or merged.** 7 candidate-equivalent pairs flagged for confirmation. Groups guarded (no 2nd live member; NOVA → ticket) and decidable in the new admin screen. **Remaining: 68 human decisions.** |
| Generic steps | **Correction: 450 policies, not 181** (my Phase 1 detector was too narrow). No reliable source exists to rewrite them → not rewritten. Reviewer must acknowledge or supply real steps (Revise form). |
| 356 overdue reviews | No dates generated. Approving an overdue policy requires a reviewer-supplied future date (tested). |
| 101 positive mappings on `ticket_required` | **Resolved 101/101** (answer-policy label withdrawn in the derived set; ticket outcome kept). |
| 4 answerable queries without a policy | **Resolved 4/4** (status follow-ups → ticket by rule). |
| 249 suspect mappings | **48 resolved**, **201 remain** (no reliable outcome/scenario). |
| Test data | 550 rows → **149 distinct questions**; tiers: 74 reliable / 23 provisional / 52 quarantined; 103 texts queued for review. **No new questions were invented**, so variety is still limited to the 149 supplied; `human_verified` is False everywhere. |
| Safe publishing | **Done.** See §3. |
| Admin workflow | **Done.** See §4. |
| NOVA/RAG | **Verified by tests.** |
| PostgreSQL | **Tested** on PostgreSQL 16.15 (migrations, imports, full test suite). |

## 2. What changed
**Created:** `backend/knowledge/kb_review.py` (review service) · `eval_dataset.py` (derived evaluation set) · `scripts/build_evaluation_set.py` · templates `admin/knowledge_quality.html`, `knowledge_quality_group.html`, `knowledge_quality_policy.html`, `_kb_member.html` · `static/js/kb-quality.js` · `tests/test_kb_phase2.py` (17 tests) · `evaluation/*` · `reports/kb_resolution_status.md`.
**Modified:** `kb_audit.py` (corrected generic-step detector, candidate equivalents) · `kb_quality.py` (new flag types, synthetic/conflict publish guards, auto-closing groups, exact-duplicate auto-link, unreviewed-published flags) · `policy_service.py` (`withdraw`, `record_review`, approval note in audit log) · `database/importer.py` (seeds import PENDING_REVIEW, flags on by default, demo publish respects flags) · `routes/api_routes.py`, `routes/admin_routes.py` (new endpoints/pages; bulk publish skips flagged) · `sidebar_admin.html` (one link) · `scripts/kb_quality.py`, `publish_policies.py`, `import_datasets.py`, `setup.py` · `conftest.py` (opt-in PostgreSQL mode; SQLite default unchanged) · `tests/test_kb_quality.py` (made dialect-aware).
**Not changed:** database models/migrations (Phase 1's two tables are reused — **no new migration**), existing routes' URLs/behaviour, login, portals, dashboards, frontend design, `seed_data/` (originals untouched; derived data lives in `evaluation/`).

## 3. Safe publishing — what is now enforced
* Importer publishes **nothing** by default. The 40 project-seed articles import as `PENDING_REVIEW` (they are hand-written, but not reviewed as company policy).
* Flags are recorded at import: `CONFLICT_GROUP`, `SYNTHETIC_CONTENT` (blocking) and `GENERIC_STEPS`, `REVIEW_OVERDUE`, `CANDIDATE_EQUIVALENT`, `UNREVIEWED_PUBLISHED` (advisory).
* **Synthetic content** is published only if the reviewer ticks an explicit confirmation; **generic steps** need an acknowledgement; **overdue** policies need a reviewer-supplied future date; **every decision needs a written note (≥10 chars)**; a **second member of an unresolved conflict group** is refused; all of this also guards the older approve API, bulk publish and the CLI. A refused action is rolled back completely.
* `setup --demo` (explicit, audited "not human-reviewed") publishes only the 40 unflagged seed articles; the 450 dataset policies stay unpublished.
* Databases that already have the seeds live: `kb_quality apply-flags` flags them `UNREVIEWED_PUBLISHED`; a reviewer can **Record review** (stays live) or **Withdraw to review**; `kb_quality withdraw-unreviewed` does it in bulk (backup first). Withdrawal is reversible.
* **Behaviour change to be aware of:** a *new* default install has no live policies until someone reviews them (use `setup --demo` for a working demo).

## 4. Admin screen (reuses admin layout, auth, CSS, API conventions)
`/admin/knowledge-quality` (link in the admin sidebar): overview counts, the list of conflict groups, filterable flag list with Resolve/Dismiss + note. `…/group?key=…`: side-by-side comparison, per-policy Approve & publish / Reject / Revise (new version) / Record review / Withdraw with notes, "close group as compatible". `…/policy/<code>`: the same card for policies outside a group. JSON API under `/api/admin/kb/*`; category permissions reuse `can_review`.

## 5. Test results (actually run)
| Run | Result |
|---|---|
| Baseline before Phase 1 | 160 passed |
| **Full suite, SQLite (default)** | **211 passed, 0 failed, 0 skipped, 0 errors** (160 existing + 34 Phase 1 + 17 Phase 2) |
| **Full suite, PostgreSQL 16.15** (`INTRA_TEST_POSTGRES_URL`) | **211 passed, 0 failed** |
| Migrations 0001→0003 | applied on fresh SQLite and fresh PostgreSQL; 0002→0003 on a pre-existing SQLite DB left every row count unchanged |
| Imports | first run 450 policies + 40 seeds + 1,719 flags, repeat run 0 new / 450 skipped / 0 drift — on **both** SQLite and PostgreSQL (`reports/kb/import_result_*.json`) |
| Real-data admin check | on a database built by the original code: 68 groups → approve (guards fired) → reject others → group auto-closed → NOVA answered from the approved POL0007 v1 → 67 groups, 41 live |
**Limits:** the admin pages were verified through the Flask test client (HTTP 200, API behaviour, rendered content); I did **not** open them in a browser, and `kb-quality.js` has no automated JS test (jsdom) — try the screens manually once. I did not re-tune NOVA's thresholds or re-run retrieval metrics on the derived evaluation set.

## 6. Decisions that still need a human
1. May synthetic content (all 450 policies) be treated as company policy at all? (If not: nothing from the dataset should ever be published.)
2. One decision per conflict group (68), plus confirm the 7 candidate-equivalent pairs.
3. Real steps for 450 policies; next review dates for 356.
4. 103 evaluation questions in `evaluation/evaluation_review_queue.csv`; 201 suspect mappings with no reliable label; write more varied human questions.
5. Review or withdraw the 40 project-seed articles.
6. Category "Email and communication" has no specialised admin (fallback routing).

## 7. Commands
```bash
# install (Python 3.10+)
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env     # set FLASK_SECRET_KEY; optional DATABASE_URL (SQLite default; or postgresql+psycopg://user:pw@host:5432/intra)

# database + data (idempotent; backs up SQLite first; nothing is published)
alembic upgrade head
python -m scripts.setup --skip-models            # migrate + audit + import; add --demo to publish the 40 seed articles for a demo
# (existing database: alembic upgrade head, then)  python -m scripts.kb_quality apply-flags

# run
python run.py                                    # http://localhost:5000  -> admin: /admin/knowledge-quality

# knowledge-base tooling
python -m scripts.kb_quality audit               # read-only: all reports in reports/
python -m scripts.build_evaluation_set           # derived evaluation set in evaluation/
python -m scripts.kb_quality status
python -m scripts.kb_quality resolve-group --group "cloud services|cloud backup" --reviewer ADM0001 --note "why"
python -m scripts.kb_quality withdraw-unreviewed --reviewer ADM0001 --note "why"   # strict mode

# tests
python -m pytest -q tests                                                        # SQLite
INTRA_TEST_POSTGRES_URL=postgresql+psycopg://user:pw@localhost:5432/postgres \
  python -m pytest -q tests                                                      # PostgreSQL (role needs CREATEDB)
```
