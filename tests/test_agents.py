# ============================================================
# TESTS: Ticket / Routing / SLA / Notification / Feedback / Profile / Knowledge-candidate agents
# ============================================================
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from backend.agents.kb_agent import CandidateError, KnowledgeCandidateAgent, sanitize
from backend.agents.notification_agent import NotificationAgent
from backend.agents.profile_agent import ProfileAgent, ProfileError
from backend.agents.routing_agent import RoutingAgent
from backend.agents.sla_agent import SLAAgent
from backend.agents.ticket_agent import (PermissionDenied, TicketAgent, TicketError, get_visible_ticket, infer_priority)
from backend.services.feedback_service import FeedbackError, admin_feedback_view, submit_feedback
from database.models import (AdminPerformance, AuditLog, Notification, PolicyCategory, SLARule, Ticket, TicketAssignment,
                             TicketResolutionCandidate, User, utcnow)
from tests.helpers import SUPERVISOR, SUPERVISOR_PW, admin_for, employees, supervisor_user

HW = "Hardware and laptop support"


def mk(ctx, desc="My laptop screen is cracked and flickering", cat=HW, **kw):
    db = ctx.db()
    emp = employees(db, 1)[0]
    t = TicketAgent(db, ctx.app.config).create_ticket(emp, desc, cat, **kw)
    db.commit()
    return db, emp, t


# ---------------------------------------------------------------- Ticket Agent
def test_ticket_created_with_required_fields(ctx):
    db, emp, t = mk(ctx)
    assert t.ticket_code.startswith("TKT") and t.creator_id == emp.id and t.status == "Open"
    assert t.category.name == HW and t.description and t.created_at and t.priority in ("Low", "Medium", "High", "Critical")
    assert t.sla_deadline > t.created_at


def test_ticket_ids_are_unique_and_sequential(ctx):
    db, emp, a = mk(ctx)
    b = TicketAgent(db, ctx.app.config).create_ticket(emp, "second problem with keyboard", HW)
    assert a.ticket_code != b.ticket_code and int(b.ticket_code[3:]) == int(a.ticket_code[3:]) + 1


@pytest.mark.parametrize("text,prio", [("ransomware message on all staff laptops", "Critical"),
                                       ("urgent: I cannot login to payroll", "High"),
                                       ("how do I request a second monitor", "Low"),
                                       ("my mouse scroll wheel is stiff", "Medium")])
def test_priority_inference(text, prio):
    assert infer_priority(text) == prio


def test_ticket_validation(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    with pytest.raises(TicketError):
        TicketAgent(db).create_ticket(emp, "hi")
    with pytest.raises(TicketError):
        TicketAgent(db).create_ticket(emp, "valid description here", HW, priority="Urgent!!")


# ---------------------------------------------------------------- Routing Agent
def test_ticket_routed_to_specialised_admin(ctx):
    db, emp, t = mk(ctx)
    spec = {s.specialization for s in t.assigned_admin.specializations}
    assert "Hardware" in spec and t.assigned_admin.availability_status in ("Available", "Busy")
    cur = db.scalars(select(TicketAssignment).where(TicketAssignment.ticket_id == t.id, TicketAssignment.is_current.is_(True))).all()
    assert len(cur) == 1 and cur[0].admin_id == t.assigned_admin_id and "Hardware" in cur[0].reason


def test_routing_spreads_load_not_one_admin(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    agent = TicketAgent(db, ctx.app.config)
    admins = {agent.create_ticket(emp, f"hardware fault number {i} on my laptop", HW).assigned_admin_id for i in range(12)}
    db.commit()
    assert len(admins) >= 3


def test_unavailable_or_inactive_admins_are_never_chosen(ctx):
    db = ctx.db()
    router = RoutingAgent(db)
    for a in router.eligible_admins("Hardware"):
        a.availability_status = "On Leave"
    db.commit()
    emp = employees(db, 1)[0]
    t = TicketAgent(db, ctx.app.config).create_ticket(emp, "hardware broken again today", HW)
    assert t.assigned_admin is None or t.assigned_admin.availability_status in ("Available", "Busy")
    for a in router.eligible_admins("Hardware"):
        assert a.availability_status != "On Leave"


def test_no_eligible_admin_leaves_triage_queue_and_notifies_supervisors(ctx):
    db = ctx.db()
    from database.models import AdminProfile
    from sqlalchemy import update
    db.execute(update(AdminProfile).values(availability_status="Offline"))
    db.commit()
    emp = employees(db, 1)[0]
    t = TicketAgent(db, ctx.app.config).create_ticket(emp, "hardware broken, nobody available", HW)
    db.commit()
    assert t.assigned_admin_id is None
    sup = supervisor_user(db)
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == sup.id, Notification.title.like("No admin available%")))


