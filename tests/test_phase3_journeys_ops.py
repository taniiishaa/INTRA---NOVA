# ============================================================
# TESTS: Phase 3 - complete employee and admin journeys with REAL password logins, operations monitoring, resilience of NOVA
# (retrieval failure / unexpected error -> ticket or clean 503), and log redaction.
# ============================================================
import io
import logging
from datetime import date

import pytest
from sqlalchemy import func, select

from backend.knowledge import kb_quality as kq, policy_service as ps
from backend.retrieval import manager
from backend.security.redact import install, redact
from backend.services import ops_monitor
from database.models import AdminProfile, AuditLog, Ticket
from tests.helpers import QUESTION_UNKNOWN, supervisor_user
from tests.test_kb_phase2 import FUTURE, NOTE, mk


def _ok(resp, *codes):
    assert resp.status_code in (codes or (200,)), (resp.status_code, resp.get_data(as_text=True)[:300])
    return resp


# ================================================================== employee journey
def test_employee_journey_login_search_answer_ticket_status_feedback(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBJ001", "Narwhal cafeteria opening hours", "The narwhal cafeteria opens at eight and closes at four.", status="PUBLISHED")
    db.commit()

    emp = ctx.client()
    assert emp.get("/dashboard-overview").status_code in (302, 401)                          # not signed in yet
    _ok(emp.login("EMP0001"), 200, 302)
    _ok(emp.get("/dashboard-overview"))
    _ok(emp.get("/knowledge-base"))
    _ok(emp.get("/chat"))

    # knowledge-base search finds the published policy; article page and API show only employee-safe fields
    hits = _ok(emp.get("/api/knowledge/search?q=narwhal+cafeteria")).get_json()
    assert "KBJ001" in str(hits)
    _ok(emp.get("/knowledge-base/article/KBJ001"))
    assert "change_note" not in emp.get("/api/knowledge/KBJ001").get_data(as_text=True)

    # NOVA answers from the published policy, cites it with its version, and persists the conversation
    j = _ok(emp.post("/api/nova/chat", {"message": "when does the narwhal cafeteria open?"})).get_json()
    assert j["response_type"] == "answer" and j["sources"][0]["policy_code"] == "KBJ001" and j["sources"][0]["version"] == 1
    conv = j["conversation_id"]
    msgs = _ok(emp.get(f"/api/conversations/{conv}")).get_json()
    assert [m["role"] for m in msgs["messages"]][:2] == ["user", "assistant"]
    assert any(c["id"] == conv for c in _ok(emp.get("/api/conversations")).get_json()["conversations"])

    # an unknown question: NOVA does NOT invent an answer; it raises a ticket and says so
    t = _ok(emp.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})).get_json()
    assert t["response_type"] in ("ticket", "ticket_offer") and t["sources"] == [] and "POL" not in t["response"]
    ref = t["ticket"]["ticket_id"]
    assert ref in str(_ok(emp.get("/api/tickets")).get_json())
    detail = _ok(emp.get(f"/api/tickets/{ref}")).get_json()["ticket"]
    assert detail["status"] in ("Open", "Assigned", "In Progress")
    assert any("ticket" in (n["type"] or "") or ref in (n["message"] or "") for n in _ok(emp.get("/api/notifications")).get_json()["notifications"])

    # the assigned admin works the ticket (real admin login) ...
    adm = ctx.client()
    _ok(adm.login("ADM0001"), 200, 302)
    _ok(adm.post(f"/api/tickets/{ref}/status", {"status": "In Progress", "note": "Looking into it"}))
    _ok(adm.post(f"/api/tickets/{ref}/status", {"status": "Resolved", "note": "Fixed by resetting the entitlement"}))
    assert _ok(emp.get(f"/api/tickets/{ref}")).get_json()["ticket"]["status"] == "Resolved"

    # ... and the employee gives feedback exactly once; the admin the ticket was assigned to sees it anonymously
    assert emp.post(f"/api/tickets/{ref}/feedback", {"helpfulness": 5, "satisfaction": 4, "resolved": True, "comment": "Quick and clear"}).status_code == 201
    assert emp.post(f"/api/tickets/{ref}/feedback", {"helpfulness": 1, "satisfaction": 1}).status_code >= 400
    db.expire_all()
    owner = db.scalar(select(AdminProfile).where(AdminProfile.id == db.scalar(select(Ticket.assigned_admin_id).where(Ticket.ticket_code == ref))))
    assert owner is not None, "the ticket should have been routed to an admin"
    fb = _ok(ctx.client(owner.admin_code).get("/api/admin/feedback")).get_data(as_text=True)
    assert "Quick and clear" in fb and "EMP0001" not in fb

    emp.c.get("/logout")                                                                       # signing out ends the session
    assert emp.get("/api/tickets").status_code in (302, 401)


