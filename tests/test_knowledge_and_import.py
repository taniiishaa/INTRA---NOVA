# ============================================================
# TESTS: dataset audit/import, policy versioning, approval-only knowledge
# ============================================================
import shutil

import pandas as pd
import pytest
from sqlalchemy import func, select

from backend.knowledge import policy_service as ps
from backend.retrieval import manager
from conftest import DATASET_DIR

needs_dataset = pytest.mark.skipif(not DATASET_DIR.exists(), reason="INTRA_SYNTHETIC_DATASETS not found next to the project")
from database import importer
from database.models import (AdminProfile, AdminSpecialization, LabeledQuery, Policy, PolicyVersion, QueryPolicyMapping,
                             Ticket, User)
from tests.helpers import SUPERVISOR, supervisor_user


@needs_dataset
def test_dataset_audit_passes_and_reports_known_issues():
    r = importer.audit_dataset_bundle(DATASET_DIR)
    assert r["errors"] == []
    text = " ".join(r["warnings"])
    assert "NO password column" in text and "draft/pending_review" in text and "Email and communication" in text


@needs_dataset
def test_audit_detects_corruption(tmp_path):
    bad = tmp_path / "ds"
    shutil.copytree(DATASET_DIR, bad)
    pol = pd.read_csv(bad / "knowledge_base/company_policies.csv")
    pol.loc[1, "policy_id"] = pol.loc[0, "policy_id"]                       # duplicate ID
    pol.to_csv(bad / "knowledge_base/company_policies.csv", index=False)
    q = pd.read_csv(bad / "queries/query_policy_mapping.csv")
    q.loc[0, "policy_id"] = "POL9999"                                        # dangling FK
    q.to_csv(bad / "queries/query_policy_mapping.csv", index=False)
    errs = importer.audit_dataset_bundle(bad)["errors"]
    assert any("duplicate policies" in e for e in errs) and any("dangling FK" in e for e in errs)


@needs_dataset
def test_audit_detects_split_leakage(tmp_path):
    bad = tmp_path / "ds"
    shutil.copytree(DATASET_DIR, bad)
    tr = pd.read_csv(bad / "queries/training.csv")
    te = pd.read_csv(bad / "queries/testing.csv")
    te = pd.concat([te, tr.iloc[[0]]])                                       # a TRAIN query leaks into TEST
    te.to_csv(bad / "queries/testing.csv", index=False)
    assert any("more than one split" in e for e in importer.audit_dataset_bundle(bad)["errors"])


def test_import_counts_and_integrity(ctx):
    db = ctx.db()
    c = lambda m: db.scalar(select(func.count()).select_from(m))
    assert c(User) == 750 and c(AdminProfile) == 40
    assert c(Policy) >= 450                           # dataset policies + project seed articles
    assert db.scalar(select(func.count(LabeledQuery.id)).where(LabeledQuery.split == "TRAIN")) == 385
    assert db.scalar(select(func.count(LabeledQuery.id)).where(LabeledQuery.split == "VALIDATION")) == 85
    assert db.scalar(select(func.count(LabeledQuery.id)).where(LabeledQuery.split == "TEST")) == 80
    assert c(QueryPolicyMapping) == 985
    assert db.scalar(select(func.count(Ticket.id)).where(Ticket.source == "dataset")) == 50


def test_splits_do_not_leak(ctx):
    db = ctx.db()
    texts = {s: {q.query_text.lower().strip() for q in db.scalars(select(LabeledQuery).where(LabeledQuery.split == s))}
             for s in ("TRAIN", "VALIDATION", "TEST")}
    assert not texts["TRAIN"] & texts["TEST"] and not texts["VALIDATION"] & texts["TEST"] and not texts["TRAIN"] & texts["VALIDATION"]


@needs_dataset
def test_import_is_idempotent_and_random_passwords_are_hashed_and_forced_to_change(tmp_path):
    from database.models import Base
    from database.session import get_engine, init_engine, session_scope
    init_engine(f"sqlite:///{tmp_path / 'i.db'}")
    Base.metadata.create_all(get_engine())
    cred = tmp_path / "cred.csv"
    with session_scope() as db:
        importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", credentials_out=cred, with_demo_data=False)
    with session_scope() as db:
        second = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
        assert second["imported"].get("employees", 0) == 0
        users = db.scalars(select(User)).unique().all()
        assert len(users) == 750 and all(u.must_change_password for u in users)
    rows = pd.read_csv(cred)
    assert len(rows) == 750 and rows.temporary_password.nunique() == 750
    import sys
    if sys.platform != "win32":
        assert (oct(cred.stat().st_mode)[-3:]) == "600"


