# Manual testing checklist

Automated tests cover the logic; this checklist covers what only a person in a browser can judge (layout, wording, flow).
Start with a clean database: `alembic upgrade head && python -m scripts.setup --demo && python run.py` (demo = the 40 labelled seed articles live).
Temporary passwords are in `instance/initial_credentials.csv`; each account must choose a new password at first sign-in.

## A. Employee portal
- [ ] Sign in with a wrong password 6 times → account locks (message, no hint which part was wrong). Sign in correctly → forced to choose a new password.
- [ ] Dashboard loads; sidebar links all open a page (no 404/500). Sign out → protected pages redirect to login.
- [ ] Knowledge base page: search "password" → results; open an article → no internal notes, review flags or reviewer names are shown.
- [ ] Profile popup shows your own details only.

## B. NOVA chat and RAG
- [ ] Ask "How do I reset my password?" → an answer **with a source** (policy id, title, version) and the *"not reviewed as approved company policy"* note (demo content).
- [ ] Ask "What is the weather today?" / "who won the match" → NOVA declines or raises a ticket, **never** quotes a policy.
- [ ] Ask something vague ("it's not working") → NOVA asks you to clarify.
- [ ] Ask "Has anyone looked into the incident I reported?" → a ticket/status route, not a knowledge-base answer.
- [ ] Ask "Please raise a ticket for my broken monitor" → a ticket is created and its number is shown.
- [ ] Conversation history lists the chat; rename and delete work; a deleted question no longer appears in the admin "unanswered questions" list.
- [ ] (Staging only) With the retrieval index broken NOVA still answers with a ticket, not an error page.

## C. Tickets and feedback
- [ ] New ticket appears under *My tickets* with priority, SLA and an assigned admin; a notification arrived.
- [ ] Admin moves it *In Progress → Resolved* with a note; the employee sees the status and a feedback request.
- [ ] Employee submits feedback once (second attempt refused). The assigned admin sees it **without** the employee's identity.
- [ ] A different employee cannot open the first employee's ticket (even by editing the URL).

## D. Admin portal — knowledge quality (`/admin/knowledge-quality`)
- [ ] The *NOVA operations* card shows counts that move after you chat; "most frequent unanswered questions" shows scrubbed text (no emails/numbers).
- [ ] Open a conflict group → members are side by side; differing fields are listed.
- [ ] Try *Approve & publish* with no note → clear error, nothing changes. With a note on a synthetic policy → asks for the confirmation tick.
- [ ] Publish one member; try a second → refused with the conflict message. Reject the others → the group closes itself and disappears from the list.
- [ ] *Revise* with real steps and a review date → a new version awaiting review; approving it needs no "generic steps" tick.
- [ ] *Set review date* on an overdue policy → the overdue flag closes. A past date is refused.
- [ ] *Record review* on a demo-published seed article → the "not reviewed" note disappears from NOVA's next answer about it. *Withdraw* → NOVA stops quoting it.
- [ ] *Other flags*: filter by type, Resolve/Dismiss with a note.
- [ ] Sign in as an admin who may not review a category → actions on that category are refused (403) and the policy is unchanged.
- [ ] Sign in as an employee and open `/admin/knowledge-quality` → access denied.

## E. Bulk review by spreadsheet
- [ ] `python -m scripts.kb_quality export-worksheet` → a CSV with one row per policy needing a decision.
- [ ] Fill two rows (one valid, one with a too-short note) → `import-decisions` dry run reports the bad row with its line number and changes nothing.
- [ ] Re-run with `--apply` → a backup file appears in `instance/backups/`; the valid row is applied.

## F. Operations
- [ ] `python -m scripts.evaluate_nova --no-sweep` completes and writes `reports/nova_evaluation.md`; the negative-control row shows 0 answered on the demo KB.
- [ ] `python -m scripts.benchmark` completes; warm answers are tens of milliseconds.
- [ ] Settings → System shows *Semantic retrieval: ok (TF-IDF + LSA)* — not an error.
- [ ] Search the application log for your test password and any API key → not found.
