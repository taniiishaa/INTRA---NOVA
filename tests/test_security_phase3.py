# ============================================================
# TESTS: Phase 3 security review - systematic route authorization sweep, unauthorized-publishing matrix, input validation on the
# NOVA and knowledge-quality APIs, XSS in the review screens, secret/sensitive-data exposure, log hygiene, NUL characters.
# These complement tests/test_security.py (IDOR, CSRF, headers, injection, uploads, sessions), which still run unchanged.
# ============================================================
import logging
import re

import pytest
from sqlalchemy import select

from backend.agents.kb_agent import can_review
from backend.knowledge import kb_quality as kq, policy_service as ps
from database.models import AdminProfile, PolicyCategory, PolicyReviewFlag, User
from tests.helpers import admin_login_code, supervisor_user
from tests.test_kb_phase2 import FUTURE, NOTE, mk

DENIED = (302, 401, 403)
# Routes that are public BY DESIGN: marketing pages, sign-in and the (UI-only) password-reset request form.
PUBLIC = {("GET", "/"), ("GET", "/about"), ("GET", "/how-it-works"), ("GET", "/overview"), ("GET", "/team"),
          ("GET", "/technologies"), ("GET", "/login"), ("POST", "/login"), ("GET", "/forgot-password"), ("POST", "/forgot-password")}


def _fill(rule: str) -> str:
    return re.sub(r"<(?:int:)?\w+>", lambda m: "1" if "int:" in m.group(0) else "X", rule)


def _rules(app):
    for r in sorted(app.url_map.iter_rules(), key=str):
        if str(r).startswith("/static"):
            continue
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            yield m, str(r)


# ================================================================== authorization sweep
def test_every_route_denies_anonymous_users_unless_explicitly_public(ctx):
    anon = ctx.client()
    leaks = []
    for method, rule in _rules(ctx.app):
        if (method, rule) in PUBLIC:
            continue
        token = anon.token()                                        # fresh token: a CSRF rejection must not mask a missing login check
        r = anon.c.open(_fill(rule), method=method, json={} if method != "GET" else None, headers={"X-CSRF-Token": token})
        if r.status_code not in DENIED:
            leaks.append((method, rule, r.status_code))
    assert not leaks, f"routes reachable without authentication: {leaks}"


def test_the_public_list_is_exactly_what_is_reachable_without_login(ctx):
    anon = ctx.client()
    reachable = set()
    for method, rule in PUBLIC:
        token = anon.token()
        r = anon.c.open(_fill(rule), method=method, data={"csrf_token": token} if method == "POST" else None, headers={"X-CSRF-Token": token})
        assert r.status_code < 500, (method, rule)
        reachable.add((method, rule))
    assert reachable == PUBLIC


def test_employees_are_denied_on_every_admin_route(ctx):
    emp = ctx.client("EMP0001")
    leaks = []
    for method, rule in _rules(ctx.app):
        if rule.startswith(("/admin", "/api/admin", "/api/management", "/management")):
            r = emp.c.open(_fill(rule), method=method, json={} if method != "GET" else None, headers=emp._h())
            if r.status_code not in DENIED:
                leaks.append((method, rule, r.status_code))
    assert not leaks, f"admin routes an employee can reach: {leaks}"


def test_admins_cannot_use_employee_only_nova_endpoints(ctx):
    adm = ctx.client("ADM0001")
    assert adm.post("/api/nova/chat", {"message": "hello"}).status_code == 403
    assert adm.post("/query", {"query": "hello"}).status_code == 403