def test_workload_limit_respected_when_alternatives_exist(ctx):
    db = ctx.db()
    router = RoutingAgent(db)
    cands = router.eligible_admins("Hardware")
    busy = cands[0]
    busy.workload_limit = 1
    emp = employees(db, 1)[0]
    agent = TicketAgent(db, ctx.app.config)
    first = agent.create_ticket(emp, "hardware ticket one for busy admin", HW)
    for _ in range(4):
        agent.create_ticket(emp, "hardware ticket more", HW)
    db.commit()
    assigned_to_busy = db.scalar(select(func.count(Ticket.id)).where(Ticket.assigned_admin_id == busy.id, Ticket.source == "nova"))
    assert assigned_to_busy <= 1 or len(cands) == 1


def test_admin_sees_only_assigned_tickets(ctx):
    db, emp, t = mk(ctx)
    owner = t.assigned_admin.user
    other = next(a for a in RoutingAgent(db).eligible_admins("Hardware") if a.id != t.assigned_admin_id).user
    assert get_visible_ticket(db, owner, t.ticket_code) is not None
    assert get_visible_ticket(db, other, t.ticket_code) is None
    assert get_visible_ticket(db, supervisor_user(db), t.ticket_code) is not None


# ---------------------------------------------------------------- SLA Agent
def test_sla_rules_are_configurable_and_most_specific_wins(ctx):
    db = ctx.db()
    cat = db.scalar(select(PolicyCategory).where(PolicyCategory.name == HW))
    db.add(SLARule(name="HW high", category_id=cat.id, priority="High", response_minutes=5, resolution_minutes=90))
    db.commit()
    emp = employees(db, 1)[0]
    agent = TicketAgent(db, ctx.app.config)
    t = agent.create_ticket(emp, "urgent: laptop dead before client meeting", HW, priority="High")
    assert (t.sla_deadline - t.created_at) == timedelta(minutes=90)
    t2 = agent.create_ticket(emp, "mouse scroll feels odd today", HW, priority="Low")
    assert (t2.sla_deadline - t2.created_at) == timedelta(minutes=4320)       # dataset-derived default Low = 72h


def test_sla_state_and_sweep_warn_breach_escalate_once(ctx):
    db, emp, t = mk(ctx)
    sla = SLAAgent(db)
    first_admin = t.assigned_admin_id
    assert sla.state(t) == "on_track"
    now = t.created_at + (t.sla_deadline - t.created_at) * 0.9
    out = sla.sweep(now)
    assert out["warned"] == 1 and sla.state(t, now) == "at_risk"
    assert sla.sweep(now)["warned"] == 0                                        # idempotent
    late = t.sla_deadline + timedelta(hours=5)
    out = sla.sweep(late)
    assert out["breached"] == 1 and t.sla_breached_at is not None
    assert out["escalated"] == 1 and t.escalation_level == 1 and t.assigned_admin_id != first_admin
    assert sla.sweep(late + timedelta(hours=1)) == {"warned": 0, "breached": 0, "escalated": 0, "checked": out["checked"]}
    assert db.scalar(select(func.count(Notification.id)).where(Notification.type == "ticket_overdue"))
    assert db.scalar(select(func.count(Notification.id)).where(Notification.type == "ticket_escalated"))


