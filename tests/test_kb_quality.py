# ============================================================
# TESTS: knowledge-base data quality + safe integration (Priority 1)
#   audit / duplicate detection / safe import / rollback / idempotency / status filtering /
#   version selection / mapping integrity / index refresh / retrieval safety (cases A-G)
# All tests use isolated SQLite files or temp copies of the dataset; nothing touches database/intra.db or seed_data/.
# ============================================================
import hashlib
import shutil

import pandas as pd
import pytest
from sqlalchemy import func, select, text

from backend.agents.knowledge_agent import KnowledgeAgent
from backend.knowledge import kb_audit, kb_quality as kq, policy_service as ps
from backend.knowledge.kb_reports import write_reports
from backend.retrieval import manager
from conftest import DATASET_DIR, IS_PG, new_pg_database
from database import importer
from database.models import (LabeledQuery, Policy, PolicyDuplicateLink, PolicyReviewFlag, PolicyVersion,
                             QueryPolicyMapping)
from tests.helpers import QUESTION_UNKNOWN, supervisor_user

pytestmark = pytest.mark.skipif(not DATASET_DIR.exists(), reason="seed_data not found")


# ------------------------------------------------------------------ helpers
def _copy_dataset(tmp_path):
    dst = tmp_path / "ds"
    shutil.copytree(DATASET_DIR, dst)
    return dst


def _edit_policies(ds, fn):
    f = ds / "knowledge_base/company_policies.csv"
    df = pd.read_csv(f, keep_default_na=False, dtype=str)
    out = fn(df)
    (out if out is not None else df).to_csv(f, index=False)


def _issue(res, check):
    return next((i for i in res["issues"] if i["check"] == check), None)


def mk(db, admin, code, title, content, status, group=None, **kw):
    """Create a policy with distinctive vocabulary so it is easy to retrieve in isolation."""
    cat = db.scalar(select(ps.PolicyCategory).where(ps.PolicyCategory.name == "Facilities support"))
    p = ps.create_policy(db, policy_code=code, category=cat, title=title, content=content, short_answer=content,
                         keywords=kw.pop("keywords", title.lower()), status=status, actor=admin,
                         source_type=kw.pop("source_type", "kbtest"), **kw)
    if group:
        db.add(PolicyReviewFlag(policy_code=code, flag_type=kq.CONFLICT, group_key=group, detail="test"))
    db.flush()
    return p


def knowledge_agent(ctx):
    return KnowledgeAgent(ctx.db(), ctx.app.config)


def codes(results):
    return [r.policy_code for r in results]


# ================================================================== audit: dataset validation
def test_audit_verifies_reported_numbers_and_finds_no_exact_duplicates():
    r = kb_audit.audit_knowledge_base(DATASET_DIR)
    s = r["summary"]
    assert (s["policy_records"], s["unique_policy_ids"], s["duplicate_policy_ids"]) == (450, 450, [])
    assert s["policy_text_extra_copies"] == 381 and s["exact_duplicate_titles_extra_records"] == 103
    assert s["distinct_answerable_query_texts_by_split"]["TEST"] == 21
    # the headline "duplicates" are templates / different requirements, never exact duplicate records
    assert s["exact_duplicate_record_groups"] == 0
    assert s["title_group_classification"]["EXACT_DUPLICATE"] == 0
    assert r["errors"] == 0
    assert _issue(r, "duplicate_policy_text")["classification"] == "LEGITIMATELY_SHARED_TEMPLATE_TEXT"


def test_audit_reports_every_required_check_with_ids_and_source_files():
    r = kb_audit.audit_knowledge_base(DATASET_DIR)
    for check in ("duplicate_title", "duplicate_policy_text", "near_duplicate_content", "conflicting_policies",
                  "suspect_semantic_mapping", "positive_mapping_on_non_answerable_query",
                  "repeated_query_text", "self_declared_synthetic"):
        i = _issue(r, check)
        assert i and i["count"] > 0 and i["record_ids"] and i["source_file"].endswith(".csv"), check
    assert _issue(r, "split_leakage_exact_text") is None and _issue(r, "split_leakage_near_text") is None