def test_a_second_employee_cannot_read_or_rate_the_first_employees_ticket(ctx):
    a, b = ctx.client("EMP0001"), ctx.client("EMP0002")
    ref = a.post("/api/nova/chat", {"message": QUESTION_UNKNOWN}).get_json()["ticket"]["ticket_id"]
    assert b.get(f"/api/tickets/{ref}").status_code in (403, 404)
    assert b.post(f"/api/tickets/{ref}/feedback", {"helpfulness": 5, "satisfaction": 5}).status_code in (403, 404)


# ================================================================== admin journey
def test_admin_journey_review_flags_revise_approve_reject_and_inspect_reports(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    g = "kbj|lemming"
    for code, n in (("KBJ101", "two"), ("KBJ102", "three")):
        mk(db, admin, code, "Lemming duty rota", f"The lemming duty rota needs {n} people.", flags=[(kq.CONFLICT, g), (kq.SYNTHETIC, ""), (kq.GENERIC, ""), (kq.OVERDUE, "")],
           steps="Step 1: Open the relevant portal for lemming duty", review_date=date(2024, 1, 1))
    db.commit()
    adm = ctx.client()
    _ok(adm.login("ADM0001"), 200, 302)
    page = _ok(adm.get("/admin/knowledge-quality")).get_data(as_text=True)
    assert "NOVA operations" in page and "Conflicting policy groups" in page
    flags = _ok(adm.get("/api/admin/kb/flags?type=SYNTHETIC_CONTENT")).get_json()
    assert {f["policy_code"] for f in flags["flags"]} >= {"KBJ101", "KBJ102"}
    grp = _ok(adm.get(f"/api/admin/kb/groups/detail?key={g}")).get_json()
    assert grp["status"] == "OPEN" and len(grp["members"]) == 2

    # revise with real steps + a real review date, then approve the revision (flags fall away without ticking boxes)
    rv = _ok(adm.post("/api/admin/kb/policies/KBJ101/review", {"action": "revise", "note": NOTE, "review_date": FUTURE,
                                                              "fields": {"solution_steps": "Check the rota board\nSign in at the desk"}})).get_json()
    _ok(adm.post("/api/admin/kb/policies/KBJ101/review", {"action": "approve_publish", "note": NOTE, "confirm_synthetic": True}))
    assert adm.post("/api/admin/kb/policies/KBJ102/review", {"action": "approve_publish", "note": NOTE, "confirm_synthetic": True,
                                                            "confirm_generic": True, "review_date": FUTURE}).status_code == 400    # conflict guard
    _ok(adm.post("/api/admin/kb/policies/KBJ102/review", {"action": "reject", "note": "Contradicts the approved rota"}))
    assert _ok(adm.get(f"/api/admin/kb/groups/detail?key={g}")).get_json()["status"] == "RESOLVED"

    # the employee now gets an answer from the revised version, marked as reviewed
    emp = ctx.client("EMP0001")
    j = _ok(emp.post("/api/nova/chat", {"message": "lemming duty rota"})).get_json()
    top = j["sources"][0]
    assert (top["policy_code"], top["version"], top["reviewed"]) == ("KBJ101", rv["version"], True)
    assert "not been reviewed" not in j["response"]

    ops = _ok(adm.get("/api/admin/ops")).get_json()
    assert ops["queries"] >= 1 and ops["policy_review"]["open_conflict_groups"] >= 0 and "top_unanswered_questions" in ops
    for url in ("/api/admin/insights", "/api/admin/ticket-insights", "/api/admin/feedback", "/admin/nova-insights", "/admin/knowledge-review"):
        _ok(adm.get(url))


# ================================================================== monitoring
def test_ops_summary_counts_unanswered_questions_without_identities_or_secrets(ctx):
    emp = ctx.client("EMP0001")
    secret_q = "zzqx flurble wibble gronk Hunter2Hunter2 mail jane.doe@example.com call +91 98765 43210"
    for _ in range(2):
        emp.post("/api/nova/chat", {"message": secret_q})
    emp.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    db = ctx.db()
    ops = ops_monitor.ops_summary(db)
    assert ops["queries"] >= 3 and ops["by_outcome"].get("fallback_ticket", 0) >= 1 and ops["tickets_from_nova"] >= 1
    qs = ops["top_unanswered_questions"]
    assert qs and max(q["times"] for q in qs) >= 2                                   # repeated question is merged, not listed twice
    blob = str(ops)
    for leak in ("Hunter2Hunter2", "98765", "jane.doe@example.com", "EMP0001"):
        assert leak not in blob, leak
    assert "[email]" in blob and "[number]" in blob


def test_deleted_conversations_disappear_from_the_unanswered_list(ctx):
    emp = ctx.client("EMP0001")
    j = emp.post("/api/nova/chat", {"message": "quibble gronk flibber wangle"}).get_json()
    db = ctx.db()
    assert any("gronk" in q["question"] for q in ops_monitor.ops_summary(db)["top_unanswered_questions"])
    assert emp.c.delete(f"/api/conversations/{j['conversation_id']}", headers=emp._h()).status_code in (200, 204)
    db.expire_all()
    assert not any("gronk" in q["question"] for q in ops_monitor.ops_summary(db)["top_unanswered_questions"])


def test_scrub_is_idempotent_and_bounded():
    s = ops_monitor.scrub("x" * 1000)
    assert len(s) <= ops_monitor.MAX_TEXT + 1 and ops_monitor.scrub(s) == s
    cleaned = ops_monitor.scrub("my token abc123 and key sk-abcdef123456789 ref 12345678 mail a@b.co")
    assert all(x not in cleaned for x in ("abc123", "sk-abcdef123456789", "12345678", "a@b.co")) and "[secret]" in cleaned


def test_ops_endpoint_is_admin_only_and_window_is_clamped(ctx):
    assert ctx.client("EMP0001").get("/api/admin/ops").status_code in (302, 401, 403)
    assert ctx.client("ADM0001").get("/api/admin/ops?days=99999").get_json()["window_days"] == 90
    assert ctx.client("ADM0001").get("/api/admin/ops?days=-3").get_json()["window_days"] == 1


# ================================================================== resilience
def test_retrieval_failure_falls_back_to_a_ticket_and_is_recorded_without_the_question(ctx, monkeypatch, caplog):
    secret = "zzprivate question about sk-abcdef0123456789"

    def boom(*a, **k):
        raise RuntimeError(f"index exploded while handling {secret}")
    monkeypatch.setattr(manager, "get_index", boom)
    caplog.set_level(logging.DEBUG)
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "how do I reset my password?"})
    assert j.status_code == 200
    body = j.get_json()
    assert body["response_type"] in ("ticket", "ticket_offer") and body["sources"] == []
    db = ctx.db()
    rec = db.scalars(select(AuditLog).where(AuditLog.action == "nova.retrieval_failed")).all()
    assert rec and rec[-1].detail["error"] == "RuntimeError"
    assert ops_monitor.ops_summary(db)["retrieval_failures"] >= 1
    assert "sk-abcdef0123456789" not in caplog.text and "exploded" not in caplog.text


