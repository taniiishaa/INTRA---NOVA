# ============================================================
# TESTS: performance guards.  Timings vary by machine, so these assert the stable signal: how many SQL statements an operation issues.
# An N+1 regression (one query per policy) multiplies these numbers by ~450 and fails immediately.  Also covers index refresh,
# the warm-up, cached tuned weights and repeated-import cost.
# ============================================================
import time

import pytest
from sqlalchemy import event, select

from backend.knowledge import kb_audit, kb_quality as kq, kb_review
from backend.retrieval import manager
from backend.services import ops_monitor
from conftest import DATASET_DIR
from database.models import Policy
from tests.helpers import supervisor_user
from tests.test_kb_phase2 import mk
from tests.test_kb_quality import codes, knowledge_agent


class Counter:
    def __init__(self, db):
        self.engine, self.n = db.get_bind(), 0

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._hit)
        return self

    def _hit(self, *a):
        self.n += 1

    def __exit__(self, *exc):
        event.remove(self.engine, "before_cursor_execute", self._hit)


@pytest.fixture()
def flagged(ctx):
    db = ctx.db()
    kq.apply_audit_flags(db, kb_audit.audit_knowledge_base(DATASET_DIR))
    db.commit()
    return ctx


def test_admin_pages_issue_a_constant_number_of_queries_however_many_groups_exist(flagged):
    db = flagged.db()
    assert len(kb_review.list_groups(db)) == 68
    for name, fn, limit in (("summary", lambda: kb_review.summary(db), 6),
                            ("list_groups", lambda: kb_review.list_groups(db), 3),
                            ("group_detail", lambda: kb_review.group_detail(db, kb_review.list_groups(db)[0]["group_key"]), 12),
                            ("policy_card", lambda: kb_review.policy_card(db, "POL0171"), 8),
                            ("export_worksheet", lambda: kb_review.export_worksheet(db), 12),
                            ("ops_summary", lambda: ops_monitor.ops_summary(db), 20),
                            ("list_flags", lambda: kb_review.list_flags(db, "GENERIC_STEPS"), 4)):
        db.expire_all()
        with Counter(db) as c:
            fn()
        assert c.n <= limit, f"{name} issued {c.n} SQL statements (limit {limit}): N+1 query regression?"


def test_admin_pages_respond_quickly_on_the_full_dataset(flagged):
    adm = flagged.client("ADM0001")
    for url in ("/admin/knowledge-quality", "/api/admin/kb/groups", "/api/admin/kb/flags?type=GENERIC_STEPS", "/api/admin/ops"):
        t = time.perf_counter()
        assert adm.get(url).status_code == 200
        assert time.perf_counter() - t < 3.0, url                       # generous: catches order-of-magnitude regressions only


def test_a_chat_answer_issues_a_bounded_number_of_queries(flagged):
    emp = flagged.client("EMP0001")
    emp.post("/api/nova/chat", {"message": "how do I reset my password?"})            # warm: router + index built
    db = flagged.db()
    with Counter(db) as c:
        j = emp.post("/api/nova/chat", {"message": "how do I reset my password?"}).get_json()
    assert j["response_type"] in ("answer", "ticket", "ticket_offer")
    assert c.n < 120, f"one chat turn issued {c.n} SQL statements"


def test_index_is_reused_between_questions_and_rebuilt_only_when_something_changes(ctx):
    db, admin = ctx.db(), supervisor_user(ctx.db())
    first = manager.get_index(db)
    for _ in range(5):
        assert manager.get_index(db) is first                                 # no rebuild while nothing changed
    mk(db, admin, "KBP901", "Dormouse lanyard rule", "dormouse lanyard", status="PUBLISHED")
    db.commit()
    second = manager.get_index(db)
    assert second is not first and "KBP901" in codes(knowledge_agent(ctx).retrieve("dormouse lanyard", None))
    assert manager.get_index(db) is second


def test_tuned_weights_are_read_once_not_per_question(monkeypatch):
    from backend.agents import knowledge_agent as ka
    reads = []
    real = ka.Path.read_text
    monkeypatch.setattr(ka.Path, "read_text", lambda self, *a, **k: (reads.append(1), real(self, *a, **k))[1])
    ka._weights_cache.update(mtime=None, value=None)
    for _ in range(25):
        ka._tuned_weights()
    assert len(reads) <= 1


def test_a_repeat_import_adds_no_rows_and_is_fast(tmp_path):
    from database import importer
    from database.models import Base
    from database.session import get_engine, init_engine, session_scope
    from conftest import IS_PG, new_pg_database
    init_engine(new_pg_database()[0] if IS_PG else f"sqlite:///{tmp_path / 'r.db'}")
    Base.metadata.create_all(get_engine())
    with session_scope() as db:
        importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
    t = time.perf_counter()
    with session_scope() as db:
        res = importer.import_dataset_bundle(db, DATASET_DIR, password_mode="random", with_demo_data=False)
        n_policies = len(db.scalars(select(Policy.id)).all())
    assert time.perf_counter() - t < 30
    assert res["imported"].get("policies", 0) == 0 and res["imported"]["review_flags_created"] == 0 and n_policies == 490


def test_warm_up_prepares_nova_and_never_raises(ctx, monkeypatch):
    db = ctx.db()
    manager.invalidate()
    res = manager.warm_up(db)
    assert res["ok"] and res["policies_indexed"] > 0
    t = time.perf_counter()
    manager.get_router(db)
    assert time.perf_counter() - t < 0.5                                    # already trained: no second 2-second wait
    monkeypatch.setattr(manager, "get_index", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    bad = manager.warm_up(db)
    assert bad["ok"] is False and bad["error"] == "RuntimeError"