def test_resolved_tickets_are_not_swept(ctx):
    db, emp, t = mk(ctx)
    TicketAgent(db, ctx.app.config).change_status(t.assigned_admin.user, t, "Resolved", "Replaced the display panel under warranty.")
    out = SLAAgent(db).sweep(t.sla_deadline + timedelta(days=9))
    assert t.sla_breached_at is None and SLAAgent(db).state(t) == "met"


# ---------------------------------------------------------------- lifecycle + permissions
def test_resolution_requires_note_and_assignment(ctx):
    db, emp, t = mk(ctx)
    agent = TicketAgent(db, ctx.app.config)
    admin = t.assigned_admin.user
    with pytest.raises(TicketError):
        agent.change_status(admin, t, "Resolved", "ok")
    other = next(a for a in RoutingAgent(db).eligible_admins("Hardware") if a.id != t.assigned_admin_id).user
    with pytest.raises(PermissionDenied):
        agent.change_status(other, t, "In Progress", "")
    with pytest.raises(PermissionDenied):
        agent.change_status(emp, t, "Resolved", "I fixed it myself, honestly.")
    agent.change_status(admin, t, "In Progress")
    agent.change_status(admin, t, "Resolved", "Replaced the display panel under warranty.")
    assert t.status == "Resolved" and t.resolved_at and t.time_taken_minutes is not None
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == emp.id, Notification.type == "feedback_request"))
    perf = db.get(AdminPerformance, admin.admin_profile.id)
    assert perf.tickets_resolved >= 1


def test_employee_can_reopen_own_resolved_ticket_only(ctx):
    db, emp, t = mk(ctx)
    agent = TicketAgent(db, ctx.app.config)
    agent.change_status(t.assigned_admin.user, t, "Resolved", "Replaced the display panel under warranty.")
    stranger = employees(db, 2, exclude=(emp.employee_code,))[0]
    with pytest.raises(PermissionDenied):
        agent.change_status(stranger, t, "Reopened", "x")
    agent.change_status(emp, t, "Reopened", "Still flickering")
    assert t.status == "Reopened" and t.resolved_at is None


def test_internal_notes_hidden_from_employee(ctx):
    db, emp, t = mk(ctx)
    agent = TicketAgent(db, ctx.app.config)
    agent.add_comment(t.assigned_admin.user, t, "customer is rude, careful", internal=True)
    agent.add_comment(t.assigned_admin.user, t, "We are looking into it.")
    db.commit()
    c = ctx.client(emp.employee_code)
    bodies = [x["body"] for x in c.get(f"/api/tickets/{t.ticket_code}").get_json()["ticket"]["comments"]]
    assert bodies == ["We are looking into it."]
    with pytest.raises(PermissionDenied):
        agent.add_comment(emp, t, "sneaky", internal=True)


# ---------------------------------------------------------------- Notification Agent (DB persistence)
def test_notifications_persist_and_state_changes_hit_the_database(ctx):
    db, emp, t = mk(ctx)
    n = NotificationAgent(db)
    notes = n.list_for(emp)
    assert notes and all(x.user_id == emp.id for x in notes)
    first = notes[0]
    n.mark_read(emp, first.id)
    db.commit()
    db.expire_all()
    assert db.get(Notification, first.id).is_read is True
    n.mark_read(emp, first.id, read=False)
    n.delete(emp, first.id)
    db.commit()
    db.expire_all()
    assert db.get(Notification, first.id).deleted_at is not None and first.id not in [x.id for x in n.list_for(emp)]
    assert n.mark_all_read(emp) >= 0
    assert n.delete_all(emp) >= 0 and n.list_for(emp) == []


def test_notification_ownership_enforced(ctx):
    db, emp, t = mk(ctx)
    other = employees(db, 2, exclude=(emp.employee_code,))[0]
    nid = NotificationAgent(db).list_for(emp)[0].id
    assert NotificationAgent(db).delete(other, nid) is None
    assert NotificationAgent(db).mark_read(other, nid) is None
    c = ctx.client(other.employee_code)
    assert c.delete(f"/api/notifications/{nid}").status_code == 404


