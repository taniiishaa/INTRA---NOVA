"""Dataset audit + import for INTRA.

Two sources:
  * seed_data/ (the supplied dataset bundle) -> ``import_dataset_bundle``
  * seed_data/knowledge_base/project_seed_policies.csv -> ``import_project_seed_policies``

Nothing in the supplied data is silently rewritten. Where the data is unusable as-is
(no passwords, nothing approved) the importer takes the *safest* option and reports it.
"""
from __future__ import annotations

import csv
import json
import os
import re
import secrets
import sqlite3
import string
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import func, select

from backend.auth.passwords import hash_password
from backend.knowledge import kb_quality as kq
from backend.knowledge import policy_service as ps
from backend.services.audit import audit
from database.models import (AdminProfile, AdminSpecialization, Conversation, Department, EmployeeProfile,
                             KnowledgeRetrievalLog, LabeledQuery, Message, Policy, PolicyCategory,
                             QueryPolicyMapping, Role, SLARule, Ticket, TicketAssignment,
                             TicketResolutionCandidate, TicketStatusHistory, User)

STATUS_MAP = {"draft": "DRAFT", "pending_review": "PENDING_REVIEW", "approved": "APPROVED",
              "published": "PUBLISHED", "archived": "ARCHIVED", "rejected": "REJECTED"}
SPLIT_FILES = {"TRAIN": "training.csv", "VALIDATION": "validation.csv", "TEST": "testing.csv"}
# Categories in the policy dataset that no admin lists in `supported_categories`.
# Routed to this specialization instead of being left unroutable (reported at import).
FALLBACK_SPECIALIZATION = {"Email and communication": "Software"}

SEED_CATEGORY_RULES = [  # (regex on title+keywords, category) - first match wins
    (r"password|login|locked|2fa|two-factor|portal", "Password and account access"),
    (r"wifi|network|internet|drive", "Network and connectivity"),
    (r"email|outlook|teams|signature", "Email and communication"),
    (r"printer|laptop|keyboard|mouse|screen|display|blue screen|bsod|overheat|performance|device", "Hardware and laptop support"),
    (r"leave|maternity|paternity|payroll|salary|resign|exit|performance review|profile", "HR support routing"),
    (r"remote work", "Remote work"),
    (r"software|install|excel|office|browser|onedrive|backup", "Software installation"),
    (r"asset", "Asset management"),
]
DEFAULT_SLA = [  # priority -> (response_min, resolution_min): taken from the supplied ticket dataset
    ("Critical", 30, 240), ("High", 60, 720), ("Medium", 240, 1440), ("Low", 480, 4320)]


# ================================================================== helpers
def _s(v):
    """NaN-safe string."""
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA else str(v).strip()


def _dt(v):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    try:
        t = pd.to_datetime(v)
    except Exception:
        return None
    return None if pd.isna(t) else t.to_pydatetime().replace(tzinfo=None)


def _d(v):
    t = _dt(v)
    return t.date() if t else None


def gen_password(n=14):
    """Random temporary password that always satisfies the password policy (letters + digits)."""
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(n))
        if any(c.isalpha() for c in pw) and any(c.isdigit() for c in pw):
            return pw


