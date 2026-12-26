"""Knowledge-base data-quality CLI.

    python -m scripts.kb_quality audit                       # read-only: writes reports/kb_audit_report.md etc.
    python -m scripts.kb_quality apply-flags                 # backup (SQLite) + record audit flags in the DB, one transaction
    python -m scripts.kb_quality link-exact-duplicates       # link audited EXACT duplicates to a canonical record (none in the supplied data)
    python -m scripts.kb_quality withdraw-unreviewed --reviewer ADM0001 --note "why"   # strict mode: live-but-never-reviewed -> back to review
    python -m scripts.kb_quality export-worksheet --out reports/kb/review_worksheet.csv    # blank decision sheet for the reviewers
    python -m scripts.kb_quality import-decisions --file sheet.csv --reviewer ADM0001 [--apply]   # dry-run unless --apply
    python -m scripts.kb_quality status                      # lifecycle counts, open flags, live index size
    python -m scripts.kb_quality resolve-group --group "<key>" --reviewer ADM0001 --note "why"
    python -m scripts.kb_quality link-duplicate --duplicate POL0002 --canonical POL0001 --reviewer ADM0001 --reason "why"
    python -m scripts.kb_quality revert-duplicate --duplicate POL0002 --reviewer ADM0001

`audit` never touches a database or a source file.  Everything else needs migration 0003 (`alembic upgrade head`).
Importing the dataset itself is `python -m scripts.import_datasets` (idempotent; backs up SQLite by default).
"""
import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from backend.config import INSTANCE_DIR, ROOT, Config
from backend.knowledge import kb_quality as kq
from backend.knowledge import policy_service as ps
from backend.knowledge.kb_audit import audit_knowledge_base
from backend.knowledge.kb_reports import write_reports
from database.models import Policy, PolicyDuplicateLink, PolicyVersion, User
from database.session import init_engine, session_scope


def _need_schema(db):
    if not kq.schema_ready(db):
        raise SystemExit("Migration 0003 is not applied. Run: alembic upgrade head")