@needs_dataset
def test_fixed_password_mode_refused_in_production(tmp_path, monkeypatch):
    from database.models import Base
    from database.session import get_engine, init_engine, session_scope
    init_engine(f"sqlite:///{tmp_path / 'p.db'}")
    Base.metadata.create_all(get_engine())
    monkeypatch.setenv("APP_ENV", "production")
    with session_scope() as db, pytest.raises(ValueError):
        importer.import_dataset_bundle(db, DATASET_DIR, password_mode="fixed", default_password="Whatever-123")


def test_admin_specializations_and_routing_map_imported(ctx):
    db = ctx.db()
    specs = set(db.scalars(select(AdminSpecialization.specialization)))
    assert {"Hardware", "Software", "Network", "HR Support", "Access Management"} <= specs
    cats = {c.name: c for c in db.scalars(select(ps.PolicyCategory))}
    assert cats["Hardware and laptop support"].specialization == "Hardware"
    assert cats["Email and communication"].mapping_source == "fallback_default"


def test_project_seed_policies_imported_published_and_chitchat_excluded(ctx):
    db = ctx.db()
    seed = db.scalars(select(Policy).where(Policy.source_type == "project_seed")).unique().all()
    assert len(seed) == 40 and all(p.published_version.status == "PUBLISHED" for p in seed)
    assert not {p.versions[-1].title.lower() for p in seed} & {"hello", "how are you", "okay"}


# ---------------------------------------------------------------- versioning / approval gate
def _admin(db):
    return supervisor_user(db)


def test_unapproved_policy_is_not_authoritative(ctx):
    db = ctx.db()
    admin = _admin(db)
    p = ps.create_policy(db, title="Zebra crossing policy", content="zebra", status="DRAFT", actor=admin,
                         category=db.scalar(select(ps.PolicyCategory)))
    db.commit()
    assert p.published_version is None and p not in ps.published_policies(db)
    manager.invalidate()
    assert "Zebra crossing policy" not in [d["title"] for d in manager.published_docs(db)]


def test_only_latest_published_version_is_authoritative_and_history_kept(ctx):
    db = ctx.db()
    admin = _admin(db)
    p = db.scalar(select(Policy).where(Policy.source_type != "project_seed").order_by(Policy.policy_code))
    code, v1 = p.policy_code, p.published_version
    assert v1 is not None
    v2 = ps.new_version(db, p, admin, title=v1.title + " (revised)", content="revised content", change_note="rev")
    ps.submit_for_review(db, v2, admin)
    assert p.published_version_id == v1.id                      # v1 stays live until v2 is approved
    ps.approve_and_publish(db, v2, admin)
    db.commit()
    assert p.published_version_id == v2.id and v2.status == "PUBLISHED" and v1.status == "ARCHIVED"
    assert [v.version_number for v in p.versions] == [1, 2]      # history retained
    assert next(d for d in manager.published_docs(db) if d["policy_code"] == code)["version"] == 2


def test_reject_and_invalid_transitions(ctx):
    db = ctx.db()
    admin = _admin(db)
    p = ps.create_policy(db, title="Draft thing here", content="x", status="DRAFT", actor=admin)
    v = p.versions[0]
    with pytest.raises(ps.PolicyError):
        ps.publish(db, v, admin)                                 # cannot publish an unapproved draft
    ps.reject(db, v, admin, "no")
    assert v.status == "REJECTED"
    with pytest.raises(ps.PolicyError):
        ps.approve(db, v, admin)


def test_employees_cannot_see_unpublished_policy_via_api(ctx):
    from tests.helpers import employees
    db = ctx.db()
    p = ps.create_policy(db, title="Secret draft policy", content="x", status="DRAFT", actor=_admin(db))
    db.commit()
    emp = ctx.client(employees(db, 1)[0].employee_code)
    assert emp.get(f"/api/knowledge/{p.policy_code}").status_code == 404
    assert emp.get("/api/knowledge?status=DRAFT").status_code == 403
    assert all(x["policy_code"] != p.policy_code for x in emp.get("/api/knowledge?limit=500").get_json()["policies"])