def test_audit_detects_injected_defects_and_classifies_duplicates(tmp_path):
    ds = _copy_dataset(tmp_path)

    def damage(df):
        extra = df.iloc[[0]].copy()                      # same content, new id  -> EXACT duplicate record
        extra["policy_id"] = "POL9001"
        df.loc[1, "policy_id"] = df.loc[2, "policy_id"]  # duplicate id
        df.loc[3, "title"] = ""                          # missing title
        df.loc[4, "status"] = "live"                     # invalid status
        df.loc[5, "category"] = "Made up category"       # invalid category
        return pd.concat([df, extra])
    _edit_policies(ds, damage)
    mp = pd.read_csv(ds / "queries/query_policy_mapping.csv", dtype=str)
    mp.loc[0, "policy_id"] = "POL9999"                   # broken foreign key
    mp.to_csv(ds / "queries/query_policy_mapping.csv", index=False)
    r = kb_audit.audit_knowledge_base(ds)
    for check in ("duplicate_policy_id", "missing_title", "invalid_status", "invalid_category", "broken_fk_mapping"):
        assert _issue(r, check), check
    assert r["errors"] >= 5
    assert r["summary"]["exact_duplicate_record_groups"] == 1
    assert "POL0001" in r["exact_duplicate_groups"][0] and "POL9001" in r["exact_duplicate_groups"][0]
    assert r["summary"]["title_group_classification"]["EXACT_DUPLICATE"] >= 1


def test_audit_detects_split_leakage_and_query_text_used_as_policy(tmp_path):
    ds = _copy_dataset(tmp_path)
    tr = pd.read_csv(ds / "queries/training.csv", dtype=str)
    te = pd.read_csv(ds / "queries/testing.csv", dtype=str)
    pd.concat([te, tr.iloc[[0]]]).to_csv(ds / "queries/testing.csv", index=False)
    q = pd.read_csv(ds / "queries/employee_queries.csv", dtype=str).iloc[10].query_text
    _edit_policies(ds, lambda df: df.__setitem__("title", df.title.where(df.index != 7, q)))
    r = kb_audit.audit_knowledge_base(ds)
    assert _issue(r, "split_leakage_exact_text") and _issue(r, "query_text_used_as_policy")


def test_possible_versions_are_flagged_not_merged(tmp_path):
    ds = _copy_dataset(tmp_path)

    def fn(df):
        row = df.iloc[[0]].copy()
        row["policy_id"], row["version"] = "POL9002", "v9.9"
        return pd.concat([df, row])
    _edit_policies(ds, fn)
    r = kb_audit.audit_knowledge_base(ds)
    # differs only by version label -> identical substantive content -> exact duplicate record, never silently deleted
    assert r["summary"]["exact_duplicate_record_groups"] == 1
    assert {x["policy_id"] for x in r["policy_review"]} >= {"POL0001", "POL9002"}
    tiers = {x["policy_id"]: x["review_tier"] for x in r["policy_review"]}
    assert tiers["POL9002"] == "NEEDS_DUPLICATE_OR_CONFLICT_DECISION"


def test_audit_and_reports_never_modify_source_files(tmp_path):
    def digest():
        return {str(p): hashlib.md5(p.read_bytes()).hexdigest() for p in sorted(DATASET_DIR.rglob("*")) if p.is_file()}
    before = digest()
    res = kb_audit.audit_knowledge_base(DATASET_DIR)
    paths = write_reports(res, tmp_path / "out")
    assert digest() == before and all(p.exists() for p in paths.values())
    q = pd.read_csv(paths["review_queue"])
    assert len(q) == 450 and set(q.review_tier) <= {"BLOCKED_DATA_DEFECT", "NEEDS_DUPLICATE_OR_CONFLICT_DECISION",
                                                    "READY_FOR_HUMAN_REVIEW"}
    # nothing is declared publish-ready merely by the audit
    assert (q[q.scenario_group.notna()].review_tier != "READY_FOR_HUMAN_REVIEW").all()