# ================================================================== audit
def audit_dataset_bundle(root: str | Path) -> dict:
    """Read-only integrity audit of INTRA_SYNTHETIC_DATASETS. Returns {"errors": [...], "warnings": [...], ...}."""
    root = Path(root)
    R = lambda p: pd.read_csv(root / p)
    emp, adm = R("employees/employees.csv"), R("administrators/specialized_admins.csv")
    pol, q = R("knowledge_base/company_policies.csv"), R("queries/employee_queries.csv")
    mp, tk = R("queries/query_policy_mapping.csv"), R("tickets/demonstration_tickets.csv")
    kc = R("knowledge_candidates/ticket_knowledge_candidates.csv")
    splits = {k: R(f"queries/{v}") for k, v in SPLIT_FILES.items()}
    err, warn, info = [], [], {}

    def check(cond, msg, level=err):
        if not cond:
            level.append(msg)

    for name, df, col in [("employees", emp, "employee_id"), ("employee emails", emp, "company_email"),
                          ("admins", adm, "admin_id"), ("policies", pol, "policy_id"),
                          ("queries", q, "query_id"), ("mappings", mp, "mapping_id"),
                          ("tickets", tk, "ticket_id"), ("candidates", kc, "candidate_id")]:
        check(not df[col].duplicated().any(), f"duplicate {name} ids")
    E, P, Q, A = set(emp.employee_id), set(pol.policy_id), set(q.query_id), set(adm.admin_id)
    check(emp.manager_id.dropna().isin(E).all(), "employees.manager_id has dangling references")
    check(adm.employee_id.isin(E).all(), "specialized_admins.employee_id not in employees")
    check(set(emp[emp.account_role == "admin"].employee_id) == set(adm.employee_id),
          "admin-role employees != specialized_admins.employee_id")
    check(q.employee_id.isin(E).all(), "queries.employee_id not in employees")
    check(q.expected_policy_id.dropna().isin(P).all(), "queries.expected_policy_id not in policies")
    check(mp.query_id.isin(Q).all() and mp.policy_id.isin(P).all(), "query_policy_mapping dangling FK")
    check(tk.creator_employee_id.isin(E).all(), "tickets.creator_employee_id not in employees")
    check(tk.assigned_admin_id.dropna().isin(A).all(), "tickets.assigned_admin_id not in admins")
    check(kc.source_ticket_id.isin(set(tk.ticket_id)).all(), "candidates.source_ticket_id not in tickets")
    check(kc.reviewer_id.dropna().isin(A).all(), "candidates.reviewer_id not in admins")
    ids = {k: set(v.query_id) for k, v in splits.items()}
    check(set().union(*ids.values()) == Q, "train+val+test != all queries")
    check(not (ids["TRAIN"] & ids["VALIDATION"] or ids["TRAIN"] & ids["TEST"] or ids["VALIDATION"] & ids["TEST"]),
          "query_id appears in more than one split (leakage)")
    norm = {k: set(v.normalized_query.str.lower()) for k, v in splits.items()}
    check(not (norm["TRAIN"] & norm["TEST"]), "normalized_query overlap TRAIN/TEST (leakage)")
    known_cats = set(pol.category) | {"Unclassified", "Unsupported"}
    check(set(q.category) <= known_cats, "query categories not in policy categories")
    check(set(pol.status) <= set(STATUS_MAP), "unknown policy status values")
    check(set(tk.category) <= set(pol.category), "ticket categories not in policy categories")

    # ---- findings that are not integrity errors but change how the data must be handled
    warn.append("employees.csv has NO password column: passwords must be generated (see import --password-mode)")
    if set(pol.status) <= {"draft", "pending_review"}:
        warn.append(f"all {len(pol)} policies are draft/pending_review: none are authoritative until reviewed/published")
    dup_text, dup_title = int(pol.policy_text.duplicated().sum()), int(pol.title.str.lower().duplicated().sum())
    if dup_text or dup_title:
        warn.append(f"{dup_text} of {len(pol)} policy_text values are exact duplicates and {dup_title} titles repeat (templated content)")
    supported = {c.strip() for s in adm.supported_categories for c in s.split(",")}
    unmapped = sorted(set(pol.category) - supported)
    if unmapped:
        warn.append(f"policy categories with no specialised admin: {unmapped} "
                    f"(fallback routing: {FALLBACK_SPECIALIZATION})")
    bad_login = emp[(emp.account_status == "active") & emp.employment_status.isin(["resigned", "terminated"])]
    if len(bad_login):
        warn.append(f"{len(bad_login)} employees have account_status=active but employment_status resigned/terminated "
                    "(login is denied for them)")
    unavailable = adm[adm.availability_status.isin(["On Leave", "Offline"])]
    if len(unavailable):
        warn.append(f"{len(unavailable)} admins are On Leave/Offline (excluded from routing)")
    dup_ph = int(emp.phone_number.duplicated().sum())
    if dup_ph:
        warn.append(f"{dup_ph} duplicate/masked phone numbers (synthetic placeholders; phone is not unique in the schema)")
    ans = q[q.expected_answer_type.isin(["direct_answer", "step_by_step_guide"]) & q.expected_policy_id.notna()]
    info.update({"counts": {"employees": len(emp), "admins": len(adm), "policies": len(pol), "queries": len(q),
                            "mappings": len(mp), "tickets": len(tk), "candidates": len(kc),
                            "train": len(splits["TRAIN"]), "validation": len(splits["VALIDATION"]),
                            "test": len(splits["TEST"])},
                 "answerable_queries": len(ans),
                 "distinct_expected_policies": int(q.expected_policy_id.nunique())})
    return {"errors": err, "warnings": warn, **info}


