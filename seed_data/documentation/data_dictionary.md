# INTRA/NOVA Synthetic Dataset — Data Dictionary

**SYNTHETIC / DEMONSTRATION DATA ONLY.** All records were generated for testing and development of the INTRA employee support system prototype. No real employees, real company policies, or real company data are represented.


## employees.csv / employees.xlsx

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| employee_id | string | Unique identifier for the employee (format EMPnnnn) | Required | Unique, pattern EMP#### | EMP0001 | Referenced by manager_id, administrators, tickets, queries, conversations |
| first_name | string | Employee's first name (synthetic) | Required | Free text | Aditi | - |
| last_name | string | Employee's last name (synthetic) | Required | Free text | Sharma | - |
| full_name | string | Concatenation of first and last name | Required | Free text | Aditi Sharma | - |
| gender | string | Self-identified gender (synthetic) | Required | Male, Female, Other | Female | - |
| designation | string | Job title / seniority level | Required | Intern, Associate, Senior Associate, Team Lead, Manager, Senior Manager, Director, Vice President | Team Lead | - |
| department | string | Department the employee belongs to | Required | See department list in README | Engineering | Used to group teams and route tickets |
| team | string | Sub-team within the department | Required | Free text, department-specific | Backend | - |
| work_location | string | Primary office or remote location | Required | Fixed list of office/remote locations | Bengaluru Office | - |
| company_email | string | Fictional company email address | Required | Unique, ends in @intra-nova-demo.com | aditi.sharma@intra-nova-demo.com | - |
| phone_number | string | Clearly synthetic phone number | Required | Pattern +91-9XX-XXX-#### | +91-9XX-XXX-4821 | - |
| date_of_joining | date (ISO 8601) | Date the employee joined the company | Required | 2015-01-01 to 2026-09-23 | 2021-03-14 | - |
| employment_status | string | Current employment status | Required | active, on_leave, resigned, terminated | active | - |
| manager_id | string | employee_id of the employee's manager | Optional (blank for top-level roles) | Must reference a valid employee_id or be blank | EMP0007 | Self-referencing FK to employees.employee_id |
| account_role | string | System account role | Required | employee, admin | admin | Rows with 'admin' correspond 1:1 with specialized_admins.csv |
| account_status | string | Current login/account status | Required | active, inactive, suspended | active | - |
| admin_specialization | string | Administrator specialization (only for account_role=admin) | Optional | Hardware, Software, Network, Cybersecurity, Access Management, HR Support, Finance/Procurement, Facilities, or blank | Cybersecurity | - |
| created_at | datetime (ISO 8601) | Timestamp the account record was created | Required | Valid ISO datetime | 2021-03-14T09:00:00 | - |

## company_policies.csv / company_policies.xlsx

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| policy_id | string | Unique identifier for the KB article (format POLnnnn) | Required | Unique, pattern POL#### | POL0001 | Referenced by queries.expected_policy_id, query_policy_mapping.policy_id |
| title | string | Article title | Required | Free text | How to reset password and account access | - |
| category | string | Top-level support category (one of the 17 required categories) | Required | Fixed list of 17 categories | Password and account access | - |
| subcategory | string | Specific sub-topic within the category | Required | Free text, category-specific | Password reset | - |
| department_owner | string | Internal department responsible for the article's content | Required | One of the employee departments | IT Support | - |
| keywords | string | Comma-separated search keywords | Required | Free text | password, access, reset, it | - |
| policy_summary | string | One-sentence synthetic summary | Required | Free text | - | - |
| policy_text | string | Full synthetic article body (marked SYNTHETIC/DEMO) | Required | Free text | - | - |
| short_answer | string | Short direct answer for chat responses | Required | Free text | - | - |
| detailed_solution_steps | string | Pipe-separated ordered resolution steps | Required | Free text, '\|' delimited | Step 1: ... \| Step 2: ... | - |
| prerequisites | string | Conditions required before following the article | Optional | Free text or 'None' | Valid employee login credentials | - |
| escalation_conditions | string | When to escalate beyond self-service | Required | Free text | - | - |
| priority | string | Default priority if this article results in a ticket | Required | Low, Medium, High, Critical | Medium | - |
| applicable_roles | string | Which employee roles the article applies to | Required | Free text | All Employees | - |
| source_type | string | Internal team credited as the source | Required | Fixed list of internal teams | IT Helpdesk Team | - |
| version | string | Article version number | Required | Pattern vMAJOR.MINOR | v1.2 | - |
| effective_from | date (ISO 8601) | Date the article became effective | Required | 2023-01-01 to 2026-09-23 | 2024-05-10 | - |
| review_date | date (ISO 8601) | Next scheduled review date | Required | After effective_from | 2025-05-10 | - |
| status | string | Review/publication status | Required | draft, pending_review (never 'approved' in this synthetic set) | draft | - |
| created_at | datetime (ISO 8601) | Record creation timestamp | Required | Before effective_from | 2024-04-20T10:00:00 | - |

