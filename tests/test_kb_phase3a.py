# ============================================================
# TESTS: finishing Phase 2 - review-date / revise actions, worksheet round trip, demo labelling of unreviewed answers,
# human-verified evaluation labels, AI-authored question set, seed-article review sheet.
# ============================================================
import csv

import pandas as pd
import pytest
from sqlalchemy import select

from backend.agents.kb_agent import can_review
from backend.knowledge import eval_dataset, kb_audit, kb_quality as kq, kb_review, policy_service as ps
from backend.knowledge.kb_reports import write_reports
from conftest import DATASET_DIR
from database.models import AdminProfile, PolicyCategory, PolicyReviewFlag, User
from tests.helpers import admin_login_code, supervisor_user
from tests.test_kb_phase2 import FUTURE, NOTE, PAST, mk, review

ROOT = DATASET_DIR.parent
pytestmark = pytest.mark.skipif(not DATASET_DIR.exists(), reason="seed_data not found")


# ================================================================== review actions
def test_set_review_date_records_a_reviewer_supplied_date_and_closes_the_overdue_flag(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBR001", "Tern badge rule", "tern badge rule", status="PUBLISHED", review_date=PAST, flags=[(kq.OVERDUE, "")])
    db.commit()
    adm = ctx.client("ADM0001")
    assert review(adm, "KBR001", action="set_review_date", note=NOTE).status_code == 400                       # date required
    assert review(adm, "KBR001", action="set_review_date", note=NOTE, review_date="2020-01-01").status_code == 400
    assert review(adm, "KBR001", action="set_review_date", note="short", review_date=FUTURE).status_code == 400
    assert review(adm, "KBR001", action="set_review_date", note=NOTE, review_date=FUTURE).status_code == 200
    db.expire_all()
    v = ps.get_policy_by_code(db, "KBR001").published_version
    assert v.review_date.isoformat() == FUTURE and NOTE in v.change_note
    assert not [f for f in kq.open_flags(db, kq.OVERDUE) if f.policy_code == "KBR001"]


def test_revise_with_real_steps_creates_a_pending_version_and_needs_no_generic_acknowledgement(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBR101", "Heron badge rule", "heron badge rule", flags=[(kq.GENERIC, "")],
       steps="Step 1: Open the relevant portal for heron badge")
    db.commit()
    adm = ctx.client("ADM0001")
    bad = review(adm, "KBR101", action="revise", note=NOTE, fields={"title": "hijack"})
    assert bad.status_code == 400 and "cannot be revised" in bad.get_json()["error"]
    assert review(adm, "KBR101", action="revise", note=NOTE, fields={}).status_code == 400
    ok = review(adm, "KBR101", action="revise", note=NOTE, review_date=FUTURE,
                fields={"solution_steps": "Collect badge at desk\nSign the log", "short_answer": "Collect it at the desk."})
    assert ok.status_code == 200, ok.get_json()
    db.expire_all()
    p = ps.get_policy_by_code(db, "KBR101")
    v = p.versions[-1]
    assert v.version_number == ok.get_json()["version"] and v.status == "PENDING_REVIEW"
    assert v.solution_steps == "Collect badge at desk | Sign the log" and v.review_date.isoformat() == FUTURE
    # real steps replace the template: approving does not require the generic acknowledgement and closes the flag
    assert review(adm, "KBR101", action="approve_publish", note=NOTE).status_code == 200
    db.expire_all()
    assert not [f for f in kq.open_flags(db, kq.GENERIC) if f.policy_code == "KBR101"]
    assert ps.get_policy_by_code(db, "KBR101").published_version.solution_steps.startswith("Collect badge")


def test_steps_are_generic_detector_matches_only_template_text():
    assert kb_review.steps_are_generic("Step 1: Open the relevant portal for wi-fi | Step 2: Navigate to the relevant dashboard for wi-fi")
    assert not kb_review.steps_are_generic("Step 1: Open the relevant portal for wi-fi | Reboot the router")
    assert not kb_review.steps_are_generic("")


# ================================================================== worksheet round trip
def _write_csv(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=kb_review.WORKSHEET_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return path


def test_worksheet_lists_every_open_item_with_blank_decisions_and_never_proposes_a_winner(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    kq.apply_audit_flags(db, kb_audit.audit_knowledge_base(DATASET_DIR))
    db.commit()
    rows = kb_review.export_worksheet(db)
    assert len(rows) == 490                                                      # 450 dataset policies + 40 live-but-unreviewed seeds
    assert all(r["action"] == "" and r["note"] == "" and r["confirm_synthetic"] == "" for r in rows)
    grouped = [r for r in rows if r["group_key"]]
    assert len(grouped) == 449 and len({r["group_key"] for r in grouped}) == 68
    assert sum(1 for r in rows if r["candidate_equivalent_with"]) == 11            # 7 pairs span 11 distinct policies (14 flags)
    assert list(rows[0]) == kb_review.WORKSHEET_COLUMNS


def test_decisions_import_is_dry_run_by_default_and_reports_each_bad_row(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    g = "kbw|stork"
    for code in ("KBW001", "KBW002", "KBW003"):
        mk(db, admin, code, f"Stork rule {code}", f"stork rule {code}", flags=[(kq.CONFLICT, g)])
    db.commit()
    rows = [{"policy_code": "KBW001", "action": "approve_publish", "note": NOTE},
            {"policy_code": "KBW002", "action": "approve_publish", "note": NOTE},        # 2nd live member of the group -> refused
            {"policy_code": "KBW003", "action": "reject", "note": "Contradicts the approved stork rule"},
            {"policy_code": "KBWXXX", "action": "reject", "note": NOTE},                  # unknown policy
            {"policy_code": "KBW002", "action": "", "note": ""},                          # undecided: ignored
            {"policy_code": "KBW002", "action": "explode", "note": NOTE}]                 # invalid action
    dry = kb_review.apply_decisions(db, admin, rows, dry_run=True)
    assert dry["applied"] == 2 and dry["undecided"] == 1 and len(dry["errors"]) == 3
    assert {e["line"] for e in dry["errors"]} == {3, 5, 7}
    db.expire_all()
    assert all(ps.get_policy_by_code(db, c).published_version is None for c in ("KBW001", "KBW002", "KBW003"))      # nothing changed
    assert ps.get_policy_by_code(db, "KBW003").versions[-1].status == "PENDING_REVIEW"
    real = kb_review.apply_decisions(db, admin, rows, dry_run=False)
    db.commit()
    assert real["applied"] == 2 and real["applied_actions"] == {"approve_publish": 1, "reject": 1}
    db.expire_all()
    assert ps.get_policy_by_code(db, "KBW001").published_version is not None
    assert ps.get_policy_by_code(db, "KBW003").versions[-1].status == "REJECTED"
    assert ps.get_policy_by_code(db, "KBW002").published_version is None                      # the refused member stays pending
    assert [f for f in kq.open_flags(db, kq.CONFLICT) if f.group_key == g]                    # two members still live -> group stays open


def test_decisions_import_enforces_category_permissions_per_row(ctx):
    db, sup = ctx.db(), supervisor_user(ctx.db())
    limited = db.scalar(select(User).join(AdminProfile, AdminProfile.user_id == User.id)
                        .where(AdminProfile.admin_code == admin_login_code(db)))
    forbidden = next((c for c in db.scalars(select(PolicyCategory)) if not can_review(limited, c)), None)
    if forbidden is None:
        pytest.skip("no category is restricted for the limited admin in this dataset")
    ps.create_policy(db, policy_code="KBW101", category=forbidden, title="Wren rule", content="wren", short_answer="wren",
                     status="PENDING_REVIEW", actor=sup, source_type="kbtest")
    db.commit()
    res = kb_review.apply_decisions(db, limited, [{"policy_code": "KBW101", "action": "reject", "note": NOTE}], dry_run=False)
    assert res["applied"] == 0 and "not allowed" in res["errors"][0]["error"]
    res = kb_review.apply_decisions(db, sup, [{"policy_code": "KBW101", "action": "reject", "note": NOTE}], dry_run=False)
    assert res["applied"] == 1


def test_cli_export_and_import_round_trip(tmp_path, monkeypatch):
    """The scripts work on a real SQLite file: export a worksheet, fill one decision, validate (dry-run), apply."""
    from database.models import Base
    from database.session import get_engine, init_engine, session_scope
    from database import importer
    from scripts import kb_quality as cli
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("PASSWORD_HASH_METHOD", "pbkdf2:sha256:1000")
    init_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(get_engine())
    with session_scope() as db:
        importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
    sheet = tmp_path / "sheet.csv"
    assert cli.main(["export-worksheet", "--out", str(sheet)]) == 0
    rows = list(csv.DictReader(open(sheet)))
    assert len(rows) == 490
    target = next(r for r in rows if r["policy_code"] == "POL0171")                      # the only policy outside a conflict group
    target.update(action="approve_publish", note=NOTE, confirm_synthetic="yes", confirm_generic="yes", new_review_date=FUTURE)
    _write_csv(sheet, rows)
    sup = "ADM0001"
    assert cli.main(["import-decisions", "--file", str(sheet), "--reviewer", sup]) == 0                           # dry-run
    with session_scope() as db:
        assert ps.get_policy_by_code(db, "POL0171").published_version is None
    assert cli.main(["import-decisions", "--file", str(sheet), "--reviewer", sup, "--apply", "--no-backup"]) == 0
    with session_scope() as db:
        p = ps.get_policy_by_code(db, "POL0171")
        assert p.published_version is not None and p.published_version.review_date.isoformat() == FUTURE


# ================================================================== demo labelling of unreviewed content
def test_answers_from_unreviewed_policies_are_labelled_and_reviewed_ones_are_not(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBD001", "Pelican desk rota", "The pelican desk rota is posted every Monday.", status="PUBLISHED")      # live, no reviewer
    mk(db, admin, "KBD002", "Osprey desk rota", "The osprey desk rota is posted every Friday.", status="PENDING_REVIEW")
    db.commit()
    emp = ctx.client("EMP0001")
    j = emp.post("/api/nova/chat", {"message": "pelican desk rota"}).get_json()
    assert j["response_type"] == "answer" and "not been reviewed as approved company policy" in j["response"]
    assert j["sources"][0]["policy_code"] == "KBD001" and j["sources"][0]["reviewed"] is False
    assert any(t.get("action") == "unreviewed_source_label" for t in j["trace"])
    assert review(ctx.client("ADM0001"), "KBD002", action="approve_publish", note=NOTE).status_code == 200      # a person approves it
    j2 = emp.post("/api/nova/chat", {"message": "osprey desk rota"}).get_json()
    assert j2["sources"][0]["policy_code"] == "KBD002" and j2["sources"][0]["reviewed"] is True
    assert "not been reviewed" not in j2["response"]
    # recording a review on the demo-published policy removes its label
    assert review(ctx.client("ADM0001"), "KBD001", action="record_review", note=NOTE).status_code == 200
    j3 = emp.post("/api/nova/chat", {"message": "pelican desk rota"}).get_json()
    assert j3["sources"][0]["reviewed"] is True and "not been reviewed" not in j3["response"]


def test_demo_label_can_be_switched_off_by_configuration(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    mk(db, admin, "KBD101", "Gannet desk rota", "The gannet desk rota is posted every Monday.", status="PUBLISHED")
    db.commit()
    ctx.app.config["DEMO_LABEL"] = False
    j = ctx.client("EMP0001").post("/api/nova/chat", {"message": "gannet desk rota"}).get_json()
    assert j["response_type"] == "answer" and "not been reviewed" not in j["response"] and j["sources"][0]["reviewed"] is False


def test_reviewed_definition_handles_demo_and_recorded_reviews():
    class V:
        def __init__(self, by, note): self.reviewed_by, self.change_note = by, note
    assert not ps.is_human_reviewed(V(None, ""))
    assert not ps.is_human_reviewed(V(1, "published by setup --demo (not human-reviewed)"))
    assert ps.is_human_reviewed(V(1, "published by setup --demo (not human-reviewed)\nreview recorded: checked with owner"))
    assert ps.is_human_reviewed(V(1, "approved after reading the owner's document"))


# ================================================================== seed article review sheet
def test_seed_review_sheet_lists_40_articles_and_the_facts_only_the_owner_can_confirm(tmp_path):
    r = kb_audit.audit_knowledge_base(DATASET_DIR)
    sheet = {x["policy_id"]: x for x in r["seed_review"]}
    assert len(sheet) == 40 and r["summary"]["seed_articles_with_facts_to_verify"] == 18
    assert "1800-IT-HELP" in sheet["POL011"]["contact_details_to_verify"] and "helpdesk@company.com" in sheet["POL011"]["contact_details_to_verify"]
    assert "18 days" in sheet["POL003"]["claims_to_verify"] and "26 weeks" in sheet["POL018"]["claims_to_verify"]
    assert all(x["approval_status"].startswith("NOT_APPROVED") and x["owner_decision"] == "" for x in sheet.values())
    paths = write_reports(r, tmp_path)
    assert len(pd.read_csv(paths["seed_review"])) == 40


# ================================================================== evaluation data: human-verified labels, AI-authored set
def _review_file(tmp_path, rows):
    p = tmp_path / "human_reviews.csv"
    pd.DataFrame(rows, columns=eval_dataset.REVIEW_COLUMNS).to_csv(p, index=False)
    return p


def test_only_complete_human_reviews_make_a_label_verified(tmp_path):
    base = eval_dataset.build_evaluation_set(DATASET_DIR)
    q = base["texts"]
    quarantined = q[q.label_tier == "quarantined"].query_text.iloc[0]
    answer = q[(q.expected_outcome == "ANSWER") & (q.expected_scenario == "")].query_text.iloc[0]
    scenario = base["texts"].query("candidate_scenario != ''").candidate_scenario.iloc[0]
    good = [quarantined, "R. Sharma", "2026-10-01", "TICKET", "", "Checked against the support runbook"]
    rows = [good,
            [answer, "", "2026-10-01", "ANSWER", scenario, "no reviewer named"],                       # reviewer missing
            [answer, "R. Sharma", "2026-10-01", "ANSWER", scenario, "short"],                          # note too short
            [answer, "R. Sharma", "2026-10-01", "MAYBE", "", "Checked against the support runbook"],   # bad outcome
            [answer, "R. Sharma", "2026-10-01", "ANSWER", "nonsense|scenario", "Checked against the runbook"],
            [answer, "R. Sharma", "2999-01-01", "ANSWER", scenario, "Checked against the support runbook"],      # future date
            ["not a question in the set", "R. Sharma", "2026-10-01", "TICKET", "", "Checked against the runbook"]]
    res = eval_dataset.build_evaluation_set(DATASET_DIR, _review_file(tmp_path, rows))
    assert len(res["summary"]["human_review_errors"]) == 6 and res["summary"]["human_verified_texts"] == 1
    t = res["texts"].set_index("query_text")
    assert t.loc[quarantined].human_verified and t.loc[quarantined].label_tier == "human_verified"
    assert t.loc[quarantined].expected_outcome == "TICKET" and t.loc[quarantined].label_basis.startswith("human:R. Sharma")
    assert not t.loc[answer].human_verified                                                          # rejected rows change nothing
    assert res["summary"]["all_human_verified"] is False
    ok = [answer, "R. Sharma", "2026-10-01", "ANSWER", scenario, "Checked against the support runbook"]
    t2 = eval_dataset.build_evaluation_set(DATASET_DIR, _review_file(tmp_path, [ok]))["texts"].set_index("query_text")
    assert t2.loc[answer].human_verified and t2.loc[answer].expected_scenario == scenario.lower() and not t2.loc[answer].needs_human_review


def test_writer_never_overwrites_the_reviewers_file(tmp_path):
    res = eval_dataset.build_evaluation_set(DATASET_DIR)
    out = tmp_path / "ev"
    paths = eval_dataset.write_evaluation_set(res, out)
    assert paths["reviews"].read_text().strip() == ",".join(eval_dataset.REVIEW_COLUMNS)           # created empty, header only
    paths["reviews"].write_text("query_text,reviewer\nsomething,someone\n")
    eval_dataset.write_evaluation_set(res, out)
    assert "something,someone" in paths["reviews"].read_text()
    tpl = pd.read_csv(paths["review_template"], keep_default_na=False)
    assert len(tpl) == res["summary"]["texts_needing_human_review"] and (tpl.reviewer == "").all()


def test_mapping_investigation_is_recorded_and_changes_no_label():
    s = eval_dataset.build_evaluation_set(DATASET_DIR)["summary"]
    inv = s["mapping_investigation"]
    assert (inv["open_rows"], inv["distinct_texts"]) == (201, 67)
    assert inv["texts_whose_source_labels_point_to_one_scenario"] == 7
    assert inv["text_candidate_agrees_with_source_majority"] == 3 and inv["text_candidate_vs_source_majority_comparable"] == 14
    assert s["issues"]["SUSPECT_POLICY_MAPPING"]["remaining"] == 201                                # nothing corrected without evidence


def test_ai_authored_questions_are_grounded_unverified_and_separate():
    a = pd.read_csv(ROOT / "evaluation" / "ai_authored_questions.csv", keep_default_na=False, dtype=str)
    seeds = set(pd.read_csv(DATASET_DIR / "knowledge_base" / "project_seed_policies.csv", dtype=str).policy_id)
    supplied = {t.lower().strip() for t in pd.read_csv(DATASET_DIR / "queries" / "employee_queries.csv", dtype=str).query_text}
    assert len(a) >= 50 and a.question_id.is_unique and a.query_text.str.lower().is_unique
    assert set(a.expected_outcome) <= {"ANSWER", "TICKET", "CLARIFY", "UNSUPPORTED", "SMALLTALK"}
    assert (a.human_verified == "False").all() and (a.label_source == "ai_authored_unverified").all()
    assert not {t.lower().strip() for t in a.query_text} & supplied                                  # genuinely new questions
    for _, r in a.iterrows():
        codes = [c for c in r.acceptable_policy_codes.split(";") if c]
        assert bool(codes) == (r.expected_outcome == "ANSWER") and set(codes) <= seeds
    assert {c for x in a.acceptable_policy_codes for c in x.split(";") if c} == seeds                # every seed article is exercised


def test_negative_controls_are_unverified_unique_and_not_supplied_questions():
    n = pd.read_csv(ROOT / "evaluation" / "negative_controls.csv", keep_default_na=False, dtype=str)
    supplied = {t.lower().strip() for t in pd.read_csv(DATASET_DIR / "queries" / "employee_queries.csv", dtype=str).query_text}
    assert len(n) >= 25 and n.question_id.is_unique and n.query_text.str.lower().is_unique
    assert (n.expected_outcome == "NO_ANSWER").all() and (n.human_verified == "False").all() and (n.label_source == "ai_authored_unverified").all()
    assert not {t.lower().strip() for t in n.query_text} & supplied
    pol = pd.read_csv(DATASET_DIR / "knowledge_base" / "company_policies.csv", dtype=str)
    covered = {s.lower() for s in pol.subcategory}
    assert not [t for t in n.query_text if t.lower() in covered]                                      # no question is literally a policy scenario