# ================================================================== reference data
def seed_reference_data(db):
    for name in ("employee", "admin"):
        if not db.scalar(select(Role).where(Role.name == name)):
            db.add(Role(name=name))
    db.flush()
    if not db.scalar(select(func.count(SLARule.id))):
        for prio, resp, res in DEFAULT_SLA:
            db.add(SLARule(name=f"Default {prio}", priority=prio, response_minutes=resp,
                           resolution_minutes=res, warning_pct=80,
                           escalate_after_minutes=max(30, res // 8)))
        db.add(SLARule(name="Fallback (any)", response_minutes=240, resolution_minutes=1440,
                       warning_pct=80, escalate_after_minutes=180))
    db.flush()


def _role(db, name):
    return db.scalar(select(Role).where(Role.name == name))


def _dept(db, name):
    name = _s(name)
    if not name:
        return None
    d = db.scalar(select(Department).where(Department.name == name))
    if d is None:
        d = Department(name=name)
        db.add(d)
        db.flush()
    return d


# ================================================================== dataset bundle
def import_dataset_bundle(db, root: str | Path, *, password_mode="random", default_password=None,
                          credentials_out: str | Path | None = None, with_demo_data=True,
                          allow_audit_errors=False, supervisors=("ADM0001",), publish_policies=False, apply_flags=True,
                          refresh_existing_credentials=False) -> dict:
    """Import the synthetic bundle. Idempotent for rows that already exist (matched by natural key).

    Nothing is published unless ``publish_policies`` (explicit demo convenience).  With ``apply_flags`` (default) the
    knowledge-base audit findings are recorded as review flags, so conflicting or synthetic policies cannot be
    published in bulk - not even by the demo option - and need an individual reviewer decision."""
    root = Path(root)
    report = audit_dataset_bundle(root)
    if report["errors"] and not allow_audit_errors:
        raise ValueError("Dataset audit failed:\n - " + "\n - ".join(report["errors"]))
    from backend.knowledge.kb_audit import audit_knowledge_base       # lazy: kb_audit imports this module's constants
    kb_report = audit_knowledge_base(root)
    kb_errors = [i for i in kb_report["issues"] if i["severity"] == "error"]
    if kb_errors and not allow_audit_errors:
        raise ValueError("Knowledge-base audit failed:\n - " + "\n - ".join(
            f"{i['check']}: {i['description']} ({i['count']} records, e.g. {i['record_ids'][:5]})" for i in kb_errors))
    if password_mode == "fixed":
        if os.getenv("APP_ENV") == "production":
            raise ValueError("fixed passwords are refused when APP_ENV=production")
        if not default_password or len(default_password) < 8:
            raise ValueError("--default-password (>=8 chars) required for fixed mode")
    stats = Counter()
    seed_reference_data(db)
    emp_role, adm_role = _role(db, "employee"), _role(db, "admin")
    R = lambda p: pd.read_csv(root / p, keep_default_na=False, na_values=[""])
    creds = []

    # ---- employees -> users + employee_profiles -------------------------------------------------
    emp = R("employees/employees.csv")
    existing = set(db.scalars(select(User.employee_code)))
    for r in emp.itertuples(index=False):
        if r.employee_id in existing:
            stats["employees_skipped_existing"] += 1
            if refresh_existing_credentials:
                u = db.scalar(select(User).where(User.employee_code == r.employee_id))
                if u:
                    pw = gen_password() if password_mode == "random" else default_password
                    u.password_hash = hash_password(pw)
                    u.must_change_password = True
                    u.failed_logins = 0
                    u.locked_until = None
                    if password_mode == "random":
                        creds.append((r.employee_id, pw))
            continue
        pw = gen_password() if password_mode == "random" else default_password
        u = User(employee_code=r.employee_id, email=_s(r.company_email).lower(),
                 password_hash=hash_password(pw), role=adm_role if r.account_role == "admin" else emp_role,
                 status=_s(r.account_status) or "active", must_change_password=True, source="dataset")
        u.profile = EmployeeProfile(
            first_name=_s(r.first_name), surname=_s(r.last_name), gender=_s(r.gender) or None,
            designation=_s(r.designation), department=_dept(db, r.department), team=_s(r.team) or None,
            work_location=_s(r.work_location) or None, phone=_s(r.phone_number),
            date_of_joining=_d(r.date_of_joining), employment_status=_s(r.employment_status) or None,
            avatar_type={"Male": "male", "Female": "female"}.get(_s(r.gender), "default"))
        db.add(u)
        if password_mode == "random":
            creds.append((r.employee_id, pw))
        stats["employees"] += 1
    db.flush()
    by_code = {u.employee_code: u for u in db.scalars(select(User)).unique()}
    for r in emp.itertuples(index=False):        # second pass: self-referencing manager FK
        if _s(r.manager_id) and r.employee_id in by_code and _s(r.manager_id) in by_code:
            by_code[r.employee_id].profile.manager_id = by_code[r.manager_id].id
    db.flush()

    # ---- admins -> admin_profiles + specializations + category routing map ----------------------
    adm = R("administrators/specialized_admins.csv")
    cat_spec = {}
    for r in adm.itertuples(index=False):
        for c in [c.strip() for c in _s(r.supported_categories).split(",") if c.strip()]:
            cat_spec[c] = r.specialization
    for r in adm.itertuples(index=False):
        u = by_code[r.employee_id]
        if u.admin_profile is None:
            u.admin_profile = AdminProfile(admin_code=r.admin_id, availability_status=r.availability_status,
                                           workload_limit=int(r.workload_limit))
            db.flush()
            db.add(AdminSpecialization(admin_id=u.admin_profile.id, specialization=r.specialization))
            stats["admins"] += 1
    db.flush()
    for code in supervisors:      # supervisors: see all tickets, reassign, bulk-publish, broadcast, reset admin accounts
        ap = db.scalar(select(AdminProfile).where(AdminProfile.admin_code == code))
        if ap is not None:
            ap.can_view_all = True
            stats["supervisors"] += 1

    # ---- policies -> categories, policies, policy_versions --------------------------------------
    pol = R("knowledge_base/company_policies.csv")
    have = set(db.scalars(select(Policy.policy_code)))
    cats = {}
    for name in sorted(pol.category.unique()):
        spec, src = cat_spec.get(name), "admin_dataset"
        if spec is None:
            spec, src = FALLBACK_SPECIALIZATION.get(name), "fallback_default"
        c = ps.get_or_create_category(db, name, spec, src)
        if c.specialization is None and spec:
            c.specialization, c.mapping_source = spec, src
        cats[name] = c
    existing = {p.policy_code: p for p in db.scalars(select(Policy)).unique()} if have else {}
    drift = []
    for r in pol.itertuples(index=False):
        if r.policy_id in have:
            stats["policies_skipped_existing"] += 1
            v = existing[r.policy_id].versions[-1] if existing[r.policy_id].versions else None
            if v is not None and any(_s(a) != _s(b) for a, b in (
                    (v.title, r.title), (v.content, r.policy_text), (v.short_answer, r.short_answer),
                    (v.solution_steps, r.detailed_solution_steps))):
                drift.append(r.policy_id)       # source changed after import: reported, NEVER overwritten
            continue
        ps.create_policy(
            db, policy_code=r.policy_id, category=cats[r.category], subcategory=_s(r.subcategory),
            department_owner=_s(r.department_owner), source_type=_s(r.source_type) or "dataset",
            status=STATUS_MAP[_s(r.status)], title=_s(r.title), summary=_s(r.policy_summary),
            content=_s(r.policy_text), short_answer=_s(r.short_answer),
            solution_steps=_s(r.detailed_solution_steps), prerequisites=_s(r.prerequisites),
            escalation_conditions=_s(r.escalation_conditions), keywords=_s(r.keywords),
            priority=_s(r.priority), applicable_roles=_s(r.applicable_roles),
            version_label=_s(r.version), source="dataset",
            effective_from=_d(r.effective_from), review_date=_d(r.review_date))
        stats["policies"] += 1
    db.flush()

    stats["policies_changed_in_source_not_applied"] = len(drift)
    stats["project_seed_policies"] = import_project_seed_policies(db, root)
    if apply_flags:
        if kq.schema_ready(db):
            fs = kq.apply_audit_flags(db, kb_report)
            stats["review_flags_created"] = fs["flags_created"]
        else:
            stats["review_flags_skipped_run_alembic_upgrade_head"] = 1
    if publish_policies:           # explicit demo/test convenience, audited; production = human review
        sup = db.scalar(select(User).join(AdminProfile, AdminProfile.user_id == User.id).where(AdminProfile.can_view_all.is_(True)))
        for p in db.scalars(select(Policy)).unique():
            v = p.versions[-1]
            if v.status in ("DRAFT", "PENDING_REVIEW") and sup is not None:
                if kq.has_open_blocking_flag(db, p):      # flagged conflict group: never auto-picked, even in demo mode
                    stats["policies_demo_publish_blocked_by_conflict"] += 1
                    continue
                ps.approve_and_publish(db, v, sup, "published by setup --demo (not human-reviewed)")
                stats["policies_published_demo"] += 1

    # ---- labelled queries (TRAIN / VALIDATION / TEST) + mappings --------------------------------
    if not db.scalar(select(func.count(LabeledQuery.id))):
        for split, fname in SPLIT_FILES.items():
            for r in R(f"queries/{fname}").itertuples(index=False):
                db.add(LabeledQuery(
                    query_code=r.query_id, split=split, employee_code=_s(r.employee_id) or None,
                    query_text=_s(r.query_text), intent=_s(r.intent) or None, category=_s(r.category) or None,
                    expected_policy_code=_s(r.expected_policy_id) or None,
                    expected_answer_type=_s(r.expected_answer_type),
                    expected_ticket_required=str(r.expected_ticket_required).strip().lower() == "true",
                    difficulty=_s(r.difficulty) or None, language_style=_s(r.language_style) or None))
                stats[f"queries_{split.lower()}"] += 1
        db.flush()
        for r in R("queries/query_policy_mapping.csv").itertuples(index=False):
            db.add(QueryPolicyMapping(mapping_code=r.mapping_id, query_code=r.query_id, policy_code=r.policy_id,
                                      relevance_label=int(r.relevance_label), expected_route=_s(r.expected_route),
                                      confidence_category=_s(r.confidence_category)))
            stats["query_policy_mappings"] += 1
        db.flush()

    # ---- demonstration tickets / conversations / knowledge candidates ---------------------------
    if with_demo_data:
        _import_demo_tickets(db, R, by_code, cats, stats)
        _import_demo_conversations(db, root, by_code, stats)
        _import_demo_candidates(db, R, by_code, stats)

    audit(db, "dataset.imported", None, "dataset", "INTRA_SYNTHETIC_DATASETS", dict(stats),
          actor_label="importer")
    db.flush()
    stats["credentials_written"] = len(creds)
    if creds and credentials_out:
        p = Path(credentials_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["sign_in_id", "portal", "employee_code", "temporary_password"])
            admin_codes = {a.user.employee_code: a.admin_code for a in db.scalars(select(AdminProfile)).unique()}
            for code, pw in creds:
                w.writerow([admin_codes.get(code, code), "admin" if code in admin_codes else "employee", code, pw])
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        stats["credentials_file"] = str(p)
    return {"audit": report, "imported": dict(stats), "policy_drift": drift,
            "kb_audit_summary": {k: kb_report["summary"][k] for k in
                                 ("policy_records", "records_flagged_for_review", "conflicting_scenario_groups",
                                  "exact_duplicate_record_groups")}}


def _import_demo_tickets(db, R, by_code, cats, stats):
    if db.scalar(select(func.count(Ticket.id)).where(Ticket.source == "dataset")):
        return
    admins = {a.admin_code: a for a in db.scalars(select(AdminProfile))}
    for r in R("tickets/demonstration_tickets.csv").itertuples(index=False):
        adm = admins.get(_s(r.assigned_admin_id))
        t = Ticket(ticket_code=r.ticket_id, creator_id=by_code[r.creator_employee_id].id,
                   category_id=cats[r.category].id, subcategory=_s(r.subcategory) or None,
                   title=_s(r.title), description=_s(r.description), priority=_s(r.priority),
                   status=_s(r.status), source="dataset", assigned_admin_id=adm.id if adm else None,
                   created_at=_dt(r.created_at), assigned_at=_dt(r.assigned_at), resolved_at=_dt(r.resolved_at),
                   resolution_text=_s(r.resolution_text) or None,
                   time_taken_minutes=None if pd.isna(r.time_taken_minutes) else float(r.time_taken_minutes),
                   sla_deadline=_dt(r.sla_deadline), feedback_status=_s(r.feedback_status) or "Not Requested",
                   sla_breached_at=_dt(r.sla_deadline) if _s(r.overdue_status) == "Overdue" else None)
        db.add(t)
        db.flush()
        db.add(TicketStatusHistory(ticket_id=t.id, old_status=None, new_status="Open", created_at=t.created_at,
                                   note="imported from demonstration_tickets.csv"))
        if adm:
            db.add(TicketAssignment(ticket_id=t.id, admin_id=adm.id, assigned_by="dataset", is_current=True,
                                    assigned_at=t.assigned_at or t.created_at, reason="from dataset"))
        stats["demo_tickets"] += 1
    db.flush()


def _import_demo_conversations(db, root, by_code, stats):
    if db.scalar(select(func.count(Conversation.id))):
        return
    convs = json.load(open(root / "conversations/conversations.json"))
    tickets = {t.ticket_code: t for t in db.scalars(select(Ticket))}
    for c in convs:
        user = by_code[c["employee_id"]]
        live = [m for m in c["messages"] if not m.get("deleted_at")]   # honour supplied deletions
        stats["demo_messages_skipped_deleted"] += len(c["messages"]) - len(live)
        if not live:
            continue
        first_user = next((m["message_text"] for m in live if m["sender_type"] == "employee"), "Conversation")
        conv = Conversation(user_id=user.id, title=first_user[:60], created_at=_dt(c["started_at"]),
                            updated_at=_dt(live[-1]["created_at"]))
        db.add(conv)
        db.flush()
        for m in live:
            tk = tickets.get(m.get("ticket_id") or "")
            db.add(Message(conversation_id=conv.id, role="user" if m["sender_type"] == "employee" else "assistant",
                           content=m["message_text"], response_type=m.get("response_type"),
                           meta={"retrieved_policy_ids": m.get("retrieved_policy_ids") or [],
                                 "confidence": m.get("confidence_score"), "imported": True},
                           ticket_id=tk.id if tk else None, created_at=_dt(m["created_at"])))
            stats["demo_messages"] += 1
        stats["demo_conversations"] += 1
    db.flush()


def _import_demo_candidates(db, R, by_code, stats):
    if db.scalar(select(func.count(TicketResolutionCandidate.id))):
        return
    tickets = {t.ticket_code: t for t in db.scalars(select(Ticket))}
    admins = {a.admin_code: a for a in db.scalars(select(AdminProfile))}
    cats = {c.name: c for c in db.scalars(select(PolicyCategory))}
    for r in R("knowledge_candidates/ticket_knowledge_candidates.csv").itertuples(index=False):
        t = tickets.get(r.source_ticket_id)
        if t is None:
            continue
        rev = admins.get(_s(r.reviewer_id))
        db.add(TicketResolutionCandidate(
            candidate_code=r.candidate_id, source_ticket_id=t.id, category_id=cats[r.category].id if r.category in cats else None,
            proposed_title=_s(r.proposed_title), sanitized_problem=_s(r.sanitized_problem),
            proposed_solution=_s(r.proposed_solution), privacy_check_status=_s(r.privacy_check_status),
            quality_check_status=_s(r.quality_check_status), approval_status=_s(r.approval_status).upper(),
            generated_by="dataset", reviewer_id=rev.user_id if rev else None, reviewed_at=None))
        stats["demo_candidates"] += 1
    db.flush()


# ================================================================== project seed policies
def _seed_category(title, keywords):
    text = f"{title} {keywords}".lower()
    for pattern, cat in SEED_CATEGORY_RULES:
        if re.search(pattern, text):
            return cat
    return "Software installation"


def import_project_seed_policies(db, root: str | Path) -> int:
    """Hand-written support articles of the original project (knowledge_base/project_seed_policies.csv).
    Written by the project owner (not generated), but NOT reviewed as company policy: imported as PENDING_REVIEW with
    source_type 'project_seed' and only go live through a reviewer's decision (or the explicit demo-publish option)."""
    path = Path(root) / "knowledge_base/project_seed_policies.csv"
    if not path.exists():
        return 0
    have = set(db.scalars(select(Policy.policy_code)))
    n = 0
    for r in pd.read_csv(path, dtype=str).fillna("").itertuples(index=False):
        if r.policy_id in have:
            continue
        cat = ps.get_or_create_category(db, _seed_category(r.title, r.keywords), None, "seed_rule")
        steps = [re.sub(r"^\d+\.\s*", "", x).strip() for x in re.split(r"(?=\d+\.\s)", r.description)
                 if re.match(r"\d+\.\s", x.strip())]
        ps.create_policy(db, policy_code=r.policy_id, category=cat, department_owner=r.department, source_type="project_seed",
                         status="PENDING_REVIEW", title=r.title.strip(), content=r.description,
                         short_answer=r.description.split(". ")[0][:300], solution_steps=" | ".join(steps),
                         keywords=r.keywords, source="project_seed", version_label="v1")
        n += 1
    db.flush()
    return n
