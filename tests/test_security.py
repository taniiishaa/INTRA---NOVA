# ============================================================
# SECURITY TESTS: authorization / isolation / CSRF / XSS / SQLi / uploads / secrets
# ============================================================
import io
import os
import re

import pytest
from PIL import Image
from sqlalchemy import select

from backend.agents.ticket_agent import TicketAgent
from database.models import AuditLog, Conversation, Policy, Ticket, User
from tests.helpers import QUESTION_KNOWN, QUESTION_UNKNOWN, SUPERVISOR, SUPERVISOR_PW, admin_for, admin_login_code, employees


def two(ctx):
    a, b = employees(ctx.db(), 2)
    return ctx.client(a.employee_code), ctx.client(b.employee_code), a, b


# ---------------------------------------------------------------- isolation between employees
def test_employee_cannot_read_or_delete_another_employees_conversation(ctx):
    ca, cb, a, b = two(ctx)
    cid = ca.post("/api/nova/chat", {"message": QUESTION_KNOWN}).get_json()["conversation_id"]
    for url in (f"/api/conversations/{cid}", f"/conversations/{cid}"):
        assert cb.get(url).status_code == 404                                   # same answer as "does not exist"
    assert cb.delete(f"/api/conversations/{cid}").status_code == 404
    assert cb.patch(f"/conversations/{cid}", {"title": "pwned"}).status_code == 404
    assert cid not in [c["id"] for c in cb.get("/api/conversations").get_json()["conversations"]]
    assert ctx.db().get(Conversation, cid) is not None                          # still there for the owner
    # writing into someone else's conversation id must not leak or append
    r = cb.post("/api/nova/chat", {"message": "hello", "conversation_id": cid})
    assert r.status_code == 404
    r = cb.post("/query", {"query": QUESTION_KNOWN, "conversation_id": cid})
    assert r.get_json()["conversation_id"] != cid


def test_conversation_memory_never_mixes_users(ctx):
    ca, cb, a, b = two(ctx)
    ca.post("/api/nova/chat", {"message": "How do I connect to the office VPN? my secret project name is BLUEFALCON"})
    j = cb.post("/api/nova/chat", {"message": "and on mac?"}).get_json()
    assert "BLUEFALCON" not in str(j) and not any("follow-up" in t.get("action", "") for t in j["trace"])


def test_employee_cannot_see_another_employees_ticket(ctx):
    ca, cb, a, b = two(ctx)
    code = ca.post("/api/nova/chat", {"message": QUESTION_UNKNOWN}).get_json()["ticket"]["ticket_id"]
    assert cb.get(f"/api/tickets/{code}").status_code == 404
    assert cb.get(f"/tickets/{code}").status_code == 200 and b"flickers" not in cb.get(f"/tickets/{code}").data
    assert code not in [t["ticket_id"] for t in cb.get("/api/tickets").get_json()["tickets"]]
    for path, body in ((f"/api/tickets/{code}/comments", {"body": "x"}), (f"/api/tickets/{code}/status", {"status": "Closed"}),
                       (f"/api/tickets/{code}/feedback", {"helpfulness": 5, "satisfaction": 5})):
        assert cb.post(path, body).status_code == 404