def _reviewer(db, code):
    """Accepts the supervisor's employee code (EMP....) or admin ID (ADM....)."""
    from database.models import AdminProfile
    u = db.scalar(select(User).where(User.employee_code == code)) or db.scalar(
        select(User).join(AdminProfile, AdminProfile.user_id == User.id).where(AdminProfile.admin_code == code))
    if not (u and u.admin_profile and u.admin_profile.can_view_all):
        raise SystemExit("--reviewer must be the employee_code of a supervisor admin")
    return u


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit")
    a.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    a.add_argument("--out", default=str(ROOT / "reports"))
    f = sub.add_parser("apply-flags")
    f.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    f.add_argument("--no-backup", action="store_true")
    sub.add_parser("status")
    ex = sub.add_parser("export-worksheet")
    ex.add_argument("--out", default=str(ROOT / "reports" / "kb" / "review_worksheet.csv"))
    im = sub.add_parser("import-decisions")
    im.add_argument("--file", required=True)
    im.add_argument("--reviewer", required=True)
    im.add_argument("--apply", action="store_true", help="really apply (default: validate only, nothing is changed)")
    im.add_argument("--no-backup", action="store_true")
    d = sub.add_parser("link-exact-duplicates")
    d.add_argument("--dataset-dir", default=str(ROOT / "seed_data"))
    w = sub.add_parser("withdraw-unreviewed")
    w.add_argument("--reviewer", required=True)
    w.add_argument("--note", required=True)
    w.add_argument("--no-backup", action="store_true")
    r = sub.add_parser("resolve-group")
    r.add_argument("--group", required=True)
    r.add_argument("--reviewer", required=True)
    r.add_argument("--note", required=True)
    l = sub.add_parser("link-duplicate")
    l.add_argument("--duplicate", required=True)
    l.add_argument("--canonical", required=True)
    l.add_argument("--reviewer", required=True)
    l.add_argument("--reason", required=True)
    v = sub.add_parser("revert-duplicate")
    v.add_argument("--duplicate", required=True)
    v.add_argument("--reviewer", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "audit":
        res = audit_knowledge_base(args.dataset_dir)
        paths = write_reports(res, args.out)
        from backend.knowledge.eval_dataset import build_evaluation_set
        from backend.knowledge.kb_reports import write_resolution_report
        paths["resolution_status"] = write_resolution_report(res, build_evaluation_set(args.dataset_dir), args.out)
        print(json.dumps(res["summary"], indent=2))
        print("\nwritten:", *(f"\n  {p}" for p in paths.values()))
        return 1 if res["errors"] else 0

    cfg = Config.load()
    init_engine(cfg["DATABASE_URL"])
    if args.cmd == "apply-flags":
        if not args.no_backup:
            b = kq.backup_sqlite(cfg["DATABASE_URL"], INSTANCE_DIR / "backups")
            print(f"backup: {b}" if b else "backup: skipped (not a file-based SQLite database - take a pg_dump yourself)")
        res = audit_knowledge_base(args.dataset_dir)
        with session_scope() as db:             # one transaction: all flags or none
            _need_schema(db)
            print(json.dumps(kq.apply_audit_flags(db, res), indent=2))
        return 0
    with session_scope() as db:
        _need_schema(db)
        if args.cmd == "status":
            by = dict(db.execute(select(PolicyVersion.status, func.count()).group_by(PolicyVersion.status)).all())
            from backend.retrieval import manager
            print(json.dumps({"policy_versions_by_status": by, "published_policies": len(ps.published_policies(db)),
                              "indexed_documents": manager.get_index(db).n,
                              "open_conflict_flags": len(kq.open_flags(db, kq.CONFLICT)),
                              "open_conflict_groups": len({f.group_key for f in kq.open_flags(db, kq.CONFLICT)}),
                              "active_duplicate_links": len(kq.duplicate_map(db))}, indent=2))
        elif args.cmd == "export-worksheet":
            import csv
            from backend.knowledge import kb_review
            rows = kb_review.export_worksheet(db)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            with open(args.out, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=kb_review.WORKSHEET_COLUMNS)
                w.writeheader()
                w.writerows(rows)
            print(f"{len(rows)} policies written to {args.out}")
        elif args.cmd == "import-decisions":
            import csv
            from backend.knowledge import kb_review
            with open(args.file, newline="") as fh:
                rows = list(csv.DictReader(fh))
            if args.apply and not args.no_backup:
                print("backup:", kq.backup_sqlite(cfg["DATABASE_URL"], INSTANCE_DIR / "backups", "pre_decisions") or "skipped (not SQLite)")
            res = kb_review.apply_decisions(db, _reviewer(db, args.reviewer), rows, dry_run=not args.apply)
            print(json.dumps(res, indent=2))
            if args.apply:
                from backend.retrieval import manager
                manager.invalidate()
            return 1 if res["errors"] else 0
        elif args.cmd == "link-exact-duplicates":
            print(json.dumps(kq.auto_link_exact_duplicates(db, audit_knowledge_base(args.dataset_dir)), indent=2))
        elif args.cmd == "withdraw-unreviewed":
            who = _reviewer(db, args.reviewer)
            if not args.no_backup:
                print("backup:", kq.backup_sqlite(cfg["DATABASE_URL"], INSTANCE_DIR / "backups", "pre_withdraw") or "skipped (not SQLite)")
            n = 0
            for f in kq.open_flags(db, kq.UNREVIEWED):
                pol = ps.get_policy_by_code(db, f.policy_code)
                if pol and pol.published_version is not None:
                    ps.withdraw(db, pol.published_version, who, args.note)
                    n += 1
            from backend.retrieval import manager
            manager.invalidate()
            print(f"withdrawn to review: {n}")
        elif args.cmd == "resolve-group":
            n = kq.resolve_group(db, args.group, _reviewer(db, args.reviewer), args.note)
            print(f"resolved {n} flags")
        elif args.cmd == "link-duplicate":
            kq.link_duplicate(db, args.duplicate, args.canonical, _reviewer(db, args.reviewer), args.reason)
            print("linked")
        elif args.cmd == "revert-duplicate":
            link = db.scalar(select(PolicyDuplicateLink).where(
                PolicyDuplicateLink.duplicate_policy_code == args.duplicate, PolicyDuplicateLink.reverted_at.is_(None)))
            if link is None:
                raise SystemExit("no active link for that policy")
            kq.revert_duplicate_link(db, link, _reviewer(db, args.reviewer))
            print("reverted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
