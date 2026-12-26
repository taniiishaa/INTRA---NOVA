"""Administrator-assisted password reset utility.

Usage:
    python -m scripts.reset_password <LOGIN_ID>
    python -m scripts.reset_password <LOGIN_ID> --password <NEW_TEMP_PASSWORD>

Accepts:
    * Employee ID (e.g. EMP0001, emp0001, emp1)
    * Admin ID (e.g. ADM0001, adm0001, adm1)
    * Company Email (e.g. employee@company.com)

Unlocks the account, clears failed login counts, resets password, and requires
the user to choose a new password upon subsequent sign in.
"""
from __future__ import annotations

import argparse
import sys
from sqlalchemy import func, select

from backend.auth.authentication import normalize_login_id
from backend.auth.passwords import hash_password, password_policy_errors
from backend.config import Config
from backend.services.audit import audit
from database.importer import gen_password
from database.models import AdminProfile, PasswordResetRequest, User, utcnow
from database.session import init_engine, session_scope


def reset_user_password(identifier: str, password: str | None = None, db=None) -> dict:
    raw = (identifier or "").strip()
    if not raw:
        raise ValueError("Missing login identifier.")

    code = normalize_login_id(raw)

    def _do_reset(session):
        user = None
        is_admin_id = False

        # 1. Try matching AdminProfile.admin_code
        ap = session.scalar(select(AdminProfile).where(AdminProfile.admin_code == code.upper()))
        if ap and ap.user:
            user = ap.user
            is_admin_id = True

        # 2. Try matching User.employee_code
        if not user:
            user = session.scalar(select(User).where(User.employee_code == code.upper()))

        # 3. Try matching User.email
        if not user:
            user = session.scalar(select(User).where(func.lower(User.email) == raw.lower()))

        if not user:
            raise ValueError(f"Account '{identifier}' was not found in the database.")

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
        user.status = "active"

        # Complete any open password reset requests for this user
        pending_requests = session.scalars(
            select(PasswordResetRequest).where(
                PasswordResetRequest.user_id == user.id,
                PasswordResetRequest.status == "PENDING"
            )
        ).all()
        for pr in pending_requests:
            pr.status = "COMPLETED"
            pr.reviewed_at = utcnow()
            pr.review_note = "Resolved via CLI reset_password script."

        audit(session, "auth.password_reset_by_operator", user, "user", user.employee_code, actor_label="cli")

        admin_code = user.admin_profile.admin_code if user.is_admin and user.admin_profile else None
        portal = "admin" if user.is_admin else "employee"
        login_id_hint = admin_code if (user.is_admin and admin_code) else user.employee_code

        return {
            "name": user.profile.full_name if user.profile else "User",
            "employee_code": user.employee_code,
            "admin_code": admin_code,
            "email": user.email,
            "role": "Administrator" if user.is_admin else "Employee",
            "portal": portal,
            "login_id": login_id_hint,
            "temporary_password": temp_pw,
            "must_change_password": True
        }

    if db is not None:
        return _do_reset(db)
    else:
        from database.session import _engine
        if _engine is None:
            init_engine(Config.load()["DATABASE_URL"])
        with session_scope() as session:
            return _do_reset(session)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reset account password and issue temporary credentials.")
    parser.add_argument("identifier", help="Employee ID (e.g. EMP0001), Admin ID (e.g. ADM0001), or Email")
    parser.add_argument("--password", help="Optional specific temporary password")
    args = parser.parse_args(argv)

    try:
        info = reset_user_password(args.identifier, args.password)
    except Exception as e:
        print(f"Password reset failed: {e}", file=sys.stderr)
        return 1

    print("\n" + "=" * 60)
    print("  INTRA — Password Reset Successful")
    print("=" * 60)
    print(f"  Account Name:       {info['name']}")
    print(f"  Account Role:       {info['role']}")
    print(f"  Employee Code:      {info['employee_code']}")
    if info['admin_code']:
        print(f"  Admin ID:           {info['admin_code']}")
    print(f"  Email:              {info['email']}")
    print(f"  Portal to Select:   {info['portal'].capitalize()} Portal")
    print(f"  Sign-in URL:        /login?role={info['portal']}")
    print(f"  Sign-in ID:         {info['login_id']}")
    print(f"  Temporary Password: {info['temporary_password']}")
    print(f"  Must Change at Login: Yes")
    print("=" * 60)
    print(f"The account is unlocked. Sign in at /login?role={info['portal']} with the credentials above.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