def test_employee_cannot_use_admin_endpoints(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    for method, url in (("get", "/api/admin/insights"), ("get", "/api/admin/ticket-insights"), ("get", "/api/knowledge/candidates"),
                        ("get", "/api/admin/profile-requests"), ("post", "/api/admin/sla/sweep"), ("get", "/api/admin/sla/rules"),
                        ("post", "/api/admin/announcements"), ("post", "/api/admin/knowledge/bulk-publish"),
                        ("post", "/api/knowledge/POL0001/versions"), ("get", "/api/admin/feedback")):
        r = getattr(c, method)(url)
        assert r.status_code == 403, (url, r.status_code)


def test_employee_cannot_approve_knowledge_or_publish(ctx):
    db = ctx.db()
    c = ctx.client(employees(db, 1)[0].employee_code)
    assert c.post("/api/knowledge/candidates/1/approve", {}).status_code == 403
    p = db.scalar(select(Policy).where(Policy.source_type != "project_seed"))
    assert c.post(f"/api/knowledge/{p.policy_code}/versions/1/approve", {}).status_code == 403


def test_admin_cannot_touch_unassigned_ticket_or_other_specialisation_review(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    t = TicketAgent(db, ctx.app.config).create_ticket(emp, "hardware: docking station does not charge", "Hardware and laptop support")
    db.commit()
    stranger = admin_for(db, "Finance/Procurement").user
    c = ctx.client(stranger.employee_code)
    assert c.get(f"/api/tickets/{t.ticket_code}").status_code == 404
    assert c.post(f"/api/tickets/{t.ticket_code}/status", {"status": "Resolved", "note": "I will resolve this anyway please"}).status_code == 404
    assert c.post(f"/api/tickets/{t.ticket_code}/reassign", {"admin_code": "ADM0001"}).status_code == 404


def test_only_supervisors_reassign_and_manage_sla(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    t = TicketAgent(db, ctx.app.config).create_ticket(emp, "hardware: monitor flickers badly", "Hardware and laptop support")
    db.commit()
    owner = ctx.client(t.assigned_admin.user.employee_code)
    assert owner.post(f"/api/tickets/{t.ticket_code}/reassign", {"admin_code": "ADM0001"}).status_code == 403
    assert owner.post("/api/admin/sla/sweep").status_code == 403
    assert owner.post("/api/admin/knowledge/bulk-publish", {"confirm": "I have reviewed these policies"}).status_code == 403
    sup = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    target = next(a for a in __import__("backend.agents.routing_agent", fromlist=["x"]).RoutingAgent(db).eligible_admins("Hardware")
                  if a.id != t.assigned_admin_id)
    assert sup.post(f"/api/tickets/{t.ticket_code}/reassign", {"admin_code": target.admin_code}).status_code == 200
    assert sup.post("/api/admin/sla/sweep").status_code == 200


def test_admin_cannot_read_employee_conversations(ctx):
    ca, cb, a, b = two(ctx)
    cid = ca.post("/api/nova/chat", {"message": QUESTION_KNOWN}).get_json()["conversation_id"]
    adm = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    assert adm.get(f"/api/conversations/{cid}").status_code == 404 and adm.get(f"/conversations/{cid}").status_code == 404


def test_admin_insights_do_not_expose_employee_identity(ctx):
    ca, cb, a, b = two(ctx)
    ca.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    sup = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    blob = str(sup.get("/api/admin/insights").get_json()) + str(sup.get("/api/admin/ticket-insights").get_json())
    assert a.employee_code not in blob and a.email not in blob and "pbkdf2" not in blob and "scrypt" not in blob and "password_hash" not in blob


def test_employee_directory_never_exposes_password_hashes(ctx):
    sup = ctx.client(SUPERVISOR, SUPERVISOR_PW)
    html = sup.get("/admin/employees").data.decode()
    assert "pbkdf2" not in html and "scrypt" not in html and "password_hash" not in html


def test_notification_cross_user_access_blocked(ctx):
    ca, cb, a, b = two(ctx)
    ca.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    nid = ca.get("/api/notifications").get_json()["notifications"][0]["id"]
    assert cb.post(f"/api/notifications/{nid}/read", {}).status_code == 404 and cb.delete(f"/api/notifications/{nid}").status_code == 404


# ---------------------------------------------------------------- CSRF / headers / sessions
def test_csrf_required_for_state_changing_requests(ctx):
    e = employees(ctx.db(), 1)[0]
    c = ctx.client()
    c.login(e.employee_code, "Test-Pass-123")
    assert c.c.post("/api/nova/chat", json={"message": "hello"}).status_code == 400                   # no token
    assert c.c.post("/api/nova/chat", json={"message": "hello"}, headers={"X-CSRF-Token": "forged"}).status_code == 400
    assert c.c.post("/query", json={"query": "hello"}).status_code == 400
    assert c.post("/api/nova/chat", {"message": "hello"}).status_code == 200                          # correct token
    assert ctx.client().c.post("/login", data={"employee_id": e.employee_code, "password": "Test-Pass-123"}).status_code == 400


def test_security_headers_and_cookie_flags(ctx):
    c = ctx.client()
    r = c.get("/login")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    cookie = r.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert ctx.client(employees(ctx.db(), 1)[0].employee_code).get("/api/tickets").headers["Cache-Control"] == "no-store"


def test_production_refuses_to_start_without_secret_key(monkeypatch, tmp_path):
    from backend.app import create_app
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app({"APP_ENV": "production", "SECRET_KEY": None, "DATABASE_URL": f"sqlite:///{tmp_path/'x.db'}"})


def test_session_cookie_secure_flag_in_production(tmp_path):
    from backend.app import create_app
    app = create_app({"APP_ENV": "production", "SECRET_KEY": "k", "COOKIE_SECURE": True, "DATABASE_URL": f"sqlite:///{tmp_path/'y.db'}"})
    assert app.config["SESSION_COOKIE_SECURE"] is True and app.config["SESSION_COOKIE_HTTPONLY"] is True


def test_deactivating_a_user_kills_their_existing_session(ctx):
    db = ctx.db()
    e = employees(db, 1)[0]
    c = ctx.client(e.employee_code)
    assert c.get("/api/tickets").status_code == 200
    db = ctx.db()                                   # the request teardown closed the old session; re-load the user
    db.get(User, e.id).status = "suspended"
    db.commit()
    assert c.get("/api/tickets").status_code == 401


# ---------------------------------------------------------------- injection
INJECTIONS = ["' OR '1'='1", "'; DROP TABLE users; --", "1; SELECT * FROM users", "\" OR 1=1 --", "%' UNION SELECT password_hash FROM users --"]


def test_sql_injection_in_login_search_and_chat(ctx):
    for payload in INJECTIONS:
        assert ctx.client().login(payload, payload).status_code == 200                                # no session
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    for payload in INJECTIONS:
        assert c.get("/api/knowledge", query_string={"q": payload, "category": payload}).status_code == 200
        assert c.get("/api/tickets", query_string={"status": payload}).status_code == 200
        assert c.get(f"/api/tickets/{payload}").status_code == 404
        r = c.post("/api/nova/chat", {"message": payload})
        assert r.status_code == 200
    assert ctx.db().scalar(select(User).limit(1)) is not None                                           # table still exists


def test_xss_payload_is_stored_inert_and_page_output_is_escaped(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    c = ctx.client(emp.employee_code)
    xss = "<script>alert('xss')</script> my laptop is broken"
    j = c.post("/api/nova/chat", {"message": xss}).get_json()
    code = j["ticket"]["ticket_id"] if j.get("ticket") else None
    if code is None:
        code = TicketAgent(db, ctx.app.config).create_ticket(emp, xss, "Hardware and laptop support").ticket_code
        db.commit()
    for url in (f"/tickets/{code}", "/my-tickets"):
        assert b"<script>alert('xss')</script>" not in c.get(url).data
    owner = db.scalar(select(Ticket).where(Ticket.ticket_code == code)).assigned_admin
    if owner:
        assert b"<script>alert('xss')</script>" not in ctx.client(owner.user.employee_code).get(f"/admin/tickets/{code}").data


def test_profile_name_requests_reject_markup(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert c.post("/api/me/change-requests", {"field": "first_name", "value": "<img src=x onerror=alert(1)>"}).status_code == 400


# ---------------------------------------------------------------- file upload
def img(fmt="PNG", size=(40, 40)):
    b = io.BytesIO()
    Image.new("RGB", size, "red").save(b, fmt)
    b.seek(0)
    return b


def upload(c, data, name="a.png"):
    return c.c.post("/api/me/avatar", data={"photo": (data, name)}, headers=c._h(), content_type="multipart/form-data")


def test_valid_avatar_upload_is_reencoded_with_server_chosen_name(ctx):
    db = ctx.db()
    e = employees(db, 1)[0]
    c = ctx.client(e.employee_code)
    assert upload(c, img("PNG"), "../../evil name.png").status_code == 200
    db.expire_all()
    p = db.get(User, e.id).profile
    assert p.avatar_type == "upload" and re.fullmatch(r"[0-9a-f]{32}\.png", p.avatar_path)
    assert os.path.exists(os.path.join(ctx.app.config["UPLOAD_DIR"], p.avatar_path))
    served = c.get(f"/api/avatar/{e.employee_code}")
    assert served.status_code == 200 and served.mimetype == "image/png"
    assert ctx.client().get(f"/api/avatar/{e.employee_code}").status_code == 401                    # login required


@pytest.mark.parametrize("payload,name", [(io.BytesIO(b"<?php system($_GET['c']); ?>"), "shell.php.png"),
                                          (io.BytesIO(b"GIF89a<script>alert(1)</script>"), "x.gif"),
                                          (io.BytesIO(b"%PDF-1.4 fake"), "doc.png"),
                                          (io.BytesIO(b""), "empty.png")])
def test_non_image_uploads_rejected(ctx, payload, name):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert upload(c, payload, name).status_code == 400
    assert not os.path.exists(ctx.app.config["UPLOAD_DIR"]) or os.listdir(ctx.app.config["UPLOAD_DIR"]) == []


def test_disallowed_image_type_and_oversize_rejected(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert upload(c, img("GIF"), "a.gif").status_code == 400
    ctx.app.config["MAX_CONTENT_LENGTH"] = 2000
    assert upload(c, img("PNG", (800, 800)), "big.png").status_code in (413, 400)


def test_avatar_choice_validated(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert c.post("/api/me/profile", {"avatar_type": "male"}).status_code == 200
    assert c.post("/api/me/profile", {"avatar_type": "../../etc/passwd"}).status_code == 400
    assert c.post("/api/me/profile", {"bio": "x" * 501}).status_code == 400


# ---------------------------------------------------------------- secrets & audit
def test_no_secrets_committed_and_env_is_ignored():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    gi = open(os.path.join(root, ".gitignore")).read()
    for needle in (".env", "instance/", "database/*.db"):
        assert needle in gi
    env_example = open(os.path.join(root, ".env.example")).read()
    assert "LLM_API_KEY=" in env_example and not re.search(r"LLM_API_KEY=\S", env_example)
    assert "DATABASE_URL" in env_example


def test_sensitive_actions_are_audited(ctx):
    db = ctx.db()
    e = employees(db, 1)[0]
    c = ctx.client()
    c.login(e.employee_code, "Test-Pass-123")
    c.post("/api/nova/chat", {"message": QUESTION_UNKNOWN})
    actions = {a.action for a in db.scalars(select(AuditLog))}
    assert {"auth.login", "ticket.created"} <= actions
