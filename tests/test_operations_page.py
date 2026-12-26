# TESTS: supervisor Operations page (SLA rules + bulk publish)
from sqlalchemy import func, select

from database.models import Policy, PolicyVersion, SLARule
from tests.helpers import SUPERVISOR, admin_login_code, employees, supervisor_user


def test_operations_page_supervisor_only(ctx):
    db = ctx.db()
    assert ctx.client(SUPERVISOR).get("/admin/operations").status_code == 200
    assert ctx.client(admin_login_code(db)).get("/admin/operations").status_code == 302      # regular admin: bounced
    assert ctx.client(employees(db, 1)[0].employee_code).get("/admin/operations").status_code == 302
    assert ctx.client().get("/admin/operations").status_code == 302


def test_sla_rule_edit_from_page_changes_deadlines_and_validates(ctx):
    db = ctx.db()
    sup = ctx.client(SUPERVISOR)
    rule = db.scalar(select(SLARule).where(SLARule.priority == "Medium"))
    assert sup.c.put("/api/admin/sla/rules", json={"id": rule.id, "resolution_minutes": 60}, headers=sup._h()).status_code == 200
    db.expire_all()
    assert db.get(SLARule, rule.id).resolution_minutes == 60
    assert sup.c.put("/api/admin/sla/rules", json={"id": rule.id, "resolution_minutes": -5}, headers=sup._h()).status_code == 400
    assert sup.c.put("/api/admin/sla/rules", json={"id": rule.id, "resolution_minutes": "soon"}, headers=sup._h()).status_code == 400


def test_bulk_publish_requires_confirmation_and_supervisor(ctx):
    db = ctx.db()
    from backend.knowledge import policy_service as ps
    from database.models import User
    admin = supervisor_user(db)
    for i in range(3):
        ps.create_policy(db, title=f"Bulk candidate number {i}", content="x", status="PENDING_REVIEW", actor=admin, source_type="bulk_test")
    db.commit()
    sup = ctx.client(SUPERVISOR)
    assert b"bulk_test" in sup.get("/admin/operations").data
    assert sup.post("/api/admin/knowledge/bulk-publish", {"source_type": "bulk_test"}).status_code == 400          # no confirmation
    assert ctx.client(admin_login_code(db)).post("/api/admin/knowledge/bulk-publish", {"source_type": "bulk_test", "confirm": "I have reviewed these policies"}).status_code == 403
    r = sup.post("/api/admin/knowledge/bulk-publish", {"source_type": "bulk_test", "confirm": "I have reviewed these policies"})
    assert r.get_json()["published"] == 3
    assert db.scalar(select(func.count(Policy.id)).where(Policy.source_type == "bulk_test", Policy.published_version_id.is_not(None))) == 3
