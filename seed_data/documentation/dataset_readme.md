# INTRA_SYNTHETIC_DATASETS — README

**Status: SYNTHETIC / DEMONSTRATION DATA ONLY.** Every file in this package was
generated programmatically for testing and development of the INTRA (AI
Employee Support Decision System) / NOVA prototype. Nothing here represents a
real employee, a real approved company policy, or real company data. No
existing project source code, routes, models, or application logic were
inspected or modified to produce this package — these are standalone dataset
files only.

## Generation details

- Random seed: `42` (fixed, for reproducibility across all generation scripts)
- Encoding: UTF-8 throughout
- Generated: 2026-09-23

## Folder structure and record counts

| Folder | File(s) | Records |
|---|---|---|
| `employees/` | `employees.csv`, `employees.xlsx` | 750 |
| `knowledge_base/` | `company_policies.csv`, `company_policies.xlsx` | 450 |
| `queries/` | `employee_queries.csv`, `employee_queries.xlsx` | 550 |
| `queries/` | `query_policy_mapping.csv` | 985 (435 positive / 550 hard-negative) |
| `queries/` | `training.csv` | 385 |
| `queries/` | `validation.csv` | 85 |
| `queries/` | `testing.csv` | 80 |
| `administrators/` | `specialized_admins.csv` | 40 |
| `tickets/` | `demonstration_tickets.csv` | 50 |
| `conversations/` | `conversations.json`, `conversations.jsonl` | 30 conversations / 89 messages |
| `knowledge_candidates/` | `ticket_knowledge_candidates.csv` | 30 |
| `documentation/` | `data_dictionary.md`, `data_dictionary.xlsx`, `dataset_readme.md` | — |
| `validation/` | `validate_datasets.py`, `validation_report.txt` | — |

The train/validation/test split (70/15/15 by target, adjusted to whole
records) is grouped by `normalized_query` text so that queries sharing the
same underlying phrasing never appear in more than one split — this avoids
near-duplicate leakage between training and testing.

## Key relationships (foreign keys)

- `employees.manager_id` → `employees.employee_id` (self-referencing, optional for top-level roles)
- `employees.account_role = 'admin'` rows correspond 1:1 with `specialized_admins.employee_id`
- `employee_queries.employee_id` → `employees.employee_id`
- `employee_queries.expected_policy_id` → `company_policies.policy_id` (optional)
- `query_policy_mapping.query_id` → `employee_queries.query_id`
- `query_policy_mapping.policy_id` → `company_policies.policy_id`
- `specialized_admins.employee_id` → `employees.employee_id`
- `demonstration_tickets.creator_employee_id` → `employees.employee_id`
- `demonstration_tickets.assigned_admin_id` → `specialized_admins.admin_id`
- `ticket_knowledge_candidates.source_ticket_id` → `demonstration_tickets.ticket_id`
- `ticket_knowledge_candidates.reviewer_id` → `specialized_admins.admin_id` (optional)
- `conversations.jsonl` messages reference `employee_id`, `retrieved_policy_ids`, and `ticket_id`

See `documentation/data_dictionary.md` (or `.xlsx`) for the full field-by-field
specification of every dataset.

## Deliberate data-quality characteristics

- **Knowledge base articles** (`company_policies.csv`) are all set to `draft`
  or `pending_review` status — none are pre-approved, since this is
  demonstration content, not real company policy.
- **Employee queries** intentionally include formal phrasing, informal/slang
  phrasing, typos, very short queries, follow-up questions, ambiguous
  queries with no clear category, and out-of-scope/unsupported questions —
  not every query maps to an existing policy.
- **Query–policy mapping** includes hard-negative examples (a wrong policy
  from the same category as the correct one) in addition to true positive
  matches, for training/evaluating a retrieval or classification model.
- **Knowledge candidates** (`ticket_knowledge_candidates.csv`) are all
  `pending_review` — none are auto-approved, reflecting a human-in-the-loop
  review requirement.
- **Tickets** cover a mix of statuses (Open, In Progress, Resolved, Closed,
  Reopened), priorities, and SLA outcomes (on-time and overdue).

## How to validate

```bash
cd validation
python3 validate_datasets.py
```

The script checks only the files in this package (duplicate IDs, missing
required fields, invalid foreign keys, invalid/misordered dates, invalid
status values, empty text fields, near-duplicate queries across splits, and
record counts) and writes a pass/fail summary. It does not import or depend
on any external application. See `validation/validation_report.txt` for the
most recent run's output — validation was executed and passed with 0 errors
and 0 warnings at generation time.

## Limitations

- This is synthetic, templated data intended for functional/integration
  testing of NLP and routing logic — it is not a substitute for real
  historical support data when tuning a production model.
- Query phrasing is drawn from a fixed set of templates per category, so
  lexical diversity within a category is intentionally limited (this keeps
  the train/val/test split clean and duplicate-free, per the generation
  requirements).
- Free-text fields (policy text, ticket descriptions, resolutions) are
  formulaic synthetic prose, not written by real subject-matter experts.
