# Phase 2 completion + Phase 3 (production readiness) — summary

Companion files: `kb_resolution_status.md` (every item: resolved / remaining / who decides) · `nova_evaluation.md` · `benchmark.json` ·
`MANUAL_TEST_CHECKLIST.md` · `CHANGED_FILES.txt` · `kb/` (review worksheet, seed review, import results, per-question evaluation).

## 0. Process note (read this)
The sandbox I work in was **reset twice** during this task, wiping my working tree before I had packaged Phase 3. I rebuilt it on top of the delivered Phase 2 ZIP, this time with
patches that assert every target text exists, and **re-ran every test and measurement**. The rebuilt system reproduced the first pass's NOVA evaluation *number for number* (all 9 result
sets and the whole threshold sweep), which is good evidence the reconstruction is faithful. Everything below is from the rebuilt tree.

## 1. Honest headline
* **Part A (finish Phase 2):** the *tooling* for every human decision is complete and tested, but the decisions themselves — 68 policy conflicts, 450 sets of real steps,
  376 review dates (as of 2026-11-23; 356 on 2026-10-20 — it grows daily), 201 unlabelled query mappings, 103 evaluation questions, the facts in 18 of 40 seed articles — **need people with company knowledge**. Nothing was invented, merged or approved.
* **Part B (Phase 3):** NOVA evaluated, hardened, measured and monitored. **The answer threshold was NOT changed** (§3).
* Both phases are complete as engineering work; neither is "done" as a content project, because the knowledge base is still synthetic and unreviewed.

## 2. Part A — what was done
| Item | Result |
|---|---|
| Conflicts / 7 candidate pairs | Workflow completed: side-by-side screen, per-policy actions with mandatory notes, auto-closing groups, and a **spreadsheet round trip** (`export-worksheet` → owners fill → `import-decisions` dry-run → `--apply`; per-row permission checks; backup). `reports/kb/review_worksheet_blank.csv` is a ready-to-fill sheet (490 rows, incl. freshly imported seed articles — a gap found while testing). No policy merged. |
| 450 generic steps / overdue dates | New actions **Revise** (real steps + optional review date) and **Set review date**; real steps clear the "generic" flag automatically; overdue policies cannot be approved without a reviewer-supplied future date. Nothing generated. |
| 201 suspicious mappings | **Investigated, none changed:** across 67 texts the source labels point to one scenario for only 7, and the text-based candidate agrees with the source majority in 3 of 14 — no independent evidence. They stay in review. |
| Evaluation dataset | `evaluation/human_reviews.csv` is the only way a label becomes `human_verified` (named reviewer, date, note, valid label; invalid rows reported and ignored). Added **53 AI-authored questions** (every seed article exercised) and **28 negative controls** — all explicitly unverified. |
| 40 seed articles | Not treated as approved: imported as PENDING_REVIEW; demo publication is labelled; **answers drawn from unreviewed content carry a visible note** and `"reviewed": false`; `seed_article_review.csv` lists the concrete facts to verify (18 of 40 state some). |
| Admin pages / forms / permissions | Tested end to end incl. category-restricted admins, hostile input, XSS, and the real JavaScript in jsdom (7 checks; I mutation-tested them: deliberate bugs were caught). |

## 3. Part B — NOVA evaluation and the threshold decision
End to end (router → retrieval → decision → answer/ticket) in throw-away databases; per-question rows in `kb/nova_eval_details.csv`.
| Set (labels) | n | accuracy | answer precision / recall | unnecessary tickets | missed tickets |
|---|---:|---:|---|---:|---:|
| Dataset questions, all 450 dataset policies live (rule-derived "reliable") | 74 | 0.743 | 0.906 / 0.674 | 10 | 2 of 10 |
| …held-out TEST split only | 11 | 0.636 | – | 1 | 0 |
| AI-authored, demo KB of 40 seed articles (unverified) | 53 | 0.698 | 0.963 / 0.684 | 10 | 0 of 6 |
| **Unanswerable negative controls wrongly answered** — demo KB / dataset KB | 28 | **0 / 2** | – | – | – |
| Dataset questions with the conflict safeguard on (the default until groups are resolved) | 74 | 0.378 | no answers, by design | 40 | 0 |

* **Threshold:** a first sweep (without negative controls) said lowering `answer_threshold` 0.35 → 0.20 was justified (+13 points) and I applied it. Adding 28 negative controls showed that setting
  **answers 11 of 28 (demo KB) / 6 of 28 (dataset KB) questions no policy covers**, citing a policy — a fabrication. I **reverted it**; the decision rule now refuses any candidate that answers more negatives than
  the current setting (0.15–0.30 are all blocked). **Shipped value: 0.35, unchanged** (`tuned_params.json` is byte-identical to Phase 2). A tie-break was also added after the first sweep; both are disclosed in the report.