# ================================================================== unauthorized policy publishing
def _restricted_admin(db):
    """An admin who may NOT review some category, plus pending policies in that category."""
    sup = supervisor_user(db)
    limited = db.scalar(select(User).join(AdminProfile, AdminProfile.user_id == User.id).where(AdminProfile.admin_code == admin_login_code(db)))
    cat = next((c for c in db.scalars(select(PolicyCategory)) if not can_review(limited, c)), None)
    assert cat is not None, "dataset should contain a category the limited admin cannot review"
    p = ps.create_policy(db, policy_code="KBS001", category=cat, title="Quokka vault rule", content="quokka vault", short_answer="quokka vault",
                         status="PENDING_REVIEW", actor=sup, source_type="kbtest")
    ps.create_policy(db, policy_code="KBS002", category=cat, title="Quokka vault rule two", content="quokka vault two", short_answer="two",
                     status="PENDING_REVIEW", actor=sup, source_type="kbtest")
    for code in ("KBS001", "KBS002"):
        db.add(PolicyReviewFlag(policy_code=code, flag_type=kq.CONFLICT, group_key="sec|quokka", detail="t"))
    db.add(PolicyReviewFlag(policy_code="KBS001", flag_type=kq.GENERIC, group_key="", detail="t"))
    db.flush()
    return limited, p


def test_nobody_without_review_rights_can_publish_reject_or_close_anything(ctx):
    db = ctx.db()
    limited, p = _restricted_admin(db)
    number = p.versions[-1].version_number
    db.commit()
    emp, lim = ctx.client("EMP0001"), ctx.client(admin_login_code(db))
    flag_id = db.scalar(select(PolicyReviewFlag.id).where(PolicyReviewFlag.policy_code == "KBS001", PolicyReviewFlag.flag_type == kq.GENERIC))
    attempts = [
        ("post", f"/api/knowledge/KBS001/versions/{number}/approve", {"note": NOTE}),
        ("post", f"/api/knowledge/KBS001/versions/{number}/reject", {"note": NOTE}),
        ("post", "/api/knowledge/KBS001/versions", {"short_answer": "tampered"}),
        ("post", "/api/admin/kb/policies/KBS001/review", {"action": "approve_publish", "note": NOTE, "confirm_generic": True}),
        ("post", "/api/admin/kb/policies/KBS001/review", {"action": "set_review_date", "note": NOTE, "review_date": FUTURE}),
        ("post", "/api/admin/kb/policies/KBS001/review", {"action": "revise", "note": NOTE, "fields": {"short_answer": "tampered"}}),
        ("post", "/api/admin/kb/groups/resolve", {"key": "sec|quokka", "note": NOTE}),
        ("post", f"/api/admin/kb/flags/{flag_id}/resolve", {"note": NOTE}),
    ]
    for who, client in (("employee", emp), ("limited admin", lim)):
        for _, url, body in attempts:
            r = client.post(url, body)
            assert r.status_code in (401, 403), (who, url, r.status_code, r.get_data(as_text=True)[:100])
    db.expire_all()
    pol = ps.get_policy_by_code(db, "KBS001")
    assert pol.published_version is None and pol.versions[-1].status == "PENDING_REVIEW" and len(pol.versions) == 1
    assert len(kq.open_flags(db, kq.CONFLICT)) >= 2 and any(f.policy_code == "KBS001" for f in kq.open_flags(db, kq.GENERIC))
    # control: a supervisor can still do it (the guard is about rights, not a broken endpoint)
    assert ctx.client("ADM0001").post("/api/admin/kb/policies/KBS001/review", {"action": "reject", "note": NOTE}).status_code == 200


def test_review_actions_by_an_unauthorised_reviewer_leave_no_audit_trace_of_success(ctx):
    from database.models import AuditLog
    db = ctx.db()
    _restricted_admin(db)
    db.commit()
    lim = ctx.client(admin_login_code(db))
    lim.post("/api/admin/kb/policies/KBS001/review", {"action": "approve_publish", "note": NOTE, "confirm_generic": True})
    db.expire_all()
    acts = {a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_id == "KBS001"))}
    assert not acts & {"policy.approved", "policy.published", "policy.rejected"}


# ================================================================== input validation
@pytest.mark.parametrize("message", [
    None, 123, ["a"], {"a": 1}, "", "    ",
    pytest.param("x" * 50_000, id="long_50k"),
    "\x00\x01 control",
    pytest.param("a" * 10 + "\n" * 5000, id="newlines_5k")
])
def test_chat_rejects_or_safely_handles_hostile_messages(ctx, message):
    emp = ctx.client("EMP0001")
    for url, body in (("/api/nova/chat", {"message": message}), ("/query", {"query": message})):
        r = emp.post(url, body)
        assert r.status_code < 500, (url, repr(message)[:30], r.status_code)
        assert r.is_json


