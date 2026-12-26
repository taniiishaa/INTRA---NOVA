# ============================================================
# TESTS: AUTHENTICATION (database-backed, hashed passwords)
# ============================================================
from sqlalchemy import select

from backend.auth.authentication import is_admin
from backend.auth.passwords import hash_password, password_policy_errors, verify_password
from conftest import TEST_PASSWORD
from database.models import AuditLog, User
from tests.helpers import SUPERVISOR, admin_login_code, employees


def test_password_hashing_is_salted_and_verifiable():
    h1, h2 = hash_password("Sup3r-Secret"), hash_password("Sup3r-Secret")
    assert h1 != h2 and "Sup3r-Secret" not in h1
    assert verify_password(h1, "Sup3r-Secret") and not verify_password(h1, "wrong")


def test_password_policy():
    assert password_policy_errors("short1")
    assert password_policy_errors("onlyletters")
    assert not password_policy_errors("Good-pass-9")


def test_no_plaintext_passwords_in_database(ctx):
    db = ctx.db()
    hashes = [u.password_hash for u in db.scalars(select(User)).unique()]
    assert all(h.startswith(("pbkdf2:", "scrypt:")) for h in hashes)
    assert TEST_PASSWORD not in "".join(hashes)


def test_employee_and_admin_login_succeed(ctx):
    e = employees(ctx.db(), 1)[0]
    assert ctx.client().login(e.employee_code).headers["Location"].endswith("/dashboard")
    assert ctx.client().login(admin_login_code(ctx.db())).headers["Location"].endswith("/admin/dashboard")


def test_login_id_is_normalised_so_EMP001_and_ADM001_work(ctx):
    """The short forms EMP001 / ADM001 resolve to the dataset IDs EMP0001 / ADM0001."""
    assert ctx.client().login("emp001").status_code == 302
    assert ctx.client().login(" EMP1 ").status_code == 302
    r = ctx.client().login("ADM001")
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/dashboard")


def test_portals_are_separate_employee_id_vs_admin_id(ctx):
    db = ctx.db()
    emp, adm = employees(db, 1)[0], admin_login_code(db)
    assert ctx.client().login(emp.employee_code, role="admin").status_code == 200           # employee ID on the admin portal
    assert ctx.client().login(adm, role="employee").status_code == 200                     # admin ID on the employee portal
    admin_user = db.scalar(select(User).join(User.admin_profile).where(User.admin_profile.has(admin_code=adm)))
    assert ctx.client().login(admin_user.employee_code, role="employee").status_code == 200   # admins cannot use the employee portal
    assert ctx.client().login(adm, role="admin").status_code == 302


def test_no_social_or_oauth_login_anywhere(ctx):
    html = ctx.client().get("/login").data.decode().lower().replace("fonts.googleapis.com", "").replace("fonts.gstatic.com", "")
    for word in ("google", "github", "microsoft", "oauth", "sign up", "signup", "create account", "john123", "admin123"):
        assert word not in html, word
    for path in ("/signup", "/auth/google", "/auth/github", "/oauth/callback"):
        assert ctx.client().get(path).status_code == 404


def test_wrong_password_and_unknown_user_look_identical(ctx):
    e = employees(ctx.db(), 1)[0]
    a = ctx.client().login(e.employee_code, "wrong-password-1")
    b = ctx.client().login("EMP9999", "wrong-password-1")
    assert a.status_code == b.status_code == 200
    assert b"Invalid ID or password" in a.data and b"Invalid ID or password" in b.data


def test_account_locks_after_repeated_failures_and_is_audited(ctx):
    e = employees(ctx.db(), 1)[0]
    c = ctx.client()
    for _ in range(5):
        c.login(e.employee_code, "bad-password-1")
    r = c.login(e.employee_code, TEST_PASSWORD)             # correct password, but locked
    assert r.status_code == 200 and b"Too many failed attempts" in r.data
    assert ctx.db().scalar(select(AuditLog).where(AuditLog.action == "auth.login_blocked_locked"))


def test_inactive_suspended_and_departed_accounts_cannot_log_in(ctx):
    db = ctx.db()
    inactive = db.scalars(select(User).where(User.status.in_(("inactive", "suspended")), ~User.role.has(name="admin"))).unique().first()
    assert inactive is not None
    assert ctx.client().login(inactive.employee_code).status_code == 200
    e = employees(db, 1)[0]
    e.profile.employment_status = "resigned"
    db.commit()
    assert ctx.client().login(e.employee_code).status_code == 200


def test_no_public_signup(ctx):
    c = ctx.client()
    assert c.post("/signup", json={"name": "x"}).status_code in (400, 404, 405)
    assert c.get("/signup").status_code == 404


def test_pages_require_login_and_roles(ctx):
    anon = ctx.client()
    for url in ("/chat", "/admin/dashboard", "/my-tickets", "/notifications"):
        assert anon.get(url).status_code == 302
    assert anon.get("/api/tickets").status_code == 401
    emp = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert emp.get("/admin/dashboard").status_code == 302            # redirected away, no admin content
    assert emp.get("/api/admin/insights").status_code == 403
    adm = ctx.client(admin_login_code(ctx.db()))
    assert adm.get("/chat").status_code == 302                       # admins do not get the employee chat
    assert adm.post("/api/nova/chat", {"message": "hi"}).status_code == 403