# ================================================================== import: gate, rollback, idempotency, drift
def _fresh_db(tmp_path, name="i.db"):
    from database.models import Base
    from database.session import get_engine, init_engine
    init_engine(new_pg_database()[0] if IS_PG else f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(get_engine())


def test_import_refuses_dataset_failing_kb_audit(tmp_path):
    from database.session import session_scope
    ds = _copy_dataset(tmp_path)
    _edit_policies(ds, lambda df: df.__setitem__("title", df.title.where(df.index != 3, "")))
    _fresh_db(tmp_path)
    with session_scope() as db, pytest.raises(ValueError, match="Knowledge-base audit failed"):
        importer.import_dataset_bundle(db, ds, password_mode="random", with_demo_data=False)
    with session_scope() as db:
        assert db.scalar(select(func.count(Policy.id))) == 0


def test_failed_import_rolls_back_everything(tmp_path, monkeypatch):
    from database.session import session_scope
    _fresh_db(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("simulated crash after policies were written")
    monkeypatch.setattr(importer, "import_project_seed_policies", boom)
    with pytest.raises(RuntimeError):
        with session_scope() as db:
            importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
    with session_scope() as db:                       # nothing survived: policies, versions, users, queries
        for model in (Policy, PolicyVersion, LabeledQuery, QueryPolicyMapping):
            assert db.scalar(select(func.count()).select_from(model)) == 0


def test_policy_import_is_repeatable_without_duplicates_and_reports_drift(tmp_path):
    from database.session import session_scope
    _fresh_db(tmp_path)
    with session_scope() as db:
        first = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
    with session_scope() as db:
        n_pol, n_ver = (db.scalar(select(func.count(Policy.id))), db.scalar(select(func.count(PolicyVersion.id))))
        assert first["imported"]["policies"] == 450 and n_pol == 490          # 450 dataset + 40 project seed
        assert all(v.status in ("DRAFT", "PENDING_REVIEW") for v in db.scalars(select(PolicyVersion).join(Policy, Policy.id == PolicyVersion.policy_id).where(
            Policy.source_type != "project_seed")))                           # nothing auto-published
    with session_scope() as db:
        second = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
        assert second["imported"].get("policies", 0) == 0 and second["imported"]["policies_skipped_existing"] == 450
        assert second["policy_drift"] == []
        assert db.scalar(select(func.count(Policy.id))) == n_pol and db.scalar(select(func.count(PolicyVersion.id))) == n_ver
    # the source changes after import: reported, not applied
    ds = _copy_dataset(tmp_path)
    _edit_policies(ds, lambda df: df.__setitem__("title", df.title.where(df.index != 0, "Totally rewritten title")))
    with session_scope() as db:
        third = importer.import_dataset_bundle(db, ds, password_mode="random", with_demo_data=False)
        assert third["policy_drift"] == ["POL0001"]
        assert ps.get_policy_by_code(db, "POL0001").versions[-1].title != "Totally rewritten title"
        assert db.scalar(select(func.count(PolicyVersion.id))) == n_ver


def test_imported_dataset_policies_keep_ids_and_all_mappings_resolve(ctx):
    db = ctx.db()
    codes_ = set(db.scalars(select(Policy.policy_code)))
    assert {"POL0001", "POL0450"} <= codes_
    assert not set(db.scalars(select(QueryPolicyMapping.policy_code))) - codes_
    assert not set(db.scalars(select(QueryPolicyMapping.query_code))) - set(db.scalars(select(LabeledQuery.query_code)))
    assert not {c for c in db.scalars(select(LabeledQuery.expected_policy_code)) if c and c not in codes_}
    if not IS_PG:                                   # PostgreSQL enforces foreign keys at write time
        assert db.execute(text("PRAGMA foreign_key_check")).fetchall() == []


def test_query_examples_are_never_policies_or_indexed(ctx):
    db = ctx.db()
    qtexts = {q.lower().strip() for q in db.scalars(select(LabeledQuery.query_text))}
    titles = {d["title"].lower().strip() for d in manager.published_docs(db)}
    short = {(d["short_answer"] or "").lower().strip() for d in manager.published_docs(db)}
    assert not qtexts & titles and not qtexts & short


# ================================================================== lifecycle / retrieval safety (cases A-D)
STATUS_CASES = [("DRAFT", "quokka"), ("PENDING_REVIEW", "narwhal"), ("APPROVED", "axolotl"),
                ("REJECTED", "pangolin"), ("ARCHIVED", "capybara")]


def test_case_a_published_policy_is_retrieved_with_id_title_category_and_version(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBT001", "Wombat badge replacement procedure", "Replace a wombat badge at reception.", "PUBLISHED")
    db.commit()
    res = knowledge_agent(ctx).retrieve("wombat badge replacement", None)
    top = res[0]
    assert (top.policy_code, top.title, top.category) == ("KBT001", "Wombat badge replacement procedure", "Facilities support")
    assert top.metadata["version"] == 1 and top.metadata["version_label"] is None
    assert top.to_dict()["policy_id"] == db.scalar(select(Policy.id).where(Policy.policy_code == "KBT001"))


@pytest.mark.parametrize("status,animal", STATUS_CASES)
def test_cases_b_c_d_non_published_policies_are_never_retrieved(ctx, status, animal):
    """B draft, C pending review, D archived (+ approved-but-unpublished and rejected)."""
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBT100", f"{animal.title()} enclosure access policy", f"Only {animal} keepers may enter the {animal} enclosure.", status)
    db.commit()
    assert p.published_version is None
    assert all(d["policy_code"] != "KBT100" for d in manager.published_docs(db))
    res = knowledge_agent(ctx).retrieve(f"{animal} enclosure access", None)
    assert "KBT100" not in codes(res)
    assert ctx.client("EMP0001").get("/api/knowledge/KBT100").status_code == 404      # nor visible to employees


def test_nova_chat_does_not_cite_unpublished_policy(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBT101", "Quokka enclosure access policy", "Only quokka keepers may enter.", "PENDING_REVIEW")
    db.commit()
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "quokka enclosure access policy"}).get_json()
    assert "KBT101" not in [s["policy_code"] for s in j["sources"]] and "quokka keepers" not in j["response"].lower()


def test_archiving_removes_policy_from_index_without_manual_invalidate(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    n0 = manager.get_index(db).n
    p = mk(db, admin, "KBT200", "Marmot locker policy", "Marmot lockers are cleaned weekly.", "PUBLISHED")
    db.commit()
    assert manager.get_index(db).n == n0 + 1 and "KBT200" in codes(knowledge_agent(ctx).retrieve("marmot locker", None))
    ps.archive_policy(db, p, admin)
    db.commit()                                         # NOTE: no manager.invalidate()
    assert manager.get_index(db).n == n0
    assert "KBT200" not in codes(knowledge_agent(ctx).retrieve("marmot locker", None))


def test_publication_refreshes_index_and_new_version_is_selected(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBT300", "Lemur parking policy", "Lemur parking is on level one.", "PUBLISHED")
    db.commit()
    idx1 = manager.get_index(db)
    assert knowledge_agent(ctx).retrieve("lemur parking", None)[0].metadata["version"] == 1
    v2 = ps.new_version(db, p, admin, content="Lemur parking moved to level two.", short_answer="Lemur parking is on level two.")
    ps.submit_for_review(db, v2, admin)
    db.commit()
    assert knowledge_agent(ctx).retrieve("lemur parking", None)[0].metadata["version"] == 1      # v1 stays live until approved
    ps.approve_and_publish(db, v2, admin)
    db.commit()
    assert manager.get_index(db) is not idx1
    top = knowledge_agent(ctx).retrieve("lemur parking", None)[0]
    assert top.policy_code == "KBT300" and top.metadata["version"] == 2 and "level two" in top.snippet
    assert [v.status for v in p.versions] == ["ARCHIVED", "PUBLISHED"]            # history retained, old one not authoritative


def test_rejected_new_version_never_replaces_published(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBT301", "Ibex vending policy", "Ibex vending is free on Fridays.", "PUBLISHED")
    v2 = ps.new_version(db, p, admin, content="Ibex vending costs money.")
    ps.submit_for_review(db, v2, admin)
    ps.reject(db, v2, admin, "not accurate")
    db.commit()
    top = knowledge_agent(ctx).retrieve("ibex vending", None)[0]
    assert top.metadata["version"] == 1 and "free on fridays" in top.snippet.lower()


def test_chat_sources_and_logs_carry_policy_version(ctx):
    from database.models import KnowledgeRetrievalLog
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBT400", "Gecko lamp replacement", "Request a gecko lamp from facilities with a ticket.", "PUBLISHED",
       summary="gecko lamp replacement")
    db.commit()
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "gecko lamp replacement"}).get_json()
    src = next(s for s in j["sources"] if s["policy_code"] == "KBT400")
    assert src["version"] == 1
    log = db.scalars(select(KnowledgeRetrievalLog).order_by(KnowledgeRetrievalLog.id.desc())).first()
    assert any(r["policy_code"] == "KBT400" and r["version"] == 1 for r in log.results)


# ================================================================== case E: duplicates
def test_duplicate_link_requires_exact_equivalence_and_is_reversible(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    a = mk(db, admin, "KBT500", "Heron kettle rules", "Boil the kettle once.", "DRAFT")
    mk(db, admin, "KBT501", "Heron kettle rules", "Boil the kettle once.", "DRAFT")
    mk(db, admin, "KBT502", "Heron kettle rules", "Boil the kettle twice.", "DRAFT")
    with pytest.raises(ps.PolicyError, match="not an exact duplicate"):
        kq.link_duplicate(db, "KBT502", "KBT500", admin, "different content must be refused")
    with pytest.raises(ps.PolicyError):
        kq.link_duplicate(db, "KBT501", "KBT500", admin, "short")
    link = kq.link_duplicate(db, "KBT501", "KBT500", admin, "identical content, reviewed side by side")
    with pytest.raises(ps.PolicyError):
        kq.link_duplicate(db, "KBT501", "KBT500", admin, "cannot link the same duplicate twice")
    assert kq.duplicate_map(db) == {"KBT501": "KBT500"}
    kq.revert_duplicate_link(db, link, admin)
    db.commit()
    assert kq.duplicate_map(db) == {}
    assert db.scalar(select(func.count(PolicyDuplicateLink.id))) == 1                # record kept
    assert db.scalar(select(func.count(Policy.id)).where(Policy.policy_code.in_(["KBT500", "KBT501"]))) == 2  # nothing deleted
    assert a.versions                                                                  # originals intact


def test_case_e_duplicate_records_do_not_yield_duplicate_authoritative_results(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    body = "Hand the badge to the otter desk and sign the otter log."
    mk(db, admin, "KBT600", "Otter desk badge handover", body, "PUBLISHED")
    mk(db, admin, "KBT601", "Otter desk badge handover", body, "PUBLISHED")
    db.commit()
    assert {"KBT600", "KBT601"} <= set(codes(knowledge_agent(ctx).retrieve("otter desk badge handover", None)))   # before: both
    link = kq.link_duplicate(db, "KBT601", "KBT600", admin, "byte-identical article imported twice")
    db.commit()
    ka = knowledge_agent(ctx)
    res = codes(ka.retrieve("otter desk badge handover", None))
    assert "KBT600" in res and "KBT601" not in res
    assert ka.last_info["suppressed_duplicates"] == [{"duplicate": "KBT601", "canonical": "KBT600"}]
    kq.revert_duplicate_link(db, link, admin)
    db.commit()
    assert {"KBT600", "KBT601"} <= set(codes(knowledge_agent(ctx).retrieve("otter desk badge handover", None)))   # reversible


# ================================================================== case F: conflicts
def _flag_dataset(ctx):
    db = ctx.db()
    res = kb_audit.audit_knowledge_base(DATASET_DIR)
    stats = kq.apply_audit_flags(db, res)
    db.commit()
    return res, stats


def test_apply_flags_is_idempotent_and_never_reopens_a_resolution(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    res, first = _flag_dataset(ctx)
    assert first["flags_created_by_type"]["CONFLICT_GROUP"] == res["summary"]["records_in_conflicting_groups"]
    assert first["policies_not_in_database"] == 0
    n = db.scalar(select(func.count(PolicyReviewFlag.id)))
    _, again = _flag_dataset(ctx)
    assert again["flags_created"] == 0 and db.scalar(select(func.count(PolicyReviewFlag.id))) == n
    group = next(g for g in res["scenario_groups"] if g["kind"] == "CONFLICTING_REQUIREMENTS")
    assert kq.resolve_group(db, group["group_key"], admin, "reviewer confirmed these are equivalent") == group["size"]
    db.commit()
    _flag_dataset(ctx)
    assert not [f for f in kq.open_flags(db, kq.CONFLICT) if f.group_key == group["group_key"]]
    with pytest.raises(ps.PolicyError):
        kq.resolve_flag(db, kq.open_flags(db)[0], admin, "short")


def test_case_f_conflicting_published_policies_are_flagged_not_arbitrarily_resolved(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    res, _ = _flag_dataset(ctx)
    group = next(g for g in res["scenario_groups"] if g["kind"] == "CONFLICTING_REQUIREMENTS")
    emp = ctx.client("EMP0001")
    q = f"{group['subcategory']} {group['category']}"
    j = emp.post("/api/nova/chat", {"message": q}).get_json()
    assert j["decision"] == "ticket" and j["response_type"] == "ticket", j["reason"]
    assert j["reason"].startswith("conflicting published policies") and j["sources"] == []
    assert "conflicting guidance" in j["response"].lower() and j["ticket"]["ticket_id"]
    assert any(t.get("action") == "ambiguity_detected" for t in j["trace"])
    # a reviewer resolves the group -> NOVA answers again (flag state change refreshes the index/decision without restart)
    kq.resolve_group(db, group["group_key"], admin, "reviewer confirmed the policies are compatible")
    db.commit()
    j2 = emp.post("/api/nova/chat", {"message": q}).get_json()
    assert not j2["reason"].startswith("conflicting")


def test_topics_without_an_unresolved_conflict_are_still_answered(ctx):
    """Flags only affect questions whose top hits include 2+ members of one unresolved group."""
    _flag_dataset(ctx)
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "install excel"}).get_json()
    assert j["decision"] == "answer" and j["response_type"] == "answer" and j["sources"]


def test_publish_guard_blocks_second_member_of_unresolved_group(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    a = mk(db, admin, "KBT700", "Falcon roster rule A", "Falcon roster: two keepers.", "PENDING_REVIEW", group="kbtest|falcon")
    b = mk(db, admin, "KBT701", "Falcon roster rule B", "Falcon roster: three keepers.", "PENDING_REVIEW", group="kbtest|falcon")
    ps.approve_and_publish(db, a.versions[-1], admin)
    with pytest.raises(ps.PolicyError, match="unresolved conflict group"):
        ps.approve_and_publish(db, b.versions[-1], admin)
    assert b.versions[-1].status == "PENDING_REVIEW" and b.published_version is None      # refused before approving
    kq.resolve_group(db, "kbtest|falcon", admin, "keep A only; B rejected after review")
    ps.approve_and_publish(db, b.versions[-1], admin)
    assert b.published_version.status == "PUBLISHED"


def test_bulk_publish_never_picks_a_member_of_an_unresolved_group(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBT710", "Heron roster A", "heron roster a", "DRAFT", group="kbtest|heron", source_type="bulk_kbt")
    mk(db, admin, "KBT711", "Heron roster B", "heron roster b", "DRAFT", group="kbtest|heron", source_type="bulk_kbt")
    mk(db, admin, "KBT712", "Stork roster", "stork roster", "DRAFT", source_type="bulk_kbt")          # unflagged
    db.commit()
    r = ctx.client("ADM0001").post("/api/admin/knowledge/bulk-publish",
                                   {"confirm": "I have reviewed these policies", "source_type": "bulk_kbt"})
    j = r.get_json()
    assert r.status_code == 200 and j["published"] == 1 and sorted(j["blocked_by_conflict"]) == ["KBT710", "KBT711"]
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBT712").published_version is not None
    assert ps.get_policy_by_code(db, "KBT710").published_version is None and ps.get_policy_by_code(db, "KBT711").published_version is None


# ================================================================== case G + preservation
def test_case_g_unknown_query_never_fabricates_a_policy(ctx):
    _flag_dataset(ctx)
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": QUESTION_UNKNOWN}).get_json()
    assert j["response_type"] in ("ticket", "ticket_offer", "clarify") and j["sources"] == []
    assert "POL" not in j["response"]


def test_existing_behaviour_preserved_known_question_still_answers(ctx):
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "How do I reset my password?"}).get_json()
    assert j["response_type"] == "answer" and j["sources"] and "version" in j["sources"][0]


def test_flag_changes_invalidate_the_index_fingerprint(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    fp0 = ps.knowledge_fingerprint(db)
    _flag_dataset(ctx)
    fp1 = ps.knowledge_fingerprint(db)
    assert fp1 != fp0
    kq.resolve_group(db, kq.open_flags(db, kq.CONFLICT)[0].group_key, admin, "reviewer resolved this group")
    db.commit()
    assert ps.knowledge_fingerprint(db) != fp1


def test_database_without_migration_0003_still_serves_nova(ctx):
    """An old database (no flag/link tables) must keep working until `alembic upgrade head` is run."""
    db = ctx.db()
    db.execute(text("DROP TABLE policy_duplicate_links"))
    db.execute(text("DROP TABLE policy_review_flags"))
    db.commit()
    kq._READY.clear()
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "How do I reset my password?"}).get_json()
    assert j["response_type"] == "answer"
    assert kq.conflict_map(db) == {} and kq.duplicate_map(db) == {}


def test_migration_0003_upgrades_and_downgrades(tmp_path, monkeypatch):
    """Upgrade/downgrade of migration 0003 on a scratch database (SQLite, or PostgreSQL when INTRA_TEST_POSTGRES_URL is set)."""
    from alembic import command
    from alembic.config import Config as AC
    from sqlalchemy import create_engine, inspect
    from backend.config import ROOT
    url = new_pg_database()[0] if IS_PG else f"sqlite:///{tmp_path / 'mig.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = AC(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    names = set(inspect(create_engine(url)).get_table_names())
    assert {"policy_review_flags", "policy_duplicate_links", "policies"} <= names
    command.downgrade(cfg, "0002")
    names = set(inspect(create_engine(url)).get_table_names())
    assert "policy_review_flags" not in names and "policies" in names
    command.upgrade(cfg, "head")
    assert "policy_duplicate_links" in set(inspect(create_engine(url)).get_table_names())
