# ============================================================
# TESTS: Phase 2 - admin review workflow, safe publishing, project-seed handling, derived evaluation set,
# index refresh.  Isolated SQLite databases only; seed_data/ is read, never written.
# ============================================================
import hashlib
from datetime import date, timedelta

import pandas as pd
import pytest
from sqlalchemy import func, select

from backend.knowledge import eval_dataset, kb_audit, kb_quality as kq, kb_review, policy_service as ps
from backend.retrieval import manager
from conftest import DATASET_DIR
from database import importer
from database.models import AuditLog, Policy, PolicyReviewFlag, PolicyVersion, Ticket
from tests.helpers import supervisor_user
from tests.test_kb_quality import _fresh_db, codes, knowledge_agent

pytestmark = pytest.mark.skipif(not DATASET_DIR.exists(), reason="seed_data not found")
PAST, FUTURE = date(2024, 1, 1), (date.today() + timedelta(days=200)).isoformat()


def mk(db, admin, code, title, content, status="PENDING_REVIEW", flags=(), review_date=None, steps="", **kw):
    """Policy with distinctive vocabulary + explicit open flags [(type, group_key)]."""
    cat = db.scalar(select(ps.PolicyCategory).where(ps.PolicyCategory.name == "Facilities support"))
    extra = {"review_date": review_date} if review_date else {}
    p = ps.create_policy(db, policy_code=code, category=cat, subcategory=kw.pop("subcategory", "kbtest"), title=title,
                         content=content, short_answer=content, keywords=title.lower(), status=status, actor=admin,
                         source_type=kw.pop("source_type", "kbtest"), solution_steps=steps, **extra, **kw)
    for ftype, key in flags:
        db.add(PolicyReviewFlag(policy_code=code, flag_type=ftype, group_key=key, detail="test"))
    db.flush()
    return p


def review(client, code, **body):
    return client.post(f"/api/admin/kb/policies/{code}/review", body)


NOTE = "Reviewed against the owner's current guidance"