* **One justified change kept:** NOVA's "status follow-up" detector now recognises "Has anyone looked into the incident I reported?" / "Has my request been approved?" while leaving how-to questions alone (correct tickets 7 → 8 of 10, no new wrong answers).
* The real headroom is relevance evidence (false answers can score as high as true ones), not the threshold: recommended next step, **not implemented**. Labels are unverified and samples small — treat figures as indicative.

## 4. Part B — reliability, security, performance, monitoring
* **Reliable RAG:** only PUBLISHED versions are quoted, with policy id/title/category/version/`reviewed`; conflicts, unknown questions, **retrieval/router failures** and unexpected errors end in a ticket or a clean 503 with an explicit "cannot confirm from approved policies" message. *Gap found and fixed:* the router is built on the index, so an index failure used to escape as an error.
* **Security (all covered by tests):** every route denies anonymous users unless on an explicit public list (10 routes, hand-reviewed); employees denied on every admin route; unauthorised-publishing matrix (employee and category-restricted admin: no state change, no audit trace).
  **Six defects found and fixed:** non-text chat messages / conversation ids (500), non-object JSON bodies (500 across the API), non-string dates (500), **NUL characters (500 on PostgreSQL only; fixed centrally)**, internal `KeyError`s misreported as "conversation not found", negative `limit` (PostgreSQL error).
  Plus a log-redaction layer (passwords, keys, bearer tokens, even in tracebacks; my own first version leaked a bearer token and my check caught it) and failure records that never contain the question.
* **Performance (`benchmark.json`, 490 policies, SQLite, this machine):** warm answer p50 24 ms / p95 34 ms; fingerprint check 1.2 ms; index rebuild after a publication ≈0.7 s; cold first answer ≈1.9 s (now warmed by `run.py`).
  **N+1 fixed:** `list_groups` 450 → 1 SQL statement, `export_worksheet` 1,019 → 5, `group_detail` 460 → 6 (guarded by tests that count statements). Repeat import adds no rows.
* **Also found:** Settings → System always showed a "Semantic retrieval" error (wrong call signature) — now reports the real layer; **GloVe is not implemented anywhere** though documented and downloaded (128 MB) — default made truthful (`lsa`), download removed from setup.
* **Monitoring:** operations card on `/admin/knowledge-quality` + `GET /api/admin/ops`: volumes by outcome, tickets from NOVA / from conflicts, failures (error type only), latency p95, top unanswered questions (scrubbed, merged, no identities, honours conversation deletion), review status.

## 5. Test results (actually run, final tree)
| Run | Result |
|---|---|
| **Full suite, SQLite** | **286 passed, 0 failed, 0 skipped, 0 errors** (211 from earlier phases + 75 new) |
| **Full suite, PostgreSQL 16.15** (`INTRA_TEST_POSTGRES_URL`) | **286 passed, 0 failed** |
| jsdom tests of the real admin JavaScript | included above (needs Node + `npm install` in `tests/js`, skipped otherwise) |
| Migrations 0001→0003 | fresh SQLite and fresh PostgreSQL; no new migration in Phases 2–3 |
| Imports | first run 450 policies + 40 seeds + 1,739 flags; repeat run 0 new / 450 skipped / 0 drift — identical on **both** databases (`reports/kb/import_result_*.json`) |
Failures fixed along the way (not hidden): a test of mine hard-coded the overdue count (changes daily); a PostgreSQL-only failure (NUL characters); and runs interrupted by the sandbox resets.
**Not tested:** `scripts/migrate_sqlite_to_postgres.py`; sentence-transformers and LLM providers; concurrent users / multi-worker index freshness; HTTPS/secure cookies; any real browser (Selenium/Playwright); PostgreSQL other than 16.15 on localhost.

## 6. Human decisions still required
1. May any synthetic content (all 450 policies) be treated as company policy? 2. One decision per conflict group (68) + the 7 candidate pairs (11 policies). 3. Real steps (450) and next review dates (376 today, growing).
4. Label the 201 unresolved mapping rows (67 texts) and the 103 evaluation questions; verify or replace the AI-authored and negative-control questions. 5. Verify or retire the 40 seed articles (18 state concrete facts).
6. Decide whether to invest in a relevance-evidence check before NOVA answers. 7. Add rate limiting before exposing the chat endpoint beyond a trusted network.