## employee_queries.csv / .xlsx, training.csv, validation.csv, testing.csv

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| query_id | string | Unique identifier for the query (format QRYnnnn) | Required | Unique, pattern QRY#### | QRY0001 | Referenced by query_policy_mapping.query_id, conversations |
| employee_id | string | Employee who submitted the query | Required | Must reference a valid employee_id | EMP0042 | FK to employees.employee_id |
| query_text | string | Raw query text as 'typed' by the employee | Required | Free text (may include typos, slang) | my leptop is not chargin properly | - |
| normalized_query | string | Lowercased, spelling-corrected version of query_text | Required | Free text | my laptop is not charging properly | - |
| intent | string | Underlying intent label | Required | Free text intent tag, or 'unclear' / 'out_of_scope' | hardware_issue | - |
| category | string | Matched support category, or Unclassified/Unsupported | Required | 17 categories + Unclassified + Unsupported | Hardware and laptop support | - |
| subcategory | string | Reserved for future subcategory tagging | Optional | Currently blank in this synthetic set | - | - |
| expected_policy_id | string | Ground-truth policy_id this query should match, if any | Optional | Valid policy_id or blank | POL0001 | FK to company_policies.policy_id |
| expected_answer_type | string | Expected system response type | Required | direct_answer, step_by_step_guide, clarification_needed, ticket_required, unsupported | step_by_step_guide | - |
| difficulty | string | Subjective difficulty of answering the query | Required | easy, medium, hard | medium | - |
| language_style | string | Style/phrasing category of the query | Required | formal, informal, typo, short, followup, ambiguous, out_of_scope | typo | - |
| expected_ticket_required | boolean | Whether this query is expected to require a support ticket | Required | True, False | False | - |
| created_at | datetime (ISO 8601) | Timestamp the query was 'submitted' | Required | Valid ISO datetime in 2025-2026 | 2026-02-11T14:30:00 | - |

## query_policy_mapping.csv

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| mapping_id | string | Unique identifier for the mapping row (format MAPnnnnn) | Required | Unique, pattern MAP##### | MAP00001 | - |
| query_id | string | Query being mapped | Required | Must reference a valid query_id | QRY0001 | FK to employee_queries.query_id |
| policy_id | string | Policy being mapped (positive or hard-negative) | Required | Must reference a valid policy_id | POL0001 | FK to company_policies.policy_id |
| relevance_label | integer | 1 = relevant match, 0 = hard negative / irrelevant | Required | 0 or 1 | 1 | - |
| intent_label | string | Intent label copied from the source query | Required | Free text | hardware_issue | - |
| expected_route | string | Team the query/policy pair should route to | Required | Fixed list of internal teams | IT Helpdesk | - |
| confidence_category | string | Expected model confidence bucket | Required | high, medium, low | high | - |

## specialized_admins.csv

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| admin_id | string | Unique identifier for the administrator (format ADMnnnn) | Required | Unique, pattern ADM#### | ADM0001 | Referenced by tickets.assigned_admin_id, knowledge_candidates.reviewer_id |
| employee_id | string | Underlying employee record for this administrator | Required | Must reference a valid employee_id with account_role=admin | EMP0105 | FK to employees.employee_id |
| admin_name | string | Administrator's full name (copied from employee record) | Required | Free text | Rohan Verma | - |
| specialization | string | Support specialization area | Required | Hardware, Software, Network, Cybersecurity, Access Management, HR Support, Finance/Procurement, Facilities | Network | - |
| department | string | Department the administrator sits in | Required | One of the employee departments | IT Support | - |
| supported_categories | string | Comma-separated KB categories this admin handles | Required | Free text list of categories | Network and connectivity | - |
| availability_status | string | Current availability | Required | Available, Busy, On Leave, Offline | Available | - |
| workload_limit | integer | Max concurrent tickets this admin can handle | Required | 10-30 | 20 | - |
| created_at | datetime (ISO 8601) | Timestamp the admin record was created | Required | Valid ISO datetime | 2022-07-01T00:00:00 | - |

