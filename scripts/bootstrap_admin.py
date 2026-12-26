"""Reliable Administrator Bootstrap Utility for INTRA.

Usage:
    python -m scripts.bootstrap_admin
    python -m scripts.bootstrap_admin --admin-code ADM0001
    python -m scripts.bootstrap_admin --admin-code ADM0001 --password MyTempPass123

This script guarantees a working supervisor administrator account without hardcoding
permanent credentials. It sets a secure one-time temporary password, flags the account
to require a password change on first login, resets any failed login counters or lockouts,
and outputs exact sign-in instructions for the admin portal.
"""
from __future__ import annotations

import argparse
import sys
from sqlalchemy import select

from backend.auth.passwords import hash_password, password_policy_errors
from backend.config import Config
from backend.services.audit import audit
from database.importer import gen_password
from database.models import AdminProfile, AdminSpecialization, Department, EmployeeProfile, Role, User
from database.session import init_engine, session_scope


def bootstrap_admin(admin_code: str = "ADM0001", password: str | None = None, db=None) -> dict:
    """Bootstrap or reset an administrator account safely."""
    admin_code = (admin_code or "ADM0001").strip().upper()

    def _do_bootstrap(session):
        # Check if admin profile exists
        ap = session.scalar(select(AdminProfile).where(AdminProfile.admin_code == admin_code))
        
        if ap is None:
            # Check if any admin exists or find designated employee
            admin_role = session.scalar(select(Role).where(Role.name == "admin"))
            if not admin_role:
                admin_role = Role(name="admin")
                session.add(admin_role)
                session.flush()

            # Find employee record (e.g. EMP0006 for ADM0001, or create one)
            u = session.scalar(select(User).where(User.employee_code == "EMP0006"))
            if u is None:
                # Create a bootstrap admin user
                u = User(
                    employee_code="EMP0001",
                    email="admin@intra.local",
                    role=admin_role,
                    status="active",
                    source="bootstrap"
                )
                session.add(u)
                session.flush()
                dept = session.scalar(select(Department).where(Department.name == "IT Support"))
                if not dept:
                    dept = Department(name="IT Support")
                    session.add(dept)
                    session.flush()
                u.profile = EmployeeProfile(
                    first_name="System",
                    surname="Administrator",
                    designation="Senior System Administrator",
                    department=dept,
                    phone="555-0100"
                )
                session.flush()
            else:
                u.role = admin_role

            ap = AdminProfile(
                user_id=u.id,
                admin_code=admin_code,
                availability_status="Available",
                workload_limit=30,
                can_view_all=True
            )
            session.add(ap)
            session.flush()
            spec = session.scalar(select(AdminSpecialization).where(
                AdminSpecialization.admin_id == ap.id,
                AdminSpecialization.specialization == "Access Management"
            ))
            if not spec:
                session.add(AdminSpecialization(admin_id=ap.id, specialization="Access Management"))

        user = ap.user
        user.status = "active"
        ap.can_view_all = True  # Ensure supervisor capabilities

        if password:
            errs = password_policy_errors(password)
            if errs:
                raise ValueError(f"Password does not meet policy: {errs[0]}")
            temp_pw = password
        else:
            temp_pw = gen_password()

        user.password_hash = hash_password(temp_pw)
        user.must_change_password = True
        user.failed_logins = 0
        user.locked_until = None

        audit(session, "auth.admin_bootstrapped", user, "admin_profile", ap.admin_code, actor_label="cli")

        return {
            "admin_code": ap.admin_code,
            "employee_code": user.employee_code,
            "name": user.profile.full_name if user.profile else "Administrator",
            "email": user.email,
            "temporary_password": temp_pw,
            "must_change_password": True
        }

    if db is not None:
        return _do_bootstrap(db)
    else:
        from database.session import _engine
        if _engine is None:
            init_engine(Config.load()["DATABASE_URL"])
        with session_scope() as session:
            return _do_bootstrap(session)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bootstrap or reset an initial administrator account.")
    parser.add_argument("--admin-code", default="ADM0001", help="Administrator Code (default: ADM0001)")
    parser.add_argument("--password", help="Optional specific temporary password (min 8 chars, letters+digits)")
    args = parser.parse_args(argv)

    try:
        info = bootstrap_admin(args.admin_code, args.password)
    except Exception as e:
        print(f"Error bootstrapping administrator: {e}", file=sys.stderr)
        return 1

    print("\n" + "=" * 62)
    print("  INTRA — Administrator Account Ready")
    print("=" * 62)
    print(f"  Administrator Name: {info['name']}")
    print(f"  Admin ID:           {info['admin_code']}")
    print(f"  Employee Code:      {info['employee_code']}")
    print(f"  Company Email:      {info['email']}")
    print(f"  Portal Selection:   Admin")
    print(f"  Sign-in URL:        /login?role=admin")
    print(f"  Temporary Password: {info['temporary_password']}")
    print(f"  Must Change at Login: Yes")
    print("=" * 62)
    print("Sign in at the Admin Portal (/login?role=admin) using the Admin ID and temporary password.")
    print("You will be required to choose a secure personal password immediately.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
