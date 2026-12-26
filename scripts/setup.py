"""One-command database setup for a fresh installation.

    python -m scripts.setup                 # migrate + audit + import seed_data (random temporary passwords); nothing is published
    python -m scripts.setup --demo          # demo/test only: publish the unflagged project-seed articles WITHOUT review (synthetic/conflicting dataset policies stay unpublished)
    python -m scripts.setup --skip-models   # do not download embedding models

Steps: (1) `alembic upgrade head`  (2) audit + import seed_data/  (3) optional demo publication  (4) model download.
Idempotent. One-off temporary passwords are written ONCE to instance/initial_credentials.csv (mode 0600, git-ignored);
every account must choose its own password at first sign-in.
"""
import argparse
import json
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig

from backend.config import INSTANCE_DIR, ROOT, Config
from database import importer
from database.session import init_engine, session_scope


def migrate():
    cfg = AlembicConfig(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="Publish unflagged project-seed articles for immediate demonstration")
    ap.add_argument("--skip-models", action="store_true", help="Backward compatibility flag")
    ap.add_argument("--supervisors", default="ADM0001", help="Supervisor administrator codes (comma-separated)")
    ap.add_argument("--password-mode", choices=("random", "fixed"), default="random")
    ap.add_argument("--default-password", help="Default password when password-mode is fixed")
    ap.add_argument("--bootstrap-admin", action="store_true", help="Bootstrap and display initial supervisor credentials directly")
    ap.add_argument("--reset-credentials", action="store_true", help="Regenerate temporary credentials for existing accounts into initial_credentials.csv")
    a = ap.parse_args(argv)
    cfg = Config.load()
    print(f"Database: {cfg['DATABASE_URL'].split('@')[-1]}")
    migrate()
    init_engine(cfg["DATABASE_URL"])
    cred = INSTANCE_DIR / "initial_credentials.csv"
    with session_scope() as db:
        res = importer.import_dataset_bundle(
            db, ROOT / "seed_data", password_mode=a.password_mode, default_password=a.default_password, credentials_out=cred,
            supervisors=tuple(x.strip() for x in a.supervisors.split(",") if x.strip()), publish_policies=a.demo,
            refresh_existing_credentials=a.reset_credentials)
    print(json.dumps(res["imported"], indent=2))
    for w in res["audit"]["warnings"]:
        print("  note:", w)

    cred_count = res["imported"].get("credentials_written", 0)
    skipped_emp = res["imported"].get("employees_skipped_existing", 0)

    if cred_count > 0 and cred.exists():
        print(f"\nTemporary credentials ({cred_count} accounts) written to {cred} (mode 0600).")
        print(f"Sign in at /login with an Employee ID (e.g. EMP0001) or Admin ID (e.g. {a.supervisors.split(',')[0]})")
        print("and the temporary password from that file; you will be asked to choose a new password upon first sign-in.")
    elif skipped_emp > 0:
        print(f"\nExisting accounts preserved ({skipped_emp} employees skipped). Passwords were NOT modified.")
        if cred.exists():
            print(f"Existing credentials file preserved at {cred}.")
        print("To generate or reset credentials for a specific account, run:")
        print("  python -m scripts.reset_password <LOGIN_ID>")
        print("To bootstrap an initial administrator account, run:")
        print("  python -m scripts.bootstrap_admin")

    if a.bootstrap_admin:
        from scripts.bootstrap_admin import bootstrap_admin
        sup_code = a.supervisors.split(",")[0].strip()
        info = bootstrap_admin(sup_code)
        print("\n" + "=" * 60)
        print("  INITIAL ADMINISTRATOR BOOTSTRAP")
        print("=" * 60)
        print(f"  Admin ID:           {info['admin_code']}")
        print(f"  Employee ID:        {info['employee_code']}")
        print(f"  Sign-in URL:        /login?role=admin")
        print(f"  Temporary Password: {info['temporary_password']}")
        print(f"  Must Change PW:     Yes (enforced on first login)")
        print("=" * 60)

    print("\nNext: python run.py")


if __name__ == "__main__":
    main()