## demonstration_tickets.csv

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| ticket_id | string | Unique identifier for the ticket (format TKTnnnn) | Required | Unique, pattern TKT#### | TKT0001 | Referenced by knowledge_candidates.source_ticket_id |
| creator_employee_id | string | Employee who raised the ticket | Required | Must reference a valid employee_id | EMP0210 | FK to employees.employee_id |
| category | string | Support category of the ticket | Required | One of the 17 categories | Network and connectivity | - |
| subcategory | string | Specific issue type | Required | Free text | Wi-Fi keeps disconnecting | - |
| title | string | Short ticket title | Required | Free text | Wi-Fi keeps disconnecting | - |
| description | string | Full synthetic ticket description | Required | Free text, marked SYNTHETIC | - | - |
| priority | string | Ticket priority | Required | Low, Medium, High, Critical | Medium | - |
| assigned_admin_id | string | Administrator assigned to the ticket | Required | Must reference a valid admin_id | ADM0012 | FK to specialized_admins.admin_id |
| status | string | Current ticket status | Required | Open, In Progress, Resolved, Closed, Reopened | Resolved | - |
| created_at | datetime (ISO 8601) | Timestamp the ticket was created | Required | Valid ISO datetime in 2026 | 2026-03-02T11:15:00 | - |
| assigned_at | datetime (ISO 8601) | Timestamp the ticket was assigned | Optional | Blank if status=Open, else >= created_at | 2026-03-02T11:40:00 | - |
| resolved_at | datetime (ISO 8601) | Timestamp the ticket was resolved | Optional | Blank unless Resolved/Closed/Reopened; >= assigned_at | 2026-03-02T15:00:00 | - |
| resolution_text | string | Synthetic resolution note | Optional | Free text, blank if unresolved | - | - |
| time_taken_minutes | integer | Minutes between created_at and resolved_at | Optional | Positive integer, blank if unresolved | 225 | - |
| sla_deadline | datetime (ISO 8601) | SLA deadline based on priority | Required | created_at + SLA window for priority | 2026-03-02T23:15:00 | - |
| overdue_status | string | Whether the ticket breached its SLA | Required | On Time, Overdue, N/A | On Time | - |
| feedback_status | string | Employee feedback status | Required | Not Requested, Pending, Submitted - Satisfied, Submitted - Unsatisfied | Submitted - Satisfied | - |

## ticket_knowledge_candidates.csv

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| candidate_id | string | Unique identifier for the candidate article (format CANDnnnn) | Required | Unique, pattern CAND#### | CAND0001 | - |
| source_ticket_id | string | Resolved ticket this candidate was derived from | Required | Must reference a valid, Resolved/Closed ticket_id | TKT0007 | FK to demonstration_tickets.ticket_id |
| proposed_title | string | Proposed KB article title | Required | Free text | How to resolve: Wi-Fi keeps disconnecting | - |
| sanitized_problem | string | Problem description with identifying details removed | Required | Free text, marked SYNTHETIC | - | - |
| proposed_solution | string | Proposed solution text, derived from the ticket's resolution | Required | Free text | - | - |
| category | string | Support category | Required | One of the 17 categories | Network and connectivity | - |
| privacy_check_status | string | Result of automated privacy review | Required | passed, flagged_for_review | passed | - |
| quality_check_status | string | Result of automated quality review | Required | passed, needs_revision | passed | - |
| approval_status | string | Human approval status (always pending in this synthetic set) | Required | pending_review (never auto-approved) | pending_review | - |
| reviewer_id | string | Administrator assigned to review, if any | Optional | Valid admin_id or blank | ADM0003 | FK to specialized_admins.admin_id |
| reviewed_at | datetime (ISO 8601) | Timestamp of review, if reviewed | Optional | Valid ISO datetime or blank | 2026-03-10T09:00:00 | - |

## conversations.json / conversations.jsonl

| Field | Data Type | Description | Required/Optional | Allowed Values | Example | Relationships |
|---|---|---|---|---|---|---|
| conversation_id | string | Unique identifier for the conversation (format CONVnnnn) | Required | Unique, pattern CONV#### | CONV0001 | - |
| employee_id | string | Employee participating in the conversation | Required | Must reference a valid employee_id | EMP0088 | FK to employees.employee_id |
| message_id | string | Unique identifier for the message within the conversation | Required | Pattern CONVnnnn-MSGnn | CONV0001-MSG01 | - |
| sender_type | string | Who sent the message | Required | employee, nova | employee | - |
| message_text | string | Message content | Required | Free text | - | - |
| retrieved_policy_ids | array of string | KB policy_ids retrieved by NOVA for this message | Optional | List of valid policy_ids, empty for employee messages | ["POL0001"] | FK to company_policies.policy_id |
| confidence_score | float | NOVA's confidence in its response (0-1) | Optional | 0.0 to 1.0, null for employee messages | 0.87 | - |
| response_type | string | Type of NOVA response | Optional | direct_answer, step_by_step_guide, clarification_request, ticket_created, acknowledgement, unsupported; null for employee messages | direct_answer | - |
| ticket_id | string | Ticket created as a result of this message, if any | Optional | Valid ticket_id or null | TKT0014 | FK to demonstration_tickets.ticket_id |
| created_at | datetime (ISO 8601) | Timestamp the message was sent | Required | Valid ISO datetime | 2026-02-11T14:31:00 | - |
| deleted_at | datetime (ISO 8601) or null | Timestamp the message was soft-deleted, if applicable | Optional | Valid ISO datetime or null | null | - |