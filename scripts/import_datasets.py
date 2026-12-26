"""Audit + import seed_data/ (the supplied datasets) into DATABASE_URL.

    python -m scripts.import_datasets --dataset-dir ../INTRA_SYNTHETIC_DATASETS --audit-only
    python -m scripts.import_datasets --dataset-dir ../INTRA_SYNTHETIC_DATASETS --legacy
    python -m scripts.import_datasets ... --password-mode fixed --default-password 'Dev-Only-123'   (never in production)

Safe by default: a consistent backup of a SQLite database is taken first (skip with --no-backup), the knowledge-base audit
must pass, the whole import is ONE transaction (any error rolls everything back), it is repeatable (existing policies are
skipped and, if the source changed since import, reported as drift - never overwritten) and nothing is published.
The exact counts are also written to reports/kb/import_result.json.

Passwords: the dataset has NONE. Default mode `random` generates a one-off temporary password per account, stores
only the hash, forces a change at first login and writes the plaintext ONCE to instance/initial_credentials.csv (0600).
Run `alembic upgrade head` first on PostgreSQL (SQLite databases are auto-created).
"""
import argparse
import json
from pathlib import Path

from backend.config import INSTANCE_DIR, ROOT, Config
from database import importer
from database.models import Base
from database.session import get_engine, init_engine, session_scope


def write_audit(report, out):
    L = ["# Dataset audit", "", f"Counts: `{json.dumps(report['counts'])}`", "", "## Errors"]
    L += [f"- {e}" for e in report["errors"]] or ["- none"]
    L += ["", "## Warnings / handling decisions"] + [f"- {w}" for w in report["warnings"]] + [""]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    ap.add_argument("--audit-only", action="store_true")
    ap.add_argument("--supervisors", default="ADM0001", help="comma-separated admin IDs that get supervisor rights")
    ap.add_argument("--demo-publish", action="store_true", help="publish ALL imported policies without human review (demo/test only, audited)")
    ap.add_argument("--skip-demo-data", action="store_true", help="do not import demo tickets/conversations/candidates")
    ap.add_argument("--password-mode", choices=("random", "fixed"), default="random")
    ap.add_argument("--default-password")
    ap.add_argument("--no-flags", action="store_true", help="do not record knowledge-base audit flags (not recommended)")
    ap.add_argument("--no-backup", action="store_true", help="do not back up a SQLite database before importing")
    ap.add_argument("--credentials-out", default=str(INSTANCE_DIR / "initial_credentials.csv"))
    a = ap.parse_args()

    report = importer.audit_dataset_bundle(a.dataset_dir)
    write_audit(report, ROOT / "reports" / "dataset_audit.md")
    print(json.dumps(report, indent=2))
    if a.audit_only:
        return
    cfg = Config.load()
    if not a.no_backup:
        from backend.knowledge.kb_quality import backup_sqlite
        b = backup_sqlite(cfg["DATABASE_URL"], INSTANCE_DIR / "backups", "pre_import")
        print(f"backup: {b}" if b else "backup: nothing to back up (new/non-file database)")
    init_engine(cfg["DATABASE_URL"])
    if cfg["DATABASE_URL"].startswith("sqlite"):
        Base.metadata.create_all(get_engine())
    with session_scope() as db:
        res = importer.import_dataset_bundle(db, a.dataset_dir, password_mode=a.password_mode, default_password=a.default_password,
                                             credentials_out=a.credentials_out, with_demo_data=not a.skip_demo_data,
                                             supervisors=tuple(x.strip() for x in a.supervisors.split(",") if x.strip()), publish_policies=a.demo_publish, apply_flags=not a.no_flags)
        print("IMPORTED:", json.dumps(res["imported"], indent=2))
        if res["policy_drift"]:
            print("POLICIES CHANGED IN SOURCE SINCE IMPORT (not applied):", res["policy_drift"])
        out = ROOT / "reports" / "kb" / "import_result.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"imported": res["imported"], "policy_drift": res["policy_drift"],
                                   "kb_audit_summary": res["kb_audit_summary"]}, indent=2))


if __name__ == "__main__":
    main()