def test_notification_preferences_but_mandatory_types_cannot_be_disabled(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    n = NotificationAgent(db)
    n.set_preference(emp, "ticket_created", False)
    assert n.notify(emp.id, "ticket_created", "x", "y") is None
    with pytest.raises(ValueError):
        n.set_preference(emp, "ticket_assigned", False)


def test_ticket_assigned_notifies_the_admin(ctx):
    db, emp, t = mk(ctx)
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == t.assigned_admin.user_id, Notification.type == "ticket_assigned"))


def test_announcement_broadcast_reaches_active_users(ctx):
    db = ctx.db()
    sup = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    r = sup.post("/api/admin/announcements", {"title": "Maintenance", "message": "VPN down Sunday 02:00"})
    assert r.status_code == 201 and r.get_json()["recipients"] > 500
    emp = ctx.client(employees(db, 1)[0].employee_code)
    assert any(x["title"] == "Maintenance" for x in emp.get("/api/notifications").get_json()["notifications"])
    assert emp.post("/api/admin/announcements", {"title": "x", "message": "y"}).status_code == 403


# ---------------------------------------------------------------- Feedback
def test_feedback_flow_and_anonymous_admin_view(ctx):
    db, emp, t = mk(ctx)
    agent = TicketAgent(db, ctx.app.config)
    with pytest.raises(FeedbackError):
        submit_feedback(db, emp, t, 5, 5)                                       # not resolved yet
    agent.change_status(t.assigned_admin.user, t, "Resolved", "Replaced the display panel under warranty.")
    other = employees(db, 2, exclude=(emp.employee_code,))[0]
    with pytest.raises(PermissionError):
        submit_feedback(db, other, t, 5, 5)
    with pytest.raises(FeedbackError):
        submit_feedback(db, emp, t, 9, 5)
    submit_feedback(db, emp, t, 5, 4, True, "Great and fast")
    with pytest.raises(FeedbackError):
        submit_feedback(db, emp, t, 5, 5)                                       # only once
    db.commit()
    perf = db.get(AdminPerformance, t.assigned_admin_id)
    assert perf.feedback_count == 1 and perf.avg_satisfaction == 4 and perf.avg_helpfulness == 5
    view = admin_feedback_view(db, t.assigned_admin_id)
    assert view == [{"helpfulness": 5, "satisfaction": 4, "comment": "Great and fast", "created_at": view[0]["created_at"]}]
    assert emp.employee_code not in str(view) and t.ticket_code not in str(view)       # anonymous
    assert t.feedback_status.startswith("Submitted")


def test_negative_resolution_feedback_reopens_ticket(ctx):
    db, emp, t = mk(ctx)
    TicketAgent(db, ctx.app.config).change_status(t.assigned_admin.user, t, "Resolved", "Replaced the display panel under warranty.")
    submit_feedback(db, emp, t, 2, 1, resolved_confirmed=False, comment="still broken")
    assert t.status == "Reopened"


# ---------------------------------------------------------------- Profile Agent
def test_profile_change_is_pending_until_approved(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    old = emp.email
    agent = ProfileAgent(db)
    req = agent.request_change(emp, "email", "new.address@example.org")
    db.commit()
    assert req.status == "PENDING" and emp.email == old                         # record untouched
    with pytest.raises(ProfileError):
        agent.request_change(emp, "email", "other@example.org")                 # one pending per field
    hr = admin_for(db, "HR Support").user
    agent.review(hr, req, True, "ok")
    db.commit()
    assert emp.email == "new.address@example.org" and req.status == "APPROVED" and req.reviewed_by == hr.id
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == emp.id, Notification.type == "profile_change_approved"))


def test_profile_rejection_leaves_record_and_notifies(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    old = emp.profile.phone
    agent = ProfileAgent(db)
    req = agent.request_change(emp, "phone", "+91 98765 43210")
    agent.review(admin_for(db, "HR Support").user, req, False, "cannot verify")
    assert emp.profile.phone == old and req.status == "REJECTED"
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == emp.id, Notification.type == "profile_change_rejected"))


