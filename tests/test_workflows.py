# ============================================================
# INTEGRATION TESTS = the five acceptance scenarios, driven through the real HTTP API
# ============================================================
from sqlalchemy import func, select

from database.models import (AuditLog, Conversation, KnowledgeRetrievalLog, LLMResponseLog, Message, Notification,
                             Policy, ProfileChangeRequest, Ticket, TicketResolutionCandidate, User)
from tests.helpers import (QUESTION_KNOWN, QUESTION_UNKNOWN, SUPERVISOR, SUPERVISOR_PW, admin_for, admin_login_code,
                           employees, supervisor_user)

NEW_ISSUE = "The boardroom quantum projector flickers when the HDMI-3 adapter is attached"
FIX = ("Replaced the faulty HDMI-3 adapter, updated the projector firmware to the latest release and "
       "cleared the display cache; flicker no longer occurs.")


def test_scenario_A_known_question_is_answered_from_approved_policy(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    c = ctx.client(emp.employee_code)
    r = c.post("/api/nova/chat", {"message": QUESTION_KNOWN})
    j = r.get_json()
    assert r.status_code == 200 and j["response_type"] == "answer" and j["ticket"] is None
    assert j["sources"] and f"[{j['sources'][0]['policy_code']}]" in j["response"]          # grounded + cited
    top = db.scalar(select(Policy).where(Policy.policy_code == j["sources"][0]["policy_code"]))
    assert top.published_version.status == "PUBLISHED"                                      # authoritative only
    agents = [t["agent"] for t in j["trace"]]
    assert agents[:3] == ["router", "knowledge", "orchestrator"] and any(t.get("action") == "rag" for t in j["trace"])
    log = db.scalar(select(KnowledgeRetrievalLog).where(KnowledgeRetrievalLog.conversation_id == j["conversation_id"]))
    assert log.outcome == "answered" and log.results and abs(log.top_score - j["confidence"]) < 1e-3
    assert db.scalar(select(LLMResponseLog).where(LLMResponseLog.retrieval_log_id == log.id)).grounded


def test_scenario_A_with_llm_provider_uses_generated_answer(ctx):
    ctx.app.config["LLM_PROVIDER"] = "mock"
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    j = c.post("/api/nova/chat", {"message": QUESTION_KNOWN}).get_json()
    assert j["response_type"] == "answer" and "According to the policy" in j["response"]
    assert ctx.db().scalar(select(LLMResponseLog).where(LLMResponseLog.provider == "mock")).status == "ok"


def test_scenario_B_unknown_question_creates_routed_ticket(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    c = ctx.client(emp.employee_code)
    j = c.post("/api/nova/chat", {"message": QUESTION_UNKNOWN}).get_json()
    assert j["response_type"] == "ticket" and j["ticket"]["ticket_id"].startswith("TKT")
    assert "ticket" in j["response"].lower() and j["ticket"]["ticket_id"] in j["response"]
    t = db.scalar(select(Ticket).where(Ticket.ticket_code == j["ticket"]["ticket_id"]))
    assert t.creator_id == emp.id and t.source == "nova" and t.description == QUESTION_UNKNOWN and t.conversation_id == j["conversation_id"]
    # routed to an admin who has the category's specialization, and ONLY that admin (plus supervisors) sees it
    assert t.category is not None and t.assigned_admin is not None
    assert t.category.specialization in {s.specialization for s in t.assigned_admin.specializations}
    owner = ctx.client(t.assigned_admin.user.employee_code)
    assert t.ticket_code in [x["ticket_id"] for x in owner.get("/api/tickets").get_json()["tickets"]]
    other = admin_for(db, t.category.specialization)
    others = [a for a in __import__("backend.agents.routing_agent", fromlist=["x"]).RoutingAgent(db).eligible_admins(t.category.specialization)
              if a.id != t.assigned_admin_id]
    if others:
        assert t.ticket_code not in [x["ticket_id"] for x in ctx.client(others[0].user.employee_code).get("/api/tickets").get_json()["tickets"]]
    assert db.scalar(select(func.count(Notification.id)).where(Notification.user_id == emp.id, Notification.type == "ticket_created"))
    assert db.scalar(select(KnowledgeRetrievalLog).where(KnowledgeRetrievalLog.conversation_id == j["conversation_id"])).outcome == "fallback_ticket"


def test_scenario_C_resolution_to_published_knowledge_and_reanswer(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    ec = ctx.client(emp.employee_code)
    j = ec.post("/api/nova/chat", {"message": NEW_ISSUE}).get_json()
    assert j["response_type"] == "ticket", "precondition: KB does not know this issue yet"
    code = j["ticket"]["ticket_id"]
    admin_user = db.scalar(select(Ticket).where(Ticket.ticket_code == code)).assigned_admin.user
    ac = ctx.client(admin_user.employee_code)
    # admin resolves
    assert ac.post(f"/api/tickets/{code}/status", {"status": "In Progress"}).status_code == 200
    r = ac.post(f"/api/tickets/{code}/status", {"status": "Resolved", "note": FIX})
    assert r.status_code == 200 and r.get_json()["ticket"]["status"] == "Resolved"
    # draft exists, pending, NOT published, NOT retrievable
    cands = ac.get("/api/knowledge/candidates").get_json()["candidates"]
    cand = next(c for c in cands if c["ticket"] == code)
    assert cand["status"] == "PENDING_REVIEW" and cand["published_policy_id"] is None
    assert ec.post("/api/nova/chat", {"message": NEW_ISSUE}).get_json()["response_type"] == "ticket"
    # employee cannot approve
    assert ec.post(f"/api/knowledge/candidates/{cand['id']}/approve", {}).status_code == 403
    # admin reviews + approves (privacy was flagged by nothing here, so no confirmation needed)
    r = ac.post(f"/api/knowledge/candidates/{cand['id']}/approve", {"note": "verified on site"})
    assert r.status_code == 200, r.get_json()
    policy_code = r.get_json()["policy_code"]
    pol = db.scalar(select(Policy).where(Policy.policy_code == policy_code))
    assert pol.published_version.status == "PUBLISHED" and pol.source_type == "ticket_candidate"
    # NOVA can now answer the same issue, from the new policy
    j2 = ec.post("/api/nova/chat", {"message": NEW_ISSUE}).get_json()
    assert j2["response_type"] == "answer" and j2["sources"][0]["policy_code"] == policy_code and policy_code in j2["response"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "knowledge_candidate.approved"))
    # a second approval is refused
    assert ac.post(f"/api/knowledge/candidates/{cand['id']}/approve", {}).status_code == 400


def test_scenario_C_rejected_candidate_never_reaches_knowledge_base(ctx):
    db = ctx.db()
    ec = ctx.client(employees(db, 1)[0].employee_code)
    code = ec.post("/api/nova/chat", {"message": NEW_ISSUE}).get_json()["ticket"]["ticket_id"]
    ac = ctx.client(db.scalar(select(Ticket).where(Ticket.ticket_code == code)).assigned_admin.user.employee_code)
    ac.post(f"/api/tickets/{code}/status", {"status": "Resolved", "note": FIX})
    cid = ac.get("/api/knowledge/candidates").get_json()["candidates"][0]["id"]
    assert ac.post(f"/api/knowledge/candidates/{cid}/reject", {"note": "too specific"}).status_code == 200
    assert ec.post("/api/nova/chat", {"message": NEW_ISSUE}).get_json()["response_type"] == "ticket"
    assert db.scalar(select(func.count(Policy.id)).where(Policy.source_type == "ticket_candidate")) == 0


def test_scenario_D_profile_change_request_to_updated_record(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    ec = ctx.client(emp.employee_code)
    old_email = emp.email
    r = ec.post("/api/me/change-requests", {"changes": {"email": "renamed.person@example.org", "phone": "+91 91234 56789"}})
    assert r.status_code == 201 and len(r.get_json()["request_ids"]) == 2
    db.expire_all()
    assert db.get(User, emp.id).email == old_email                                  # still unchanged
    hr = ctx.client(admin_login_code(db, "HR Support"))
    pend = hr.get("/api/admin/profile-requests").get_json()["requests"]
    mine = [p for p in pend if p["employee_id"] == emp.employee_code]
    assert {p["field"] for p in mine} == {"email", "phone"}
    assert hr.post(f"/api/admin/profile-requests/{mine[0]['id']}/approve", {}).status_code == 200
    rej = next(p for p in mine if p["id"] != mine[0]["id"])
    assert hr.post(f"/api/admin/profile-requests/{rej['id']}/reject", {"note": "no"}).status_code == 200
    db.expire_all()
    u = db.get(User, emp.id)
    fields = {p["field"]: p["id"] for p in mine}
    assert (u.email == "renamed.person@example.org") if fields["email"] == mine[0]["id"] else (u.email == old_email)
    notes = [n["category"] for n in ec.get("/api/notifications").get_json()["notifications"]]
    assert "profile_change_approved" in notes and "profile_change_rejected" in notes
    # the employee cannot approve their own request
    r2 = ec.post("/api/me/change-requests", {"field": "surname", "value": "Newname"})
    rid = r2.get_json()["request_ids"][0]
    assert ec.post(f"/api/admin/profile-requests/{rid}/approve", {}).status_code == 403


def test_scenario_E_conversation_deletion_removes_content_everywhere(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    c = ctx.client(emp.employee_code)
    j = c.post("/api/nova/chat", {"message": QUESTION_KNOWN}).get_json()
    cid = j["conversation_id"]
    c.post("/api/nova/chat", {"message": "and what if I forgot my security questions?", "conversation_id": cid})
    assert cid in [x["id"] for x in c.get("/api/conversations").get_json()["conversations"]]
    assert db.scalar(select(func.count(Message.id)).where(Message.conversation_id == cid)) == 4
    assert c.delete(f"/api/conversations/{cid}").status_code == 200
    db.expire_all()
    assert db.get(Conversation, cid) is None and db.scalar(select(func.count(Message.id)).where(Message.conversation_id == cid)) == 0
    assert cid not in [x["id"] for x in c.get("/api/conversations").get_json()["conversations"]]
    assert c.get(f"/api/conversations/{cid}").status_code == 404 and c.get(f"/conversations/{cid}").status_code == 404
    # chatting into the deleted id does not resurrect or leak it
    assert c.post("/api/nova/chat", {"message": "hello again", "conversation_id": cid}).status_code == 404
    # derived logs keep metrics but lose the text
    scrubbed = db.scalars(select(KnowledgeRetrievalLog).where(KnowledgeRetrievalLog.scrubbed.is_(True))).all()
    assert len(scrubbed) == 2 and all(l.query_text is None and l.conversation_id is None for l in scrubbed)
    assert all(l.response_text is None for l in db.scalars(select(LLMResponseLog).where(LLMResponseLog.scrubbed.is_(True))))
    assert QUESTION_KNOWN not in str([m.content for m in db.scalars(select(Message))])
    assert db.scalar(select(AuditLog).where(AuditLog.action == "conversation.deleted"))


def test_conversation_memory_follow_up_uses_previous_question(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    first = c.post("/api/nova/chat", {"message": "How do I connect to the office VPN?"}).get_json()
    second = c.post("/api/nova/chat", {"message": "on my mac?", "conversation_id": first["conversation_id"]}).get_json()
    assert any("follow-up" in t.get("action", "") for t in second["trace"])
    assert second["response_type"] != "clarify" or second["sources"] == []


def test_security_incident_gets_guidance_and_a_ticket(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    j = c.post("/api/nova/chat", {"message": "I received a suspicious email asking for my password"}).get_json()
    assert j["response_type"] in ("answer", "ticket") and j["ticket"] is not None


def test_legacy_query_endpoint_contract_preserved(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    j = c.post("/query", {"query": QUESTION_KNOWN}).get_json()
    assert j["response_type"] == "answer" and j["match"]["title"] and j["conversation"]["id"] == j["conversation_id"]
    j = c.post("/query", {"query": QUESTION_UNKNOWN}).get_json()
    assert j["response_type"] == "ticket" and j["ticket"]["ticket_id"]
    assert j["ticket"]["ticket_id"] in [t["ticket_id"] for t in c.get("/my_tickets").get_json()["tickets"]]
    assert c.post("/query", {"query": "  "}).status_code == 400


def test_admin_insights_endpoints(ctx):
    db = ctx.db()
    ec = ctx.client(employees(db, 1)[0].employee_code)
    ec.post("/api/nova/chat", {"message": QUESTION_KNOWN})
    ec.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    sup = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    n = sup.get("/api/admin/insights").get_json()
    assert n["total_queries"] >= 2 and n["answered"] >= 1 and n["fallback_to_ticket"] >= 1
    assert n["fallback_rate"] is not None and "knowledge_base" in n and n["knowledge_base"]["published_policies"] > 400
    t = sup.get("/api/admin/ticket-insights").get_json()
    for k in ("open_tickets", "resolved", "avg_resolution_hours", "sla_compliance_pct", "overdue_tickets", "by_category",
              "by_specialization", "total_reassignments", "feedback", "admin_performance"):
        assert k in t
    assert t["overdue_tickets"] >= 19                                         # the dataset's 19 unresolved, long-past-deadline tickets
    regular = ctx.client(admin_login_code(db, "Hardware")).get("/api/admin/ticket-insights").get_json()
    assert regular["total_tickets"] < t["total_tickets"] and "admin_performance" not in regular
    for url in ("/admin/dashboard", "/admin/analytics", "/admin/nova-insights", "/admin/tickets", "/admin/knowledge-review",
                "/admin/profile-requests", "/admin/knowledge-base", "/admin/employees", "/admin/notifications"):
        assert sup.get(url).status_code == 200, url


def test_employee_pages_render(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    c.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    for url in ("/dashboard", "/chat", "/my-tickets", "/knowledge-base", "/knowledge-base/all", "/notifications", "/profile", "/settings"):
        assert c.get(url).status_code == 200, url