def test_forced_password_change_then_new_password_works(ctx):
    db = ctx.db()
    e = employees(db, 1)[0]
    e.must_change_password = True
    db.commit()
    c = ctx.client()
    c.login(e.employee_code)
    assert c.get("/chat").headers["Location"].endswith("/change-password")
    assert c.post("/api/nova/chat", {"message": "hi"}).status_code == 403
    r = c.post("/api/me/password", {"current_password": TEST_PASSWORD, "new_password": "Brand-New-77"})
    assert r.status_code == 200
    assert c.get("/chat").status_code == 200
    assert ctx.client().login(e.employee_code, TEST_PASSWORD).status_code == 200     # old pw rejected (re-render)
    assert ctx.client().login(e.employee_code, "Brand-New-77").status_code == 302


def test_password_change_rejects_wrong_current_and_weak_new(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    assert c.post("/api/me/password", {"current_password": "nope-nope-1", "new_password": "Brand-New-77"}).status_code == 400
    assert c.post("/api/me/password", {"current_password": TEST_PASSWORD, "new_password": "weak"}).status_code == 400


def test_is_admin_helper():
    assert is_admin({"role": "Admin"}) and not is_admin({"role": "Employee"}) and not is_admin({})


def test_logout_clears_session(ctx):
    c = ctx.client(employees(ctx.db(), 1)[0].employee_code)
    c.get("/logout")
    assert c.get("/chat").status_code == 302


def test_invalid_admin_password_and_admin_portal_separation(ctx):
    adm = admin_login_code(ctx.db())
    r = ctx.client().login(adm, "wrong-admin-pass-1", role="admin")
    assert r.status_code == 200
    assert b"Invalid ID or password" in r.data


def test_email_login_for_employee_and_admin(ctx):
    db = ctx.db()
    emp = employees(db, 1)[0]
    # Employee logs in with company email
    r_emp = ctx.client().login(emp.email, role="employee")
    assert r_emp.status_code == 302 and r_emp.headers["Location"].endswith("/dashboard")

    # Admin logs in with company email
    adm = admin_login_code(db)
    admin_user = db.scalar(select(User).join(User.admin_profile).where(User.admin_profile.has(admin_code=adm)))
    r_adm = ctx.client().login(admin_user.email, role="admin")
    assert r_adm.status_code == 302 and r_adm.headers["Location"].endswith("/admin/dashboard")


def test_cli_reset_password_for_employee_and_admin(ctx):
    from scripts.reset_password import reset_user_password
    db = ctx.db()
    emp = employees(db, 1)[0]
    adm = admin_login_code(db)

    # 1. Reset employee password by EMP ID
    res_emp = reset_user_password(emp.employee_code, db=db)
    db.commit()
    assert res_emp["portal"] == "employee"
    assert res_emp["must_change_password"] is True
    # Verify login with new temporary password
    r1 = ctx.client().login(emp.employee_code, res_emp["temporary_password"], role="employee")
    assert r1.status_code == 302

    # 2. Reset admin password by ADM ID
    res_adm = reset_user_password(adm, db=db)
    db.commit()
    assert res_adm["portal"] == "admin"
    assert res_adm["admin_code"] == adm
    r2 = ctx.client().login(adm, res_adm["temporary_password"], role="admin")
    assert r2.status_code == 302


def test_account_lockout_and_recovery_via_reset(ctx):
    from scripts.reset_password import reset_user_password
    db = ctx.db()
    emp = employees(db, 1)[0]
    c = ctx.client()
    for _ in range(5):
        c.login(emp.employee_code, "bad-password-1")

    # Account is locked
    locked_res = c.login(emp.employee_code, TEST_PASSWORD)
    assert b"Too many failed attempts" in locked_res.data

    # Operator resets password
    res = reset_user_password(emp.employee_code, db=db)
    db.commit()
    # Login with new temporary password succeeds immediately
    unlocked_res = ctx.client().login(emp.employee_code, res["temporary_password"])
    assert unlocked_res.status_code == 302


def test_bootstrap_admin_utility(ctx):
    from scripts.bootstrap_admin import bootstrap_admin
    db = ctx.db()
    info = bootstrap_admin("ADM0001", db=db)
    db.commit()
    assert info["admin_code"] == "ADM0001"
    assert info["must_change_password"] is True
    c = ctx.client()
    r = c.login("ADM0001", info["temporary_password"], role="admin")
    # Initial login must redirect to /change-password
    assert r.status_code == 302 and r.headers["Location"].endswith("/change-password")
    # Change password
    r_chg = c.post("/api/me/password", {"current_password": info["temporary_password"], "new_password": "NewPermanentPass1"})
    assert r_chg.status_code == 200
    # Now dashboard loads cleanly
    assert c.get("/admin/dashboard").status_code == 200

