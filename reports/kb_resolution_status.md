# Knowledge-base resolution status (after Phase 3)

*Generated 2026-11-23 by `python -m scripts.kb_quality audit`. Every figure is computed from the supplied files or from the evaluation run; nothing is typed in by hand. "Resolved" means code, data or a test demonstrates it; anything that needs real company knowledge is listed as **human decision** and is never guessed. Counts that depend on today's date (overdue reviews) grow every day.*

## Corrections to earlier reports

* **Generic steps: 450 policies, not 181** (Phase 1 used too narrow a pattern).
* **Overdue review dates: 376 as of 2026-11-23** (it was 356 on 2026-10-20; a review date passes every few days, so this number only grows).
* **Threshold:** an interim sweep without negative controls suggested lowering `answer_threshold` to 0.20; adding 28 negative-control questions showed that would make NOVA answer up to 11 unanswerable questions, so the change was **reverted** and the threshold stays 0.35 (details in `nova_evaluation.md`).

## Status of each item

| # | Item | Status | Evidence | Remaining — **human decision** |
|---|---|---|---|---|
| 1a | 68 conflicting groups (449 policies) | **Workflow complete; decisions not automatable** | flags + guards + side-by-side admin screen + spreadsheet export/import with dry run; NOVA tickets instead of answering | 68 groups: the policy owners choose |
| 1b | Exact duplicates | **Done: none exist** | 0 exact-duplicate groups; auto-linking verified on injected data | — |
| 1c | 7 candidate-equivalent pairs (11 policies) | **Flagged, shown in the worksheet and group page, never merged** | CANDIDATE_EQUIVALENT flags | owners confirm each pair, then reject/archive one |
| 2a | Generic steps (450) | **Tooling complete; content needs the owner** | Revise (UI, API, worksheet) with real steps; real steps clear the flag automatically at approval | real steps for 450 policies |
| 2b | Overdue reviews (376) | **Tooling complete; dates need the owner** | `Set review date` action + required date at approval; no date is generated | a date for each policy |
| 3a | Positive mappings on ticket_required | **Resolved (101 of 101)** | answer-policy label withdrawn in the derived set | — |
| 3b | Answerable queries without a policy | **Resolved (4 of 4)** | status follow-ups → ticket by rule | — |
| 3c | Suspect mappings (249) | **Investigated: 48 of 249 resolved, 201 stay open** | across 67 texts the source labels point to one scenario for only 7, and the text-based candidate agrees with the source majority in 3 of 14: no independent evidence, so nothing was changed | a person labels the 67 texts |
| 4a | Repeated texts | **Resolved** | 550 rows → 149 questions | — |
| 4b | Conflicting expected outcomes | **Partly** | tiers {'reliable': 74, 'quarantined': 52, 'provisional': 23}; human-verified: 0 | 103 questions in `evaluation/human_reviews_template.csv` (fill `human_reviews.csv`; only complete rows count) |
| 4c | More varied questions | **Added, clearly unverified** | 53 AI-authored questions (every seed article covered) + 28 negative controls; `human_verified` = False | a person verifies or replaces them |
| 5 | 40 seed articles | **Not treated as approved** | import as PENDING_REVIEW; demo publication is labelled; answers carry an "unreviewed" note; `seed_article_review.csv` lists the facts to verify (18 of 40 state concrete facts) | the owner confirms each article |
| 6 | Admin workflow | **Done and tested** | pages, API, permissions, validation, XSS, jsdom tests of the real JavaScript | — |
| 7 | Verification | **Done** | see PHASE3_SUMMARY.md | — |
| B1 | NOVA evaluation | **Done; threshold unchanged** | dataset reliable questions: accuracy 0.743, unanswerable questions wrongly answered 2/28 (dataset KB), 0/28 (demo KB); with unresolved conflicts the dataset accuracy is 0.378 (tickets by design) | labels are unverified; more/verified questions would sharpen the numbers |
| B2 | Reliable RAG | **Done** | answers only from PUBLISHED versions with id/version/reviewed flag; conflicts, retrieval failures and unknown questions → ticket with an explicit "cannot confirm" message | — |
| B3 | End-to-end journeys | **Done** | employee (login → search → answer → ticket → status → feedback) and admin (flags → revise → approve/reject → group closes → reports) tests | — |
| B4 | Security | **Reviewed; 6 defects fixed** | route sweep, publishing matrix, hostile input, XSS, secrets/log tests | rate limiting not implemented |
| B5 | Performance | **Measured; N+1 fixed** | list_groups 450→1 SQL statements, export_worksheet 1,019→5; warm answers p50 ≈25 ms | cold start ≈2 s per process (warm-up in run.py) |
| B6 | Monitoring | **Done** | operations card + `/api/admin/ops`, failure audit events, log redaction | — |

## Decisions that still need a person

1. Whether synthetic content (450 policies) may be treated as company policy at all.
2. One decision per conflict group (68) and confirmation of the 7 candidate pairs.
3. Real steps for 450 policies and next review dates for 376.
4. 103 evaluation questions and the 201 unresolved mapping rows (67 texts).
5. Verify or retire the 40 seed articles (start with the 18 that state concrete facts).
6. Verify the AI-authored and negative-control questions before quoting accuracy figures.