def test_unexpected_error_in_chat_returns_a_clean_503_and_is_recorded(ctx, monkeypatch):
    from backend.agents import orchestrator

    def boom(self, *a, **k):
        raise KeyError("internal detail that must not reach the client")
    monkeypatch.setattr(orchestrator.NovaOrchestrator, "handle", boom)
    r = ctx.client("EMP0001").post("/api/nova/chat", {"message": "hello there"})
    assert r.status_code == 503 and "internal detail" not in r.get_data(as_text=True)
    db = ctx.db()
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "nova.chat_failed")) == 1


def test_system_status_reports_the_real_semantic_layer(ctx):
    from backend.services.system_status import system_status
    rows = {r["name"]: r for r in system_status(ctx.db(), ctx.app.config)}
    sem = rows["Semantic retrieval"]
    assert sem["state"] == "ok" and "TF-IDF + LSA" in sem["detail"] and "error" not in sem["detail"].lower()


# ================================================================== log redaction
def test_redaction_masks_secrets_in_messages_and_tracebacks_but_not_normal_text():
    install()
    buf = io.StringIO()
    lg = logging.getLogger("redact-test")
    lg.handlers = [logging.StreamHandler(buf)]
    lg.setLevel(logging.DEBUG)
    lg.warning("login failed password=%s api_key=%s", "hunter2", "k-12345")
    lg.warning("Authorization: Bearer abcdef1234567890 and sk-abcdefghijklmnop and https://x/y?key=AIzaXYZ&q=1")
    try:
        raise RuntimeError("bad token=sekrit999")
    except RuntimeError:
        lg.exception("call failed")
    out = buf.getvalue()
    for leak in ("hunter2", "k-12345", "abcdef1234567890", "sk-abcdefghijklmnop", "AIzaXYZ", "sekrit999"):
        assert leak not in out, leak
    assert out.count("[REDACTED]") >= 6 and "q=1" in out
    assert redact("normal message about the password policy") == "normal message about the password policy"