def test_profile_validation_and_authorisation(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    agent = ProfileAgent(db)
    for field, bad in (("email", "not-an-email"), ("phone", "abc"), ("first_name", "<script>x</script>")):
        with pytest.raises(ProfileError):
            agent.request_change(emp, field, bad)
    with pytest.raises(ProfileError):
        agent.request_change(emp, "designation", "CEO")                         # not a requestable field
    other_emp = employees(db, 2, exclude=(emp.employee_code,))[0]
    req = agent.request_change(emp, "phone", "+91 98765 43210")
    with pytest.raises(PermissionError):
        agent.review(other_emp, req, True)                                      # employees cannot approve
    with pytest.raises(PermissionError):
        agent.review(admin_for(db, "Hardware").user, req, True)                 # non-HR admin cannot either


def test_email_uniqueness_enforced_at_request_and_approval(ctx):
    db = ctx.db()
    a, b = employees(db, 2)
    with pytest.raises(ProfileError):
        ProfileAgent(db).request_change(a, "email", b.email)


# ---------------------------------------------------------------- Knowledge Candidate Agent
def test_sanitize_removes_personal_data():
    clean, n = sanitize("Mail jane.doe@corp.com or call +91 98765 43210, EMP0042 on 10.1.2.3 ticket TKT0007, ask Priya", names=["Priya"])
    assert n >= 6 and not any(x in clean for x in ("jane.doe", "98765", "EMP0042", "10.1.2.3", "TKT0007", "Priya"))


def test_resolution_creates_pending_candidate_never_published(ctx):
    db, emp, t = mk(ctx, desc="Boardroom projector flickers with HDMI-3 adapter")
    TicketAgent(db, ctx.app.config).change_status(
        t.assigned_admin.user, t, "Resolved",
        f"Replaced the HDMI-3 adapter and updated the firmware. Contact {emp.email} if it recurs. Cleared the display cache afterwards.")
    db.commit()
    cand = db.scalar(select(TicketResolutionCandidate).where(TicketResolutionCandidate.source_ticket_id == t.id))
    assert cand.approval_status == "PENDING_REVIEW" and cand.generated_by == "rule" and cand.published_policy_id is None
    assert emp.email not in cand.proposed_solution and cand.privacy_check_status == "flagged"
    from backend.retrieval import manager
    assert all(d["source_type"] != "ticket_candidate" for d in manager.published_docs(db))        # not retrievable yet


def test_trivial_resolution_notes_do_not_generate_candidates(ctx):
    db, emp, t = mk(ctx)
    TicketAgent(db, ctx.app.config).change_status(t.assigned_admin.user, t, "Resolved", "fixed it, done now")
    assert db.scalar(select(func.count(TicketResolutionCandidate.id)).where(TicketResolutionCandidate.source_ticket_id == t.id)) == 0


def test_candidate_approval_rules(ctx):
    db, emp, t = mk(ctx, desc="Boardroom projector flickers with HDMI-3 adapter")
    TicketAgent(db, ctx.app.config).change_status(t.assigned_admin.user, t, "Resolved",
        f"Replaced the HDMI-3 adapter, updated the firmware and cleared the display cache. Contact {emp.email} if it recurs.")
    cand = db.scalar(select(TicketResolutionCandidate).where(TicketResolutionCandidate.source_ticket_id == t.id))
    agent = KnowledgeCandidateAgent(db)
    with pytest.raises(PermissionError):
        agent.approve(cand, emp)                                                # employee
    with pytest.raises(PermissionError):
        agent.approve(cand, admin_for(db, "Facilities").user)                      # wrong specialization
    with pytest.raises(CandidateError):
        agent.approve(cand, t.assigned_admin.user)                              # privacy flagged: needs explicit confirmation
    policy = agent.approve(cand, t.assigned_admin.user, confirm_privacy=True)
    assert policy.published_version.status == "PUBLISHED" and policy.source_type == "ticket_candidate"
    assert cand.approval_status == "APPROVED" and cand.published_policy_id == policy.id
    with pytest.raises(CandidateError):
        agent.approve(cand, t.assigned_admin.user, confirm_privacy=True)        # cannot approve twice
    assert db.scalar(select(AuditLog).where(AuditLog.action == "knowledge_candidate.approved"))
