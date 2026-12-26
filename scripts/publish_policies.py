"""Bulk-publish imported policies after human review (audited). NOTHING is published by the importer.

    python -m scripts.publish_policies --reviewer ADM001 --source-type dataset --category "Password and account access" \
        --confirm "I have reviewed these policies"

The supplied dataset policies are labelled synthetic/demo content; publishing them is a deliberate decision.
"""
import argparse

from sqlalchemy import select

from backend.config import Config
from backend.knowledge import kb_quality as kq
from backend.knowledge import policy_service as ps
from backend.services.audit import audit
from database.models import Policy, PolicyVersion, User
from database.session import init_engine, session_scope


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reviewer", required=True, help="employee_code of a supervisor admin")
    ap.add_argument("--source-type")
    ap.add_argument("--category")
    ap.add_argument("--confirm", required=True)
    a = ap.parse_args()
    if a.confirm != "I have reviewed these policies":
        raise SystemExit("--confirm must be exactly: I have reviewed these policies")
    init_engine(Config.load()["DATABASE_URL"])
    with session_scope() as db:
        rev = db.scalar(select(User).where(User.employee_code == a.reviewer))
        if not (rev and rev.admin_profile and rev.admin_profile.can_view_all):
            raise SystemExit("reviewer must be a supervisor admin")
        q = select(Policy, PolicyVersion).join(PolicyVersion, PolicyVersion.policy_id == Policy.id).where(
            PolicyVersion.status.in_(("DRAFT", "PENDING_REVIEW")), Policy.published_version_id.is_(None))
        if a.source_type:
            q = q.where(Policy.source_type == a.source_type)
        if a.category:
            q = q.join(ps.PolicyCategory, ps.PolicyCategory.id == Policy.category_id).where(ps.PolicyCategory.name == a.category)
        n = blocked = 0
        for p, v in db.execute(q).unique().all():
            if kq.has_open_blocking_flag(db, p):         # which member of a conflict group goes live is a human decision
                blocked += 1
                continue
            ps.approve_and_publish(db, v, rev, "bulk publish (CLI)")
            n += 1
        audit(db, "policy.bulk_published", rev, "policy", None, {"count": n, "via": "cli"})
    print(f"published {n} policies; skipped {blocked} that sit in unresolved conflict groups "
          "(review them individually, or resolve the group: python -m scripts.kb_quality resolve-group ...)")


if __name__ == "__main__":
    main()