# ================================================================== pages
def test_quality_pages_render_for_admins_and_are_closed_to_employees(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBP001", "Newt rota A", "newt rota a", flags=[(kq.CONFLICT, "kbp|newt")])
    mk(db, admin, "KBP002", "Newt rota B", "newt rota b", flags=[(kq.CONFLICT, "kbp|newt")])
    db.commit()
    adm, emp = ctx.client("ADM0001"), ctx.client("EMP0001")
    page = adm.get("/admin/knowledge-quality")
    assert page.status_code == 200 and b"Knowledge Quality" in page.data and b"key=kbp%7Cnewt" in page.data
    assert adm.get("/admin/knowledge-quality/group?key=kbp%7Cnewt").status_code == 200
    assert adm.get("/admin/knowledge-quality/policy/KBP001").status_code == 200
    assert adm.get("/admin/knowledge-quality/group?key=nope").status_code == 404
    assert adm.get("/admin/knowledge-quality/policy/NOPE").status_code == 404
    assert adm.get("/static/js/kb-quality.js").status_code == 200
    assert b"Knowledge Quality" in adm.get("/admin/knowledge-review").data            # reachable from the existing sidebar
    for url in ("/admin/knowledge-quality", "/api/admin/kb/summary", "/api/admin/kb/groups"):
        assert emp.get(url).status_code in (302, 401, 403), url
    assert emp.post("/api/admin/kb/policies/KBP001/review", {"action": "reject", "note": NOTE}).status_code in (302, 401, 403)


# ================================================================== group review flow
def test_conflict_group_is_resolved_by_choosing_one_with_notes(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    g = "kbp|falcon"
    for code, n in (("KBP101", "a"), ("KBP102", "b"), ("KBP103", "c")):
        mk(db, admin, code, f"Falcon rota {n}", f"falcon rota {n} requires {n} keepers",
           flags=[(kq.CONFLICT, g), (kq.SYNTHETIC, "")], steps=f"Step 1: do {n}")
    db.commit()
    adm = ctx.client("ADM0001")
    d = adm.get(f"/api/admin/kb/groups/detail?key={g}").get_json()
    assert [m["policy_code"] for m in d["members"]] == ["KBP101", "KBP102", "KBP103"] and d["status"] == "OPEN"
    assert any(x["group_key"] == g for x in adm.get("/api/admin/kb/groups").get_json()["groups"])

    # synthetic content cannot be approved without explicit confirmation; no half-applied state is left behind
    r = review(adm, "KBP101", action="approve_publish", note=NOTE)
    assert r.status_code == 400 and "synthetic" in r.get_json()["error"]
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBP101").published_version is None
    assert {f.flag_type for f in kq.open_flags(db)} >= {kq.SYNTHETIC}
    assert review(adm, "KBP101", action="approve_publish", note="short", confirm_synthetic=True).status_code == 400

    ok = review(adm, "KBP101", action="approve_publish", note=NOTE, confirm_synthetic=True)
    assert ok.status_code == 200, ok.get_json()
    # a second member cannot go live while the group is unresolved
    r2 = review(adm, "KBP102", action="approve_publish", note=NOTE, confirm_synthetic=True)
    assert r2.status_code == 400 and "conflict group" in r2.get_json()["error"]
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBP102").published_version is None
    assert ps.get_policy_by_code(db, "KBP102").versions[-1].status == "PENDING_REVIEW"        # nothing half-done
    assert review(adm, "KBP102", action="reject", note="").status_code == 400                  # notes are mandatory
    assert review(adm, "KBP102", action="reject", note="Requires two keepers; contradicts owner guidance").status_code == 200
    last = review(adm, "KBP103", action="reject", note="Requires three keepers; contradicts owner guidance").get_json()
    assert last.get("group_closed") == g                                                        # only one live member left
    db.expire_all()
    assert not [f for f in kq.open_flags(db, kq.CONFLICT) if f.group_key == g]
    assert adm.get(f"/api/admin/kb/groups/detail?key={g}").get_json()["status"] == "RESOLVED"
    # retrieval follows immediately: only the approved policy is returned
    res = codes(knowledge_agent(ctx).retrieve("falcon rota keepers", None))
    assert "KBP101" in res and "KBP102" not in res and "KBP103" not in res
    # the decision and its note are in the audit log and on the version
    log = [a for a in db.scalars(select(AuditLog).where(AuditLog.action == "policy.approved")) if (a.detail or {}).get("note") == NOTE]
    assert log and NOTE in ps.get_policy_by_code(db, "KBP101").published_version.change_note


def test_group_can_be_closed_as_compatible_only_with_a_note(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    for code in ("KBP151", "KBP152"):
        mk(db, admin, code, f"Ibis {code}", f"ibis {code}", flags=[(kq.CONFLICT, "kbp|ibis")])
    db.commit()
    adm = ctx.client("ADM0001")
    assert adm.post("/api/admin/kb/groups/resolve", {"key": "kbp|ibis", "note": "x"}).status_code == 400
    assert adm.post("/api/admin/kb/groups/resolve", {"key": "nope", "note": NOTE}).status_code == 404
    r = adm.post("/api/admin/kb/groups/resolve", {"key": "kbp|ibis", "note": "A person who owns the policy confirmed both apply"})
    assert r.status_code == 200 and r.get_json()["resolved"] == 2
    # now both may be published
    assert review(adm, "KBP151", action="approve_publish", note=NOTE).status_code == 200
    assert review(adm, "KBP152", action="approve_publish", note=NOTE).status_code == 200


# ================================================================== reviewer-supplied dates, generic steps
def test_overdue_policy_needs_a_reviewer_supplied_future_review_date(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBP201", "Stoat badge policy", "stoat badge rules", review_date=PAST, flags=[(kq.OVERDUE, "")])
    db.commit()
    adm = ctx.client("ADM0001")
    assert "review date has passed" in review(adm, "KBP201", action="approve_publish", note=NOTE).get_json()["error"]
    assert "future" in review(adm, "KBP201", action="approve_publish", note=NOTE, review_date="2020-01-01").get_json()["error"]
    assert "YYYY-MM-DD" in review(adm, "KBP201", action="approve_publish", note=NOTE, review_date="soon").get_json()["error"]
    assert review(adm, "KBP201", action="approve_publish", note=NOTE, review_date=FUTURE).status_code == 200
    db.expire_all()
    p = ps.get_policy_by_code(db, "KBP201")
    assert p.published_version.review_date.isoformat() == FUTURE                  # the date came from the reviewer
    assert not [f for f in kq.open_flags(db, kq.OVERDUE) if f.policy_code == "KBP201"]


def test_generic_steps_need_acknowledgement_and_a_revision_replaces_them(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBP301", "Civet kettle policy", "civet kettle rules", flags=[(kq.GENERIC, "")],
       steps="Step 1: Open the relevant portal for civet kettle")
    db.commit()
    adm = ctx.client("ADM0001")
    assert "generic template" in review(adm, "KBP301", action="approve_publish", note=NOTE).get_json()["error"]
    # the reviewer supplies reliable steps through the existing new-version API (what the Revise form calls)
    r = adm.post("/api/knowledge/KBP301/versions", {"solution_steps": "Boil once | Descale monthly", "change_note": NOTE})
    assert r.status_code in (200, 201), r.get_json()
    db.expire_all()
    p = ps.get_policy_by_code(db, "KBP301")
    assert p.versions[-1].solution_steps == "Boil once | Descale monthly" and p.versions[-1].status == "PENDING_REVIEW"
    assert review(adm, "KBP301", action="approve_publish", note=NOTE, confirm_generic=True).status_code == 200


def test_legacy_approve_endpoint_is_guarded_too(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBP401", "Yak desk policy", "yak desk rules", flags=[(kq.SYNTHETIC, "")])
    number = p.versions[-1].version_number
    db.commit()
    r = ctx.client("ADM0001").post(f"/api/knowledge/KBP401/versions/{number}/approve", {"note": NOTE})
    assert r.status_code >= 400 and "synthetic" in r.get_data(as_text=True)
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBP401").published_version is None


def test_bulk_publish_also_skips_synthetic_flagged_policies(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBP501", "Tapir A", "tapir a", flags=[(kq.SYNTHETIC, "")], source_type="bulk_p2")
    mk(db, admin, "KBP502", "Tapir B", "tapir b", source_type="bulk_p2")
    db.commit()
    j = ctx.client("ADM0001").post("/api/admin/knowledge/bulk-publish",
                                   {"confirm": "I have reviewed these policies", "source_type": "bulk_p2"}).get_json()
    assert j["published"] == 1 and j["blocked_by_conflict"] == ["KBP501"]


# ================================================================== project-seed articles / unreviewed live policies
def test_live_unreviewed_policies_are_flagged_and_can_be_reviewed_or_withdrawn(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    seeds = db.scalars(select(Policy).where(Policy.source_type == "project_seed")).unique().all()
    assert len(seeds) == 40 and all(p.published_version is not None for p in seeds)             # test world = demo-published
    stats = kq.apply_audit_flags(db, kb_audit.audit_knowledge_base(DATASET_DIR))
    db.commit()
    assert stats["unreviewed_published_flagged"] >= 40 and kq.UNREVIEWED in stats["flags_created_by_type"]
    adm = ctx.client("ADM0001")
    a, b = seeds[0].policy_code, seeds[1].policy_code
    assert review(adm, a, action="record_review", note=NOTE).status_code == 200
    assert review(adm, b, action="withdraw", note="Not yet checked by the policy owner").status_code == 200
    db.expire_all()
    pa, pb = ps.get_policy_by_code(db, a), ps.get_policy_by_code(db, b)
    assert pa.published_version.reviewed_by == admin.id and "review recorded" in pa.published_version.change_note
    assert pb.published_version is None and pb.versions[-1].status == "PENDING_REVIEW"
    assert not [f for f in kq.open_flags(db, kq.UNREVIEWED) if f.policy_code == a]               # flag closed by the review
    assert b not in {d["policy_code"] for d in manager.published_docs(db)}                       # withdrawn = not authoritative
    assert kq.apply_audit_flags(db, kb_audit.audit_knowledge_base(DATASET_DIR))["flags_created"] == 0   # idempotent
    # withdrawal is reversible through the normal approve path
    assert review(adm, b, action="approve_publish", note=NOTE).status_code == 200


def test_importer_defaults_publish_nothing_and_demo_mode_never_publishes_synthetic(tmp_path):
    from database.session import session_scope
    _fresh_db(tmp_path, "a.db")
    with session_scope() as db:
        res = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
        assert res["imported"]["review_flags_created"] > 1000
        assert db.scalar(select(func.count(PolicyVersion.id)).where(PolicyVersion.status == "PUBLISHED")) == 0
        seeds = db.scalars(select(PolicyVersion).join(Policy, Policy.id == PolicyVersion.policy_id).where(Policy.source_type == "project_seed")).all()
        assert len(seeds) == 40 and {v.status for v in seeds} == {"PENDING_REVIEW"}               # seeds are not auto-approved
        by = dict(db.execute(select(PolicyReviewFlag.flag_type, func.count()).group_by(PolicyReviewFlag.flag_type)).all())
        assert by["CONFLICT_GROUP"] == 449 and by["SYNTHETIC_CONTENT"] == 450 and by["GENERIC_STEPS"] == 450
        # the overdue count moves every day (a review date passes): compare with the audit run at the same moment
        assert by["REVIEW_OVERDUE"] == kb_audit.audit_knowledge_base(DATASET_DIR)["summary"]["review_date_passed"] >= 356
        assert by["CANDIDATE_EQUIVALENT"] == 14
        assert manager.get_index(db).n == 0
    _fresh_db(tmp_path, "b.db")
    with session_scope() as db:
        res = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False, publish_policies=True)
        pub = db.scalars(select(Policy).where(Policy.published_version_id.is_not(None))).unique().all()
        assert {p.source_type for p in pub} == {"project_seed"} and len(pub) == 40                # only the hand-written seeds
        assert res["imported"]["policies_demo_publish_blocked_by_conflict"] == 450
        assert all("not human-reviewed" in p.published_version.change_note for p in pub)


# ================================================================== duplicates
def test_exact_duplicates_are_auto_linked_but_near_ones_never(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    for code, body in (("KBP601", "same words"), ("KBP602", "same words"), ("KBP603", "other words")):
        mk(db, admin, code, "Mole policy", body, status="DRAFT")
    res = {"exact_duplicate_groups": [["KBP601", "KBP602"], ["KBP601", "KBP603"]]}     # second group is (wrongly) claimed by an audit
    stats = kq.auto_link_exact_duplicates(db, res)
    assert stats == {"groups": 2, "linked": 1, "skipped": 1}                           # content re-verified against the database
    assert kq.duplicate_map(db) == {"KBP602": "KBP601"}
    assert kq.auto_link_exact_duplicates(db, res)["linked"] == 0                       # repeatable
    assert db.scalar(select(func.count(Policy.id)).where(Policy.policy_code.in_(["KBP601", "KBP602", "KBP603"]))) == 3
    real = kb_audit.audit_knowledge_base(DATASET_DIR)
    assert kq.auto_link_exact_duplicates(db, real)["groups"] == 0                      # supplied data: nothing to link


def test_candidate_equivalents_are_flagged_for_a_human_not_linked(ctx):
    db = ctx.db()
    res = kb_audit.audit_knowledge_base(DATASET_DIR)
    kq.apply_audit_flags(db, res)
    db.commit()
    cands = {f.policy_code for f in kq.open_flags(db, kq.CANDIDATE_EQ)}
    assert {"POL0156", "POL0224", "POL0360"} <= cands and kq.duplicate_map(db) == {}
    assert res["summary"]["exact_duplicate_record_groups"] == 0


# ================================================================== audit corrections
def test_generic_step_detector_finds_every_policy_not_just_181():
    from datetime import date
    r = kb_audit.audit_knowledge_base(DATASET_DIR, today=date(2026, 10, 20))             # fixed date: "overdue" depends on today
    assert r["summary"]["generic_step_policies"] == 450 and r["summary"]["review_date_passed"] == 356
    later = kb_audit.audit_knowledge_base(DATASET_DIR, today=date(2027, 6, 1))
    assert later["summary"]["review_date_passed"] > 356                                    # and it only grows with time


# ================================================================== NOVA / RAG
def test_content_edit_of_a_live_policy_refreshes_the_index(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    p = mk(db, admin, "KBP701", "Okapi stable policy", "okapi stable opens at nine", status="PUBLISHED")
    db.commit()
    assert "KBP701" in codes(knowledge_agent(ctx).retrieve("okapi stable", None))
    p.published_version.content = "okapi stable now opens at ten zebrafish"
    p.published_version.short_answer = "okapi stable now opens at ten zebrafish"
    db.commit()                                                                    # no manual invalidate
    top = knowledge_agent(ctx).retrieve("zebrafish", None)[0]
    assert top.policy_code == "KBP701" and "zebrafish" in top.snippet


def test_conflicting_live_matches_create_a_ticket_not_an_answer(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    for code, n in (("KBP801", "one"), ("KBP802", "two")):
        mk(db, admin, code, "Quoll lanyard replacement", f"quoll lanyard replacement needs {n} forms", status="PUBLISHED",
           flags=[(kq.CONFLICT, "kbp|quoll")])
    db.commit()
    before = db.scalar(select(func.count(Ticket.id)))
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "quoll lanyard replacement"}).get_json()
    assert j["decision"] == "ticket" and j["reason"].startswith("conflicting published policies") and j["sources"] == []
    db.expire_all()
    assert db.scalar(select(func.count(Ticket.id))) == before + 1
    review(ctx.client("ADM0001"), "KBP802", action="withdraw", note="Conflicting; owner must decide which applies")
    j2 = ctx.client("EMP0001").post("/api/nova/chat", {"message": "quoll lanyard replacement"}).get_json()
    assert not j2["reason"].startswith("conflicting")


# ================================================================== derived evaluation set
@pytest.fixture(scope="module")
def evalset():
    return eval_dataset.build_evaluation_set(DATASET_DIR)


def test_eval_set_has_one_record_per_distinct_text_and_never_marks_labels_verified(evalset):
    T, C = evalset["texts"], evalset["corrections"]
    assert len(T) == 149 and len(C) == 550 and T.eval_id.is_unique
    assert evalset["summary"]["texts_in_multiple_splits"] == 0
    ids = [i for s in T.source_query_ids for i in s.split()]
    assert len(ids) == 550 and len(set(ids)) == 550                                  # every source row accounted for, once
    assert not T.human_verified.any()
    assert set(T.label_tier) == {"reliable", "provisional", "quarantined"}
    assert (T[T.label_tier == "quarantined"].needs_human_review).all()               # never scored, always queued
    assert (T[T.expected_outcome != "ANSWER"].expected_scenario == "").all()          # only answers carry a scenario


def test_eval_set_resolves_ticket_and_policyless_problems_and_reports_the_rest(evalset):
    iss = evalset["summary"]["issues"]
    assert iss["POSITIVE_ON_TICKET_REQUIRED"] == {"total": 101, "resolved": 101, "remaining": 0}
    assert iss["ANSWERABLE_WITHOUT_POLICY"] == {"total": 4, "resolved": 4, "remaining": 0}
    s = iss["SUSPECT_POLICY_MAPPING"]
    assert s["total"] == 249 and s["resolved"] + s["remaining"] == 249 and s["remaining"] > 0        # not all can be fixed safely
    T = evalset["texts"].set_index("query_text")
    for text in ("Did my WFH request for next week get approved?", "Is the email issue from yesterday resolved yet?"):
        assert T.loc[text].expected_outcome == "TICKET" and T.loc[text].label_basis.startswith("rule:")
    C = evalset["corrections"]
    tickets = C[C.original_answer_type == "ticket_required"]
    assert len(tickets) and tickets.resolution.str.contains("withdrawn|reclassified|merged|conflict|majority|unanim|rule", regex=True).all()


def test_eval_build_does_not_touch_originals_and_writes_files(evalset, tmp_path):
    def digest():
        return {str(p): hashlib.md5(p.read_bytes()).hexdigest() for p in sorted(DATASET_DIR.rglob("*")) if p.is_file()}
    before = digest()
    paths = eval_dataset.write_evaluation_set(eval_dataset.build_evaluation_set(DATASET_DIR), tmp_path / "ev")
    assert digest() == before and all(p.exists() for p in paths.values())
    assert len(pd.read_csv(paths["queries"])) == 149 and (tmp_path / "ev" / "README.md").exists()