@pytest.mark.parametrize("body", [
    {"action": None, "note": NOTE}, {"action": ["approve_publish"], "note": NOTE}, {"action": "approve_publish", "note": ["x"] * 20},
    {"action": "approve_publish", "note": "n" * 100_000}, {"action": "revise", "note": NOTE, "fields": ["a"]},
    {"action": "revise", "note": NOTE, "fields": {"solution_steps": 123}}, {"action": "set_review_date", "note": NOTE, "review_date": 20301231},
    {"action": "set_review_date", "note": NOTE, "review_date": "2030-13-45"}, {"action": "DROP TABLE policies; --", "note": NOTE}, "not a dict"])
def test_review_endpoint_rejects_garbage_with_a_clean_400(ctx, body):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBS101", "Ferret rule", "ferret rule")
    db.commit()
    adm = ctx.client("ADM0001")
    r = adm.c.post("/api/admin/kb/policies/KBS101/review", json=body, headers=adm._h())
    assert r.status_code in (400, 422) and r.is_json and "error" in r.get_json(), r.get_data(as_text=True)[:200]
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBS101").versions[-1].status == "PENDING_REVIEW"


def test_review_endpoint_rejects_non_json_bodies(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBS102", "Ferret rule b", "ferret rule b")
    db.commit()
    adm = ctx.client("ADM0001")
    r = adm.c.post("/api/admin/kb/policies/KBS102/review", data="action=reject&note=" + NOTE, headers=adm._h())
    assert r.status_code in (400, 415) and r.status_code < 500


@pytest.mark.parametrize("url", ["/api/admin/kb/flags?limit=abc", "/api/admin/kb/flags?limit=-5&type=%3Cscript%3E", "/api/admin/kb/flags?status=%27%3B--&type=GENERIC_STEPS",
                                 "/api/admin/kb/flags?limit=99999999999999999999", "/api/admin/kb/groups?status=abc",
                                 "/api/admin/kb/groups/detail?key=" + "k" * 10_000, "/api/admin/kb/groups/detail", "/admin/knowledge-quality/group?key=%3Cscript%3E"])
def test_admin_read_endpoints_survive_hostile_parameters(ctx, url):
    r = ctx.client("ADM0001").get(url)
    assert r.status_code < 500, (url, r.status_code)


def test_group_resolution_rejects_unknown_status_values(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    for c in ("KBS201", "KBS202"):
        mk(db, admin, c, f"Lynx {c}", f"lynx {c}", flags=[(kq.CONFLICT, "sec|lynx")])
    db.commit()
    adm = ctx.client("ADM0001")
    assert adm.post("/api/admin/kb/groups/resolve", {"key": "sec|lynx", "note": NOTE, "status": "HACKED"}).status_code == 400
    assert adm.post("/api/admin/kb/groups/resolve", {"key": "sec|lynx", "note": NOTE, "status": "DISMISSED"}).status_code == 200


# ================================================================== XSS in the review screens
def test_markup_in_policy_text_notes_and_flags_is_escaped_on_every_review_page(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    evil = "<script>alert('xss')</script><img src=x onerror=alert(1)>"
    for c in ("KBS301", "KBS302"):
        p = mk(db, admin, c, f"Evil {evil}", f"evil {evil}", flags=[(kq.CONFLICT, "sec|evil"), (kq.GENERIC, "")],
               steps=f"Step 1: {evil}", prerequisites=evil, escalation_conditions=evil)
        p.versions[-1].change_note = evil
    db.add(PolicyReviewFlag(policy_code="KBS301", flag_type=kq.SYNTHETIC, group_key="", detail=evil))
    db.commit()
    adm = ctx.client("ADM0001")
    for url in ("/admin/knowledge-quality", "/admin/knowledge-quality/group?key=sec%7Cevil", "/admin/knowledge-quality/policy/KBS301"):
        html = adm.get(url).get_data(as_text=True)
        assert "<script>alert('xss')" not in html and "onerror=alert(1)>" not in html, url
    assert "&lt;script&gt;" in adm.get("/admin/knowledge-quality/policy/KBS301").get_data(as_text=True)
    j = adm.get("/api/admin/kb/flags?type=SYNTHETIC_CONTENT").get_json()
    assert any("<script>" in f["detail"] for f in j["flags"])


# ================================================================== sensitive-data exposure
SECRET = "sk-LIVE-DO-NOT-LEAK-0123456789"


def test_secrets_never_appear_in_pages_json_or_logs(ctx, caplog):
    ctx.app.config["LLM_API_KEY"] = SECRET
    ctx.app.config["SECRET_KEY_SENTINEL"] = SECRET
    caplog.set_level(logging.DEBUG)
    adm, emp = ctx.client("ADM0001"), ctx.client("EMP0001")
    bodies = []
    for client, urls in ((adm, ["/admin/dashboard", "/admin/knowledge-quality", "/api/admin/kb/summary", "/api/admin/kb/groups",
                                "/api/admin/insights", "/admin/settings"]),
                         (emp, ["/dashboard-overview", "/api/knowledge/POL0001", "/api/notifications"])):
        for u in urls:
            r = client.get(u)
            bodies.append((u, r.get_data(as_text=True)))
    emp.post("/api/nova/chat", {"message": "how do I reset my password"})
    for u, b in bodies:
        assert SECRET not in b, u
        assert not re.search(r'"(password_hash|password|api_key|llm_api_key)"\s*:', b), u
    assert SECRET not in caplog.text


def test_failed_logins_never_log_the_password_or_reveal_which_part_was_wrong(ctx, caplog):
    caplog.set_level(logging.DEBUG)
    pw = "Sup3r-Secret-Guess-987"
    c = ctx.client()
    r1 = c.login("EMP0001", password=pw)
    r2 = c.login("EMP9999", password=pw)
    assert pw not in caplog.text
    assert r1.status_code == r2.status_code                                                                   # same outcome for known and unknown ids
    t1, t2 = (re.search(r"(invalid|incorrect)[^<]{0,60}", x.get_data(as_text=True), re.I) for x in (r1, r2))
    assert (t1 and t1.group(0)) == (t2 and t2.group(0))


def test_employee_knowledge_views_do_not_expose_review_internals(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBS401", "Badger parking rule", "badger parking", status="PUBLISHED", flags=[(kq.UNREVIEWED, "")])
    p.published_version.change_note = "INTERNAL reviewer note: do not show"
    db.commit()
    emp = ctx.client("EMP0001")
    for body in (emp.get("/api/knowledge/KBS401").get_data(as_text=True), emp.get("/api/knowledge/search?q=badger+parking").get_data(as_text=True)):
        assert "INTERNAL reviewer note" not in body and "UNREVIEWED_PUBLISHED" not in body and "reviewed_by" not in body
    chat = emp.post("/api/nova/chat", {"message": "badger parking rule"}).get_data(as_text=True)
    assert "INTERNAL reviewer note" not in chat
    assert emp.get("/admin/knowledge-quality/policy/KBS401").status_code in DENIED


# ================================================================== NUL characters (PostgreSQL cannot store them; SQLite can)
def test_nul_characters_are_rejected_centrally_with_a_clean_400(ctx):
    emp, adm = ctx.client("EMP0001"), ctx.client("ADM0001")
    assert emp.post("/api/nova/chat", {"message": "hello\x00there"}).status_code == 400
    assert emp.post("/query", {"query": "hello\x00there"}).status_code == 400
    assert emp.c.post("/api/nova/chat", data='{"message": "hi \\u0000 there"}', content_type="application/json", headers=emp._h()).status_code == 400
    assert emp.get("/api/knowledge/search?q=abc%00def").status_code == 400
    assert adm.post("/api/admin/kb/policies/POL0001/review", {"action": "reject", "note": "a\x00bcdefghijkl"}).status_code == 400
    anon = ctx.client()
    token = anon.token()
    r = anon.c.post("/login", data={"employee_id": "EMP\x00001", "password": "x", "csrf_token": token}, headers={"X-CSRF-Token": token})
    assert r.status_code == 400
    assert emp.post("/api/nova/chat", {"message": "hello there"}).status_code == 200            # normal traffic is unaffected
